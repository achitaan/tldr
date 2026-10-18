"""Local OAuth and resumable YouTube upload support.

Google calls happen only after an explicit connect, confirm, or reconcile request.
OAuth tokens, PKCE verifiers, and resumable-session URIs are persisted solely as
Windows DPAPI ciphertext bound to the signed-in Windows user.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import mimetypes
import os
import re
import secrets
import time
from ctypes import wintypes
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

import requests
from django.db import transaction
from django.utils import timezone

from .models import Job
from .provider import GenerationUnavailable, QuotaPaused
from .youtube_models import (
    YouTubeConnection,
    YouTubeCredential,
    YouTubeOAuthState,
    YouTubeUpload,
)


AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
CHANNELS_ENDPOINT = "https://www.googleapis.com/youtube/v3/channels"
UPLOAD_ENDPOINT = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
)
STATE_LIFETIME = timedelta(minutes=10)
CHUNK_SIZE = 8 * 1024 * 1024  # Google requires non-final chunks to be multiples of 256 KiB.
HTTP_TIMEOUT = (10, 90)


class YouTubeError(ValueError):
    pass


class YouTubeAuthExpired(GenerationUnavailable):
    pass


class YouTubeQuotaPaused(QuotaPaused):
    pass


class YouTubeNeedsReconciliation(GenerationUnavailable):
    pass


class SecretStorageUnavailable(YouTubeError):
    pass


class SessionExpired(YouTubeError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_protect(value: bytes) -> bytes:
    if os.name != "nt" or not hasattr(ctypes, "windll"):
        raise SecretStorageUnavailable("YouTube connection storage requires Windows DPAPI.")
    source = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    incoming = _DataBlob(len(value), source)
    outgoing = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(incoming), None, None, None, None, 0x1, ctypes.byref(outgoing)
    ):
        raise SecretStorageUnavailable("Windows could not protect the YouTube connection.")
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        kernel32.LocalFree(outgoing.pbData)


def _dpapi_unprotect(value: bytes) -> bytes:
    if os.name != "nt" or not hasattr(ctypes, "windll"):
        raise SecretStorageUnavailable("YouTube connection storage requires Windows DPAPI.")
    source = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    incoming = _DataBlob(len(value), source)
    outgoing = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptUnprotectData(
        ctypes.byref(incoming), None, None, None, None, 0x1, ctypes.byref(outgoing)
    ):
        raise SecretStorageUnavailable("Windows could not unlock the YouTube connection.")
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        kernel32.LocalFree(outgoing.pbData)


def protect_json(value: dict) -> bytes:
    return _dpapi_protect(json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def unprotect_json(value: bytes) -> dict:
    try:
        decoded = json.loads(_dpapi_unprotect(bytes(value)).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SecretStorageUnavailable("The protected YouTube connection is unreadable.") from exc
    if not isinstance(decoded, dict):
        raise SecretStorageUnavailable("The protected YouTube connection is invalid.")
    return decoded


def protect_text(value: str) -> bytes:
    return _dpapi_protect(value.encode("utf-8"))


def unprotect_text(value: bytes) -> str:
    try:
        return _dpapi_unprotect(bytes(value)).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SecretStorageUnavailable("The protected YouTube session is unreadable.") from exc


def _configuration_hint() -> str:
    return (
        "Set TLDR_YOUTUBE_OAUTH_CLIENT_FILE to a local Google Desktop OAuth client JSON file, "
        "or set TLDR_YOUTUBE_CLIENT_ID and TLDR_YOUTUBE_CLIENT_SECRET."
    )


def configuration_status() -> dict:
    configured = bool(
        os.getenv("TLDR_YOUTUBE_OAUTH_CLIENT_JSON")
        or os.getenv("TLDR_YOUTUBE_CLIENT_ID")
        and os.getenv("TLDR_YOUTUBE_CLIENT_SECRET")
        or os.getenv("TLDR_YOUTUBE_OAUTH_CLIENT_FILE")
        and Path(os.environ["TLDR_YOUTUBE_OAUTH_CLIENT_FILE"]).is_file()
    )
    if os.name != "nt":
        configured = False
        setup_message = "YouTube connection storage requires Windows DPAPI."
    elif not configured:
        setup_message = _configuration_hint()
    else:
        setup_message = ""
    connection = YouTubeConnection.objects.filter(pk="youtube").first()
    connected = bool(connection and YouTubeCredential.objects.filter(pk="youtube").exists())
    return {
        "configured": configured,
        "connected": connected,
        "channel": ({"id": connection.channel_id, "title": connection.channel_title} if connected else None),
        "setup_message": setup_message,
    }


def _client_configuration() -> dict:
    raw = os.getenv("TLDR_YOUTUBE_OAUTH_CLIENT_JSON")
    path = os.getenv("TLDR_YOUTUBE_OAUTH_CLIENT_FILE")
    try:
        if raw:
            document = json.loads(raw)
        elif path:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
        else:
            client_id = os.getenv("TLDR_YOUTUBE_CLIENT_ID", "").strip()
            client_secret = os.getenv("TLDR_YOUTUBE_CLIENT_SECRET", "").strip()
            if not client_id or not client_secret:
                raise YouTubeError(_configuration_hint())
            return {"client_id": client_id, "client_secret": client_secret}
    except (OSError, json.JSONDecodeError) as exc:
        raise YouTubeError("The configured Desktop OAuth client JSON could not be read.") from exc
    installed = document.get("installed") if isinstance(document, dict) else None
    if not isinstance(installed, dict):
        raise YouTubeError("The OAuth client JSON must be a Google Desktop app client.")
    client_id = installed.get("client_id")
    client_secret = installed.get("client_secret")
    if not isinstance(client_id, str) or not client_id or not isinstance(client_secret, str) or not client_secret:
        raise YouTubeError("The Desktop OAuth client JSON is incomplete.")
    return {"client_id": client_id, "client_secret": client_secret}


def begin_oauth(redirect_uri: str) -> str:
    if os.name != "nt":
        raise SecretStorageUnavailable("YouTube connection storage requires Windows DPAPI.")
    client = _client_configuration()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    now = timezone.now()
    YouTubeOAuthState.objects.filter(expires_at__lt=now).delete()
    YouTubeOAuthState.objects.create(
        state_digest=hashlib.sha256(state.encode("ascii")).hexdigest(),
        verifier_protected=protect_text(verifier),
        redirect_uri=redirect_uri,
        expires_at=now + STATE_LIFETIME,
    )
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
    }
    return AUTHORIZATION_ENDPOINT + "?" + urlencode(params)


def _token_response(data: dict) -> dict:
    session = requests.Session()
    session.trust_env = False
    try:
        response = session.post(TOKEN_ENDPOINT, data=data, timeout=HTTP_TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        raise YouTubeAuthExpired("Google OAuth could not be reached. Your local work is saved.") from exc
    if response.status_code != 200:
        raise YouTubeAuthExpired("Google rejected the YouTube authorization. Connect the channel again.")
    try:
        token = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise YouTubeAuthExpired("Google returned an invalid OAuth response.") from exc
    if not isinstance(token.get("access_token"), str):
        raise YouTubeAuthExpired("Google did not return a usable YouTube access token.")
    token["expires_at"] = time.time() + int(token.get("expires_in", 3600))
    return token


def _channel_for_token(access_token: str) -> dict:
    session = requests.Session()
    session.trust_env = False
    try:
        response = session.get(
            CHANNELS_ENDPOINT,
            params={"part": "id,snippet", "mine": "true", "maxResults": 1},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=HTTP_TIMEOUT,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise YouTubeAuthExpired("The connected YouTube channel could not be verified.") from exc
    if response.status_code != 200:
        raise YouTubeAuthExpired("Google did not allow this app to verify the YouTube channel.")
    try:
        items = response.json().get("items", [])
        item = items[0]
        channel_id = item["id"]
        title = item["snippet"]["title"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise YouTubeError("This Google account does not have an accessible YouTube channel.") from exc
    return {"id": str(channel_id), "title": str(title)[:240]}


def complete_oauth(code: str, state: str) -> dict:
    if not code or not state:
        raise YouTubeError("The OAuth callback is missing its code or state.")
    digest = hashlib.sha256(state.encode("utf-8")).hexdigest()
    with transaction.atomic():
        pending = YouTubeOAuthState.objects.select_for_update().filter(pk=digest).first()
        if not pending or pending.used_at is not None or pending.expires_at <= timezone.now():
            raise YouTubeError("This YouTube connection request is invalid, expired, or already used.")
        pending.used_at = timezone.now()
        pending.save(update_fields=["used_at"])
        verifier = unprotect_text(pending.verifier_protected)
        redirect_uri = pending.redirect_uri
    client = _client_configuration()
    token = _token_response(
        {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
    )
    channel = _channel_for_token(token["access_token"])
    with transaction.atomic():
        YouTubeCredential.objects.update_or_create(
            pk="youtube", defaults={"protected_blob": protect_json(token)}
        )
        YouTubeConnection.objects.update_or_create(
            pk="youtube",
            defaults={
                "channel_id": channel["id"],
                "channel_title": channel["title"],
                "scopes": list(SCOPES),
            },
        )
    return channel


def disconnect() -> None:
    with transaction.atomic():
        YouTubeOAuthState.objects.all().delete()
        YouTubeConnection.objects.all().delete()
        YouTubeCredential.objects.all().delete()
        job_ids = list(YouTubeUpload.objects.filter(status__in=["queued", "running", "paused"]).values_list("job_id", flat=True))
        Job.objects.filter(pk__in=job_ids, status__in=["queued", "running", "paused"]).update(status="cancelled", error="YouTube was disconnected.", updated_at=timezone.now())
        YouTubeUpload.objects.filter(status__in=["queued", "running", "paused"]).update(
            status="paused", error="Reconnect the bound YouTube channel to continue."
        )


def access_token(*, force_refresh: bool = False, expected_channel_id: str | None = None) -> str:
    # Read the channel and its credential from one database snapshot. A later
    # reconnect cannot swap the local token used by this particular request.
    with transaction.atomic():
        connection = YouTubeConnection.objects.filter(pk="youtube").first()
        credential = YouTubeCredential.objects.filter(pk="youtube").first()
        if expected_channel_id and (not connection or connection.channel_id != expected_channel_id):
            raise YouTubeAuthExpired("The connected channel changed. Reconnect the channel confirmed for this upload.")
        original_blob = bytes(credential.protected_blob) if credential else b""
        bound_channel = connection.channel_id if connection else None
    if not credential:
        raise YouTubeAuthExpired("Connect a YouTube channel before uploading.")
    token = unprotect_json(credential.protected_blob)
    current = token.get("access_token")
    if not force_refresh and isinstance(current, str) and float(token.get("expires_at", 0)) > time.time() + 60:
        return current
    refresh_token = token.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise YouTubeAuthExpired("The YouTube authorization expired. Reconnect the channel.")
    client = _client_configuration()
    try:
        refreshed = _token_response(
            {
                "client_id": client["client_id"],
                "client_secret": client["client_secret"],
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        )
    except YouTubeAuthExpired:
        with transaction.atomic():
            matching = YouTubeCredential.objects.filter(pk="youtube", protected_blob=original_blob)
            if matching.exists():
                matching.delete()
                YouTubeConnection.objects.filter(pk="youtube", channel_id=bound_channel).delete()
        raise
    refreshed["refresh_token"] = refresh_token
    with transaction.atomic():
        if expected_channel_id and not YouTubeConnection.objects.filter(pk="youtube", channel_id=expected_channel_id).exists():
            raise YouTubeAuthExpired("The connected channel changed during token refresh.")
        if not YouTubeCredential.objects.filter(pk="youtube", protected_blob=original_blob).update(protected_blob=protect_json(refreshed), updated_at=timezone.now()):
            raise YouTubeAuthExpired("YouTube credentials changed during refresh. Retry after reconnecting.")
    return refreshed["access_token"]


def _error_reasons(response) -> set[str]:
    try:
        errors = response.json().get("error", {}).get("errors", [])
        return {str(item.get("reason", "")) for item in errors if isinstance(item, dict)}
    except (ValueError, AttributeError, TypeError):
        return set()


def _raise_api_error(response) -> None:
    reasons = _error_reasons(response)
    if response.status_code == 429 or response.status_code == 403 and reasons.intersection(
        {"quotaExceeded", "dailyLimitExceeded", "uploadLimitExceeded", "rateLimitExceeded"}
    ):
        raise YouTubeQuotaPaused("YouTube upload quota is unavailable. The local upload is paused.")
    if response.status_code in {401, 403}:
        raise YouTubeAuthExpired("The YouTube authorization expired or lost access. Reconnect the channel.")
    raise YouTubeError(f"YouTube rejected the upload (HTTP {response.status_code}).")


def _request(method: str, url: str, *, expected_channel_id: str | None = None, **kwargs):
    session = requests.Session()
    session.trust_env = False
    headers = dict(kwargs.pop("headers", {}))
    headers["Authorization"] = f"Bearer {access_token(expected_channel_id=expected_channel_id)}"
    return session.request(
        method, url, headers=headers, timeout=HTTP_TIMEOUT, allow_redirects=False, **kwargs
    )


def _start_session(upload: YouTubeUpload, path: Path) -> str:
    content_type = mimetypes.guess_type(path.name)[0] or "video/mp4"
    body = {
        "snippet": {
            "title": upload.title,
            "description": upload.description,
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": upload.privacy,
            "selfDeclaredMadeForKids": upload.made_for_kids,
            "containsSyntheticMedia": upload.contains_synthetic_media,
        },
    }
    try:
        response = _request(
            "POST",
            UPLOAD_ENDPOINT,
            expected_channel_id=upload.channel_id,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(upload.media_size),
                "X-Upload-Content-Type": content_type,
            },
            json=body,
        )
    except requests.RequestException as exc:
        raise GenerationUnavailable("YouTube could not be reached. The local upload is saved.") from exc
    if response.status_code not in {200, 201}:
        _raise_api_error(response)
    location = response.headers.get("Location", "")
    if not location.startswith("https://www.googleapis.com/"):
        raise YouTubeError("YouTube did not return a valid resumable upload session.")
    upload.session_protected = protect_text(location)
    upload.status = "running"
    upload.save(update_fields=["session_protected", "status", "updated_at"])
    return location


def _completion(response) -> str:
    try:
        video_id = response.json()["id"]
    except (ValueError, KeyError, TypeError) as exc:
        raise YouTubeNeedsReconciliation(
            "YouTube accepted the final bytes but did not return a verifiable video ID. Reconcile explicitly."
        ) from exc
    if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", video_id):
        raise YouTubeNeedsReconciliation("YouTube returned an invalid video ID. Reconcile explicitly.")
    return video_id


def probe_session(upload: YouTubeUpload) -> tuple[str, int, str]:
    if not upload.session_protected:
        raise YouTubeError("This upload has no resumable session to probe.")
    uri = unprotect_text(upload.session_protected)
    try:
        response = _request(
            "PUT",
            uri,
            expected_channel_id=upload.channel_id,
            headers={"Content-Length": "0", "Content-Range": f"bytes */{upload.media_size}"},
            data=b"",
        )
    except requests.RequestException as exc:
        raise YouTubeNeedsReconciliation(
            "YouTube upload status is uncertain. Reconcile again after connectivity returns."
        ) from exc
    if response.status_code in {200, 201}:
        return "complete", upload.media_size, _completion(response)
    if response.status_code == 308:
        match = re.fullmatch(r"bytes=0-(\d+)", response.headers.get("Range", ""))
        next_byte = int(match.group(1)) + 1 if match else 0
        if next_byte > upload.media_size:
            raise YouTubeNeedsReconciliation("YouTube returned an invalid resumable upload offset.")
        return "resume", next_byte, ""
    if response.status_code == 404:
        raise SessionExpired("The YouTube resumable session expired. An explicit restart is required.")
    _raise_api_error(response)


def _mark_complete(upload: YouTubeUpload, video_id: str) -> None:
    upload.status = "complete"
    upload.progress = 100
    upload.next_byte = upload.media_size
    upload.video_id = video_id
    upload.error = ""
    upload.needs_reconciliation = False
    upload.session_protected = b""
    upload.save(
        update_fields=[
            "status", "progress", "next_byte", "video_id", "error",
            "needs_reconciliation", "session_protected", "updated_at",
        ]
    )


def _reconcile_after_uncertain(upload: YouTubeUpload) -> int:
    try:
        state, next_byte, video_id = probe_session(upload)
    except (YouTubeNeedsReconciliation, SessionExpired):
        upload.status = "needs_reconciliation"
        upload.needs_reconciliation = True
        upload.error = "YouTube completion is uncertain. Use the explicit reconcile action before retrying."
        upload.save(update_fields=["status", "needs_reconciliation", "error", "updated_at"])
        raise YouTubeNeedsReconciliation(upload.error) from None
    if state == "complete":
        _mark_complete(upload, video_id)
        return upload.media_size
    upload.next_byte = next_byte
    upload.save(update_fields=["next_byte", "updated_at"])
    return next_byte


def perform_upload(upload: YouTubeUpload, *, is_cancelled=lambda: False) -> str:
    if upload.status == 'complete' and upload.video_id:
        return upload.video_id
    if upload.needs_reconciliation:
        if upload.status == "session_expired":
            raise SessionExpired("The YouTube resumable session expired. An explicit restart is required.")
        raise YouTubeNeedsReconciliation("Reconcile the uncertain YouTube upload before retrying it.")
    if is_cancelled():
        raise InterruptedError("YouTube upload cancelled.")
    from .shorts import resolve_short_export

    artifact = resolve_short_export(upload.preview.short_revision_id)
    path = Path(artifact["path"]).resolve()
    if artifact["sha256"] != upload.media_sha256 or path.stat().st_size != upload.media_size:
        raise YouTubeError("The exported Short changed after confirmation. Create a new YouTube preview.")
    connection = YouTubeConnection.objects.filter(pk="youtube").first()
    if not connection or connection.channel_id != upload.channel_id:
        raise YouTubeAuthExpired("Reconnect the same YouTube channel used by this preview.")
    existing_session = bool(upload.session_protected)
    session_uri = unprotect_text(upload.session_protected) if existing_session else _start_session(upload, path)
    if existing_session:
        state, offset, video_id = probe_session(upload)
        if state == "complete":
            _mark_complete(upload, video_id)
            return video_id
    else:
        offset = 0
    content_type = mimetypes.guess_type(path.name)[0] or "video/mp4"
    with path.open("rb") as handle:
        previous_offset, stalled_attempts = -1, 0
        while offset < upload.media_size:
            if is_cancelled():
                upload.status = "cancelled"
                upload.error = "Cancelled by you."
                upload.save(update_fields=["status", "error", "updated_at"])
                raise InterruptedError("YouTube upload cancelled.")
            stalled_attempts = stalled_attempts + 1 if offset <= previous_offset else 0
            if stalled_attempts >= 3:
                raise GenerationUnavailable("YouTube made no upload progress after three retries. Retry the saved session later.")
            if stalled_attempts:
                time.sleep(min(2 ** (stalled_attempts - 1), 4))
            previous_offset = offset
            handle.seek(offset)
            chunk = handle.read(min(CHUNK_SIZE, upload.media_size - offset))
            end = offset + len(chunk) - 1
            try:
                response = _request(
                    "PUT",
                    session_uri,
                    expected_channel_id=upload.channel_id,
                    headers={
                        "Content-Type": content_type,
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {offset}-{end}/{upload.media_size}",
                    },
                    data=chunk,
                )
            except requests.RequestException:
                offset = _reconcile_after_uncertain(upload)
                if upload.status == "complete":
                    return upload.video_id
                continue
            if response.status_code in {200, 201}:
                video_id = _completion(response)
                _mark_complete(upload, video_id)
                return video_id
            if response.status_code == 308:
                match = re.fullmatch(r"bytes=0-(\d+)", response.headers.get("Range", ""))
                confirmed = int(match.group(1)) + 1 if match else 0
                if confirmed <= offset or confirmed > upload.media_size:
                    offset = _reconcile_after_uncertain(upload)
                    if upload.status == "complete":
                        return upload.video_id
                else:
                    offset = confirmed
                    upload.next_byte = offset
                    upload.progress = min(99, int(offset * 100 / upload.media_size))
                    upload.save(update_fields=["next_byte", "progress", "updated_at"])
                    if upload.job_id:
                        Job.objects.filter(pk=upload.job_id, status="running").update(progress=upload.progress)
                continue
            if response.status_code >= 500:
                offset = _reconcile_after_uncertain(upload)
                if upload.status == "complete":
                    return upload.video_id
                continue
            _raise_api_error(response)
    raise YouTubeNeedsReconciliation("YouTube upload ended without a verifiable completion response.")


def youtube_upload_job(job: Job):
    upload = YouTubeUpload.objects.select_related("preview").get(pk=job.payload["upload_id"], job=job)
    # A worker may restart after Google completion was saved but before the
    # generic Job row was finalized. Never initiate another upload in that gap.
    if upload.status == 'complete' and upload.video_id:
        return {"upload_id": upload.id, "video_id": upload.video_id, "video_url": f"https://youtu.be/{upload.video_id}"}, {}
    upload.status = "running"
    upload.error = ""
    upload.save(update_fields=["status", "error", "updated_at"])
    try:
        video_id = perform_upload(
            upload, is_cancelled=lambda: not Job.objects.filter(pk=job.pk, status="running").exists()
        )
    except YouTubeQuotaPaused as exc:
        upload.status = "paused"
        upload.error = str(exc)
        upload.save(update_fields=["status", "error", "updated_at"])
        raise
    except YouTubeAuthExpired as exc:
        upload.status = "paused"
        upload.error = str(exc)
        upload.save(update_fields=["status", "error", "updated_at"])
        raise
    except YouTubeNeedsReconciliation as exc:
        upload.status = "needs_reconciliation"
        upload.needs_reconciliation = True
        upload.error = str(exc)
        upload.save(update_fields=["status", "needs_reconciliation", "error", "updated_at"])
        raise
    except SessionExpired as exc:
        upload.status = "session_expired"
        upload.needs_reconciliation = True
        upload.error = str(exc)
        upload.save(update_fields=["status", "needs_reconciliation", "error", "updated_at"])
        raise YouTubeNeedsReconciliation(str(exc)) from None
    except GenerationUnavailable as exc:
        upload.status = "paused"
        upload.error = str(exc)
        upload.save(update_fields=["status", "error", "updated_at"])
        raise
    except InterruptedError:
        upload.status = "cancelled"
        upload.error = "Cancelled by you."
        upload.save(update_fields=["status", "error", "updated_at"])
        raise
    except Exception:
        upload.status = "failed"
        upload.error = "YouTube upload failed. Your local Short is unchanged."
        upload.save(update_fields=["status", "error", "updated_at"])
        raise
    return {"upload_id": upload.id, "video_id": video_id, "video_url": f"https://youtu.be/{video_id}"}, {}


def reconcile(upload: YouTubeUpload, action: str, *, confirmed: bool = False) -> YouTubeUpload:
    if upload.job_id and upload.job.worker_active:
        raise YouTubeError("The upload worker is still active. Cancel it or wait before reconciling.")
    if not upload.needs_reconciliation:
        raise YouTubeError("Only an uncertain YouTube upload can be reconciled.")
    if action == "probe":
        if not upload.session_protected:
            raise YouTubeError("This upload has no resumable session to reconcile.")
        try:
            state, offset, video_id = probe_session(upload)
        except SessionExpired as exc:
            upload.status = "session_expired"
            upload.needs_reconciliation = True
            upload.error = str(exc)
            upload.save(update_fields=["status", "needs_reconciliation", "error", "updated_at"])
            return upload
        except YouTubeNeedsReconciliation as exc:
            upload.status = "needs_reconciliation"
            upload.needs_reconciliation = True
            upload.error = str(exc)
            upload.save(update_fields=["status", "needs_reconciliation", "error", "updated_at"])
            return upload
        if state == "complete":
            _mark_complete(upload, video_id)
            if upload.job_id:
                Job.objects.filter(pk=upload.job_id).update(
                    status="complete", progress=100, error="",
                    result={"upload_id": upload.id, "video_id": video_id, "video_url": f"https://youtu.be/{video_id}"},
                )
            return upload
        upload.next_byte = offset
        upload.status = "queued"
        upload.needs_reconciliation = False
        upload.error = ""
        upload.save(update_fields=["next_byte", "status", "needs_reconciliation", "error", "updated_at"])
    elif action == "restart":
        if upload.status != "session_expired" or not confirmed:
            raise YouTubeError("Restart requires an expired session and explicit confirmation.")
        upload.session_protected = b""
        upload.next_byte = 0
        upload.progress = 0
        upload.status = "queued"
        upload.needs_reconciliation = False
        upload.error = ""
        upload.save(
            update_fields=[
                "session_protected", "next_byte", "progress", "status",
                "needs_reconciliation", "error", "updated_at",
            ]
        )
    else:
        raise YouTubeError("action must be 'probe' or 'restart'.")
    if upload.job_id:
        Job.objects.filter(pk=upload.job_id, worker_active=False).update(
            status="queued", progress=upload.progress, error=""
        )
    return upload
