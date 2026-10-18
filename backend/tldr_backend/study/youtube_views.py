"""REST boundary for explicit, channel-bound YouTube uploads."""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Job
from .youtube import (
    SecretStorageUnavailable,
    YouTubeError,
    begin_oauth,
    complete_oauth,
    configuration_status,
    disconnect as disconnect_youtube,
    reconcile,
)
from .youtube_models import YouTubeConnection, YouTubePreview, YouTubeUpload


def _error(detail: str, status: int = 400):
    return Response({"detail": detail}, status=status)


def serialize_upload(upload: YouTubeUpload) -> dict:
    """Return only public state; encrypted credentials/session URIs never serialize."""
    return {
        "id": upload.id,
        "status": upload.status,
        "progress": upload.progress,
        "title": upload.title,
        "description": upload.description,
        "privacy": upload.privacy,
        "made_for_kids": upload.made_for_kids,
        "contains_synthetic_media": upload.contains_synthetic_media,
        "video_id": upload.video_id or None,
        "video_url": f"https://youtu.be/{upload.video_id}" if upload.video_id else None,
        "error": upload.error,
        "needs_reconciliation": upload.needs_reconciliation,
        "created_at": upload.created_at.isoformat(),
        "updated_at": upload.updated_at.isoformat(),
    }


def serialize_job(job: Job | None) -> dict | None:
    if not job:
        return None
    return {
        "id": job.id,
        "course": job.course_id,
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress,
        "error": job.error,
        "result": job.result,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


@api_view(["GET"])
def status(request):
    return Response(configuration_status())


@api_view(["POST"])
def connect(request):
    redirect_uri = request.build_absolute_uri("/api/youtube/callback/")
    try:
        return Response({"authorization_url": begin_oauth(redirect_uri)})
    except YouTubeError as exc:
        return _error(str(exc), 409)


@api_view(["GET"])
def callback(request):
    if request.query_params.get("error"):
        return _error("Google did not authorize the YouTube connection.", 400)
    try:
        channel = complete_oauth(
            request.query_params.get("code", ""), request.query_params.get("state", "")
        )
    except (YouTubeError, SecretStorageUnavailable) as exc:
        return _error(str(exc), 400)
    return Response({"connected": True, "channel": channel})


@api_view(["POST"])
def disconnect(request):
    disconnect_youtube()
    return Response(status=204)


@api_view(["POST"])
def preview(request, revision_id: int):
    connection = YouTubeConnection.objects.filter(pk="youtube").first()
    if not connection:
        return _error("Connect a YouTube channel before creating a preview.", 409)
    try:
        from .shorts import resolve_short_export

        artifact = resolve_short_export(revision_id)
        path = Path(artifact["path"]).resolve()
        media_size = path.stat().st_size
        media_sha256 = str(artifact["sha256"])
        title = str(artifact["title"]).strip()[:100]
        course_id = int(artifact["course_id"])
    except (ValueError, KeyError, OSError, TypeError) as exc:
        return _error(str(exc) or "Export this Short before preparing a YouTube upload.", 409)
    if not title:
        title = "TLDR Short"
    item = YouTubePreview.objects.create(
        short_revision_id=revision_id,
        course_id=course_id,
        channel_id=connection.channel_id,
        channel_title=connection.channel_title,
        media_sha256=media_sha256,
        media_size=media_size,
        title=title,
        description=str(artifact.get("attribution", "")),
        privacy="private",
        expires_at=timezone.now() + timedelta(hours=24),
    )
    return Response(
        {
            "preview_id": item.id,
            "channel": {"id": item.channel_id, "title": item.channel_title},
            "title": item.title,
            "description": item.description,
            "privacy": "private",
            "media_sha256": item.media_sha256,
            "expires_at": item.expires_at.isoformat(),
        }
    )


def _confirmed_metadata(data) -> tuple[dict | None, Response | None]:
    if data.get("confirmed") is not True:
        return None, _error("Explicit upload confirmation is required.")
    title = data.get("title")
    description = data.get("description", "")
    privacy = data.get("privacy", "private")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 100:
        return None, _error("title must contain 1 to 100 characters.")
    if not isinstance(description, str) or len(description) > 5000:
        return None, _error("description must contain at most 5,000 characters.")
    if privacy not in {"private", "unlisted", "public"}:
        return None, _error("privacy must be private, unlisted, or public.")
    if type(data.get("made_for_kids")) is not bool:
        return None, _error("made_for_kids must be explicitly true or false.")
    if type(data.get("contains_synthetic_media")) is not bool:
        return None, _error("contains_synthetic_media must be explicitly true or false.")
    return {
        "title": title.strip(),
        "description": description,
        "privacy": privacy,
        "made_for_kids": data["made_for_kids"],
        "contains_synthetic_media": data["contains_synthetic_media"],
    }, None


@api_view(["POST"])
def create_upload(request):
    metadata, error = _confirmed_metadata(request.data)
    if error:
        return error
    try:
        preview_id = int(request.data.get("preview_id"))
    except (TypeError, ValueError):
        return _error("preview_id is required.")
    try:
        with transaction.atomic():
            item = YouTubePreview.objects.select_for_update().get(pk=preview_id)
            if item.expires_at <= timezone.now():
                return _error("This YouTube preview expired. Create a new preview.", 409)
            connection = YouTubeConnection.objects.filter(pk="youtube").first()
            if not connection or connection.channel_id != item.channel_id:
                return _error("Reconnect the same YouTube channel shown in the preview.", 409)
            from .shorts import resolve_short_export

            artifact = resolve_short_export(item.short_revision_id)
            path = Path(artifact["path"]).resolve()
            if (
                str(artifact["sha256"]) != item.media_sha256
                or path.stat().st_size != item.media_size
                or int(artifact["course_id"]) != item.course_id
            ):
                return _error("The exported Short changed. Create a new YouTube preview.", 409)
            required_attribution = artifact.get("attribution", "")
            if required_attribution and required_attribution not in metadata['description']:
                return _error("Keep the gameplay creator attribution in the description.", 400)
            binding = {
                "preview_id": item.id,
                "channel_id": item.channel_id,
                "media_sha256": item.media_sha256,
                **metadata,
            }
            metadata_hash = hashlib.sha256(
                json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            idempotency_key = hashlib.sha256(
                json.dumps(binding, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            existing = YouTubeUpload.objects.filter(preview=item).select_related("job").first()
            if existing:
                if existing.idempotency_key != idempotency_key:
                    return _error("This preview was already confirmed with different metadata.", 409)
                upload, job = existing, existing.job
            else:
                upload = YouTubeUpload.objects.create(
                    preview=item,
                    course_id=item.course_id,
                    channel_id=item.channel_id,
                    media_sha256=item.media_sha256,
                    media_size=item.media_size,
                    metadata_hash=metadata_hash,
                    idempotency_key=idempotency_key,
                    status="queued",
                    **metadata,
                )
                job = Job.objects.create(
                    course_id=item.course_id,
                    kind="youtube_upload",
                    payload={"upload_id": upload.id},
                )
                upload.job = job
                upload.save(update_fields=["job", "updated_at"])
    except YouTubePreview.DoesNotExist:
        return _error("YouTube preview not found.", 404)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        return _error(str(exc) or "The Short export is unavailable.", 409)
    return Response({"upload": serialize_upload(upload), "job": serialize_job(job)}, status=202)


@api_view(["GET"])
def upload_status(request, upload_id: int):
    upload = YouTubeUpload.objects.filter(pk=upload_id).first()
    if not upload:
        return _error("YouTube upload not found.", 404)
    return Response(serialize_upload(upload))


@api_view(["POST"])
def reconcile_upload(request, upload_id: int):
    upload = YouTubeUpload.objects.filter(pk=upload_id).select_related("job").first()
    if not upload:
        return _error("YouTube upload not found.", 404)
    try:
        upload = reconcile(
            upload,
            request.data.get("action", ""),
            confirmed=request.data.get("confirmed") is True,
        )
    except (YouTubeError, SecretStorageUnavailable) as exc:
        return _error(str(exc), 409)
    upload.refresh_from_db()
    return Response({"upload": serialize_upload(upload), "job": serialize_job(upload.job)})
