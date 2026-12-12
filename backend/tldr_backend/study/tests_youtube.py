import base64
import hashlib
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import requests
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from . import youtube, youtube_views
from .models import Course, Job
from .shorts_models import ShortDraft, ShortRevision, ShortSeries
from .youtube_models import (
    YouTubeConnection,
    YouTubeOAuthState,
    YouTubePreview,
    YouTubeUpload,
)


class FakeResponse:
    def __init__(self, status_code, body=None, headers=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._body


class WindowsSecretStoreTests(SimpleTestCase):
    def test_real_dpapi_round_trip_when_available(self):
        if os.name != "nt":
            self.skipTest("Windows DPAPI is unavailable")
        plaintext = b"synthetic-youtube-secret"
        encrypted = youtube._dpapi_protect(plaintext)
        self.assertNotIn(plaintext, encrypted)
        self.assertEqual(youtube._dpapi_unprotect(encrypted), plaintext)


class YouTubeTestCase(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.override = override_settings(DATA_ROOT=root, MEDIA_ROOT=root / "media")
        self.override.enable()
        (root / "media").mkdir()
        self.protect = patch.object(
            youtube,
            "_dpapi_protect",
            side_effect=lambda value: b"DPAPI:" + base64.b64encode(value),
        )
        self.unprotect = patch.object(
            youtube,
            "_dpapi_unprotect",
            side_effect=lambda value: base64.b64decode(value.removeprefix(b"DPAPI:")),
        )
        self.protect.start()
        self.unprotect.start()
        self.factory = APIRequestFactory()
        self.course = Course.objects.create(name="Course")
        self.series = ShortSeries.objects.create(course=self.course, title="Series")
        self.short = ShortDraft.objects.create(
            series=self.series,
            order=1,
            title="Draft",
            concept="Concept",
            definition={"version": 1},
        )
        self.revision = ShortRevision.objects.create(
            short=self.short,
            number=1,
            title="Bound title",
            definition={"version": 1},
            manifest={"duration_seconds": 30},
        )
        self.movie = root / "media" / "short.mp4"
        self.movie.write_bytes(b"video-bytes")
        self.digest = hashlib.sha256(self.movie.read_bytes()).hexdigest()
        self.artifact = {
            "path": self.movie,
            "sha256": self.digest,
            "title": self.revision.title,
            "course_id": self.course.id,
        }

    def tearDown(self):
        self.unprotect.stop()
        self.protect.stop()
        self.override.disable()
        self.temp.cleanup()

    def connect_channel(self, channel_id="channel-a"):
        return YouTubeConnection.objects.create(
            channel_id=channel_id,
            channel_title="Study Channel",
            scopes=list(youtube.SCOPES),
        )

    def make_preview(self, **overrides):
        values = {
            "short_revision": self.revision,
            "course": self.course,
            "channel_id": "channel-a",
            "channel_title": "Study Channel",
            "media_sha256": self.digest,
            "media_size": self.movie.stat().st_size,
            "title": "Bound title",
            "description": "",
            "privacy": "private",
            "expires_at": timezone.now() + timezone.timedelta(hours=1),
        }
        values.update(overrides)
        return YouTubePreview.objects.create(**values)

    def make_upload(self, **overrides):
        preview = overrides.pop("preview", None) or self.make_preview()
        values = {
            "preview": preview,
            "course": self.course,
            "channel_id": preview.channel_id,
            "media_sha256": preview.media_sha256,
            "media_size": preview.media_size,
            "title": preview.title,
            "description": "Description",
            "privacy": "private",
            "made_for_kids": False,
            "contains_synthetic_media": True,
            "metadata_hash": "a" * 64,
            "idempotency_key": hashlib.sha256(os.urandom(16)).hexdigest(),
        }
        values.update(overrides)
        return YouTubeUpload.objects.create(**values)


class OAuthTests(YouTubeTestCase):
    @patch.object(youtube.os, "name", "nt")
    @patch.dict(
        os.environ,
        {"TLDR_YOUTUBE_CLIENT_ID": "desktop-id", "TLDR_YOUTUBE_CLIENT_SECRET": "desktop-secret"},
        clear=False,
    )
    def test_pkce_state_is_hashed_protected_and_one_use(self):
        url = youtube.begin_oauth("http://127.0.0.1:8000/api/youtube/callback/")
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(set(query["scope"][0].split()), set(youtube.SCOPES))
        raw_state = query["state"][0]
        pending = YouTubeOAuthState.objects.get()
        self.assertEqual(pending.pk, hashlib.sha256(raw_state.encode("ascii")).hexdigest())
        self.assertNotIn(raw_state.encode(), bytes(pending.verifier_protected))
        verifier = youtube.unprotect_text(pending.verifier_protected)
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(query["code_challenge"], [expected])

        with patch.object(youtube, "_token_response", return_value={"access_token": "access", "refresh_token": "refresh", "expires_at": 99}), patch.object(
            youtube, "_channel_for_token", return_value={"id": "channel-a", "title": "Study Channel"}
        ):
            self.assertEqual(youtube.complete_oauth("code", raw_state)["id"], "channel-a")
            with self.assertRaisesRegex(youtube.YouTubeError, "already used"):
                youtube.complete_oauth("code", raw_state)

    @patch.object(youtube.os, "name", "nt")
    @patch.dict(
        os.environ,
        {"TLDR_YOUTUBE_CLIENT_ID": "desktop-id", "TLDR_YOUTUBE_CLIENT_SECRET": "desktop-secret"},
        clear=False,
    )
    def test_expired_oauth_state_is_rejected_before_exchange(self):
        url = youtube.begin_oauth("http://127.0.0.1:8000/api/youtube/callback/")
        state = parse_qs(urlsplit(url).query)["state"][0]
        YouTubeOAuthState.objects.update(expires_at=timezone.now() - timezone.timedelta(seconds=1))
        with patch.object(youtube, "_token_response") as exchange:
            with self.assertRaisesRegex(youtube.YouTubeError, "expired"):
                youtube.complete_oauth("code", state)
        exchange.assert_not_called()

    def test_dpapi_storage_round_trip_has_no_plaintext(self):
        payload = {"refresh_token": "never-store-me-plain"}
        encrypted = youtube.protect_json(payload)
        self.assertNotIn(b"never-store-me-plain", encrypted)
        self.assertEqual(youtube.unprotect_json(encrypted), payload)

    def test_unsupported_platform_has_no_plaintext_fallback(self):
        self.protect.stop()
        try:
            with patch.object(youtube.os, "name", "posix"):
                with self.assertRaises(youtube.SecretStorageUnavailable):
                    youtube._dpapi_protect(b"secret")
        finally:
            self.protect.start()


class ConfirmationTests(YouTubeTestCase):
    def _confirm(self, preview, **overrides):
        body = {
            "preview_id": preview.id,
            "title": "Edited title",
            "description": "Edited description",
            "made_for_kids": False,
            "contains_synthetic_media": True,
            "confirmed": True,
        }
        body.update(overrides)
        request = self.factory.post("/api/youtube/uploads/", body, format="json")
        with patch("study.shorts.resolve_short_export", return_value=self.artifact):
            return youtube_views.create_upload(request)

    def test_preview_keeps_required_gameplay_attribution(self):
        self.connect_channel()
        self.artifact['attribution'] = 'Gameplay: Synthetic creator. CC BY.'
        request = self.factory.post(f'/api/short-revisions/{self.revision.pk}/youtube-preview/', {}, format='json')
        with patch('study.shorts.resolve_short_export', return_value=self.artifact):
            response = youtube_views.preview(request, self.revision.pk)
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.artifact['attribution'], response.data['description'])
        preview = YouTubePreview.objects.get(pk=response.data['preview_id'])
        self.assertEqual(self._confirm(preview, description='removed').status_code, 400)
        self.assertEqual(self._confirm(preview, description=self.artifact['attribution']).status_code, 202)

    def test_confirmation_required_and_privacy_defaults_private(self):
        self.connect_channel()
        preview = self.make_preview()
        rejected = self._confirm(preview, confirmed=False)
        self.assertEqual(rejected.status_code, 400)
        accepted = self._confirm(preview)
        self.assertEqual(accepted.status_code, 202)
        upload = YouTubeUpload.objects.get()
        self.assertEqual(upload.privacy, "private")
        self.assertEqual(upload.title, "Edited title")
        self.assertTrue(upload.contains_synthetic_media)

    def test_preview_requires_current_explicit_human_approval(self):
        self.connect_channel()
        request = self.factory.post(
            f"/api/short-revisions/{self.revision.id}/youtube-preview/", {}, format="json"
        )
        response = youtube_views.preview(request, self.revision.id)
        self.assertEqual(response.status_code, 409)
        self.assertIn("explicit human review", response.data["detail"])

    def test_preview_channel_binding_rejects_different_reconnection(self):
        self.connect_channel("channel-b")
        response = self._confirm(self.make_preview(channel_id="channel-a"))
        self.assertEqual(response.status_code, 409)
        self.assertIn("same YouTube channel", response.data["detail"])

    def test_retry_is_idempotent_and_changed_metadata_requires_new_preview(self):
        self.connect_channel()
        preview = self.make_preview()
        first = self._confirm(preview)
        second = self._confirm(preview)
        changed = self._confirm(preview, title="Another title")
        self.assertEqual(first.data["upload"]["id"], second.data["upload"]["id"])
        self.assertEqual(YouTubeUpload.objects.count(), 1)
        self.assertEqual(Job.objects.filter(kind="youtube_upload").count(), 1)
        self.assertEqual(changed.status_code, 409)

    def test_serialization_excludes_protected_session(self):
        upload = self.make_upload(session_protected=youtube.protect_text("https://secret-session"))
        data = youtube_views.serialize_upload(upload)
        rendered = repr(data)
        self.assertNotIn("session", data)
        self.assertNotIn("secret-session", rendered)
        self.assertNotIn("token", rendered)


class ResumableUploadTests(YouTubeTestCase):
    def setUp(self):
        super().setUp()
        self.connect_channel()

    def _run(self, upload, responses, cancelled=lambda: False):
        with patch("study.shorts.resolve_short_export", return_value=self.artifact), patch.object(
            youtube, "_request", side_effect=responses
        ) as request:
            result = youtube.perform_upload(upload, is_cancelled=cancelled)
        return result, request

    def test_success_uses_confirmed_metadata_and_clears_session(self):
        upload = self.make_upload()
        result, request = self._run(
            upload,
            [
                FakeResponse(200, headers={"Location": "https://www.googleapis.com/upload/session/1"}),
                FakeResponse(201, {"id": "video_id_01"}),
            ],
        )
        self.assertEqual(result, "video_id_01")
        upload.refresh_from_db()
        self.assertEqual(upload.status, "complete")
        self.assertEqual(bytes(upload.session_protected), b"")
        initiation = request.call_args_list[0].kwargs["json"]
        self.assertEqual(initiation["snippet"]["title"], upload.title)
        self.assertEqual(initiation["status"]["privacyStatus"], "private")
        self.assertTrue(initiation["status"]["containsSyntheticMedia"])

    def test_interrupted_chunk_probes_and_resumes(self):
        upload = self.make_upload()
        result, request = self._run(
            upload,
            [
                FakeResponse(200, headers={"Location": "https://www.googleapis.com/upload/session/2"}),
                requests.ConnectionError("response lost"),
                FakeResponse(308),
                FakeResponse(201, {"id": "video_id_02"}),
            ],
        )
        self.assertEqual(result, "video_id_02")
        self.assertEqual(request.call_count, 4)

    def test_lost_final_response_probe_can_confirm_completion(self):
        upload = self.make_upload()
        result, request = self._run(
            upload,
            [
                FakeResponse(200, headers={"Location": "https://www.googleapis.com/upload/session/complete"}),
                requests.ConnectionError("final response lost"),
                FakeResponse(201, {"id": "video_id_03"}),
            ],
        )
        self.assertEqual(result, "video_id_03")
        upload.refresh_from_db()
        self.assertEqual(upload.status, "complete")
        self.assertEqual(request.call_count, 3)

    def test_ambiguous_completion_requires_reconciliation(self):
        upload = self.make_upload()
        with self.assertRaises(youtube.YouTubeNeedsReconciliation), patch(
            "study.shorts.resolve_short_export", return_value=self.artifact
        ), patch.object(
            youtube,
            "_request",
            side_effect=[
                FakeResponse(200, headers={"Location": "https://www.googleapis.com/upload/session/3"}),
                requests.ConnectionError("response lost"),
                requests.ConnectionError("probe lost"),
            ],
        ):
            youtube.perform_upload(upload)
        upload.refresh_from_db()
        self.assertTrue(upload.needs_reconciliation)
        self.assertEqual(upload.status, "needs_reconciliation")

    def test_existing_session_is_probed_and_expiry_does_not_blind_restart(self):
        upload = self.make_upload(
            session_protected=youtube.protect_text("https://www.googleapis.com/upload/session/expired")
        )
        with patch("study.shorts.resolve_short_export", return_value=self.artifact), patch.object(
            youtube, "_request", return_value=FakeResponse(404)
        ) as request:
            with self.assertRaises(youtube.SessionExpired):
                youtube.perform_upload(upload)
        self.assertEqual(request.call_count, 1)

    def test_cancel_stops_before_any_google_request(self):
        upload = self.make_upload()
        with patch("study.shorts.resolve_short_export", return_value=self.artifact), patch.object(
            youtube, "_request"
        ) as request:
            with self.assertRaises(InterruptedError):
                youtube.perform_upload(upload, is_cancelled=lambda: True)
        request.assert_not_called()

    def test_quota_response_pauses_without_restart(self):
        upload = self.make_upload()
        quota = FakeResponse(
            403,
            {"error": {"errors": [{"reason": "quotaExceeded"}]}},
        )
        with patch("study.shorts.resolve_short_export", return_value=self.artifact), patch.object(
            youtube, "_request", return_value=quota
        ) as request:
            with self.assertRaises(youtube.YouTubeQuotaPaused):
                youtube.perform_upload(upload)
        self.assertEqual(request.call_count, 1)

    def test_explicit_restart_requires_confirmed_expired_session(self):
        upload = self.make_upload(
            status="session_expired",
            needs_reconciliation=True,
            session_protected=youtube.protect_text("https://www.googleapis.com/upload/session/expired"),
        )
        with self.assertRaisesRegex(youtube.YouTubeError, "explicit confirmation"):
            youtube.reconcile(upload, "restart", confirmed=False)
        restarted = youtube.reconcile(upload, "restart", confirmed=True)
        self.assertEqual(restarted.status, "queued")
        self.assertEqual(bytes(restarted.session_protected), b"")
        self.assertFalse(restarted.needs_reconciliation)


    def test_repeated_no_progress_pauses_without_discarding_session(self):
        upload = self.make_upload()
        responses = [FakeResponse(200, headers={"Location":"https://www.googleapis.com/upload/session/retry"})]
        for _ in range(3):
            responses.extend([FakeResponse(500), FakeResponse(308)])
        with patch.object(youtube.time, 'sleep'):
            with self.assertRaises(youtube.GenerationUnavailable):
                self._run(upload, responses)
        upload.refresh_from_db()
        self.assertTrue(upload.session_protected)


class YouTubeConnectionRaceTests(YouTubeTestCase):
    def test_recovered_completed_upload_never_sends_again(self):
        from .jobs import run_job
        job = Job.objects.create(course=self.course, kind='youtube_upload', status='running')
        upload = self.make_upload(job=job, status='complete', video_id='already_uploaded')
        job.payload = {'upload_id': upload.pk}
        job.save(update_fields=['payload'])
        with patch.object(youtube, '_request') as request:
            run_job(job)
        request.assert_not_called()
        job.refresh_from_db()
        upload.refresh_from_db()
        self.assertEqual(job.status, 'complete')
        self.assertEqual(upload.video_id, 'already_uploaded')
        self.assertEqual(upload.status, 'complete')


    def test_request_rejects_channel_switch_before_sending(self):
        from .youtube_models import YouTubeCredential
        import time
        self.connect_channel('channel-b')
        YouTubeCredential.objects.create(protected_blob=youtube.protect_json({'access_token': 'token-b', 'expires_at': time.time()+3600}))
        with patch.object(youtube.requests, 'Session') as session:
            with self.assertRaises(youtube.YouTubeAuthExpired):
                youtube._request('POST', youtube.UPLOAD_ENDPOINT, expected_channel_id='channel-a')
            session.return_value.request.assert_not_called()

    def test_disconnect_stops_the_worker_job(self):
        self.connect_channel()
        job = Job.objects.create(course=self.course, kind='youtube_upload', status='running')
        self.make_upload(job=job, status='running')
        youtube.disconnect()
        job.refresh_from_db()
        self.assertEqual(job.status, 'cancelled')

    def test_course_removal_with_upload_history_preserves_other_course_files(self):
        from .views import remove_course
        from .models import Source
        from django.core.files.base import ContentFile
        self.make_upload()
        source = Source.objects.create(course=self.course, title='Original', kind='text')
        source.original.save('remove-only-this.txt', ContentFile(b'original bytes'))
        original = Path(source.original.path)
        other = Course.objects.create(name='Other course')
        other_source = Source.objects.create(course=other, title='Keep', kind='text')
        other_source.original.save('keep-this.txt', ContentFile(b'keep bytes'))
        preserved = Path(other_source.original.path)
        remove_course(self.course)
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())
        self.assertFalse(original.exists())
        self.assertTrue(preserved.exists())

    def test_refresh_does_not_overwrite_a_new_channel_credential(self):
        from .youtube_models import YouTubeCredential
        self.connect_channel()
        credential = YouTubeCredential.objects.create(protected_blob=youtube.protect_json({'access_token': 'old-a', 'refresh_token': 'refresh-a', 'expires_at': 0}))
        replacement = youtube.protect_json({'access_token': 'new-b', 'expires_at': 9999999999})
        def switch_channel(data):
            YouTubeConnection.objects.filter(pk='youtube').update(channel_id='channel-b')
            YouTubeCredential.objects.filter(pk=credential.pk).update(protected_blob=replacement)
            return {'access_token': 'refreshed-a', 'expires_at': 9999999999}
        with patch.object(youtube, '_client_configuration', return_value={'client_id':'local','client_secret':'local'}), patch.object(youtube, '_token_response', side_effect=switch_channel):
            with self.assertRaises(youtube.YouTubeAuthExpired):
                youtube.access_token(expected_channel_id='channel-a')
        credential.refresh_from_db()
        self.assertEqual(bytes(credential.protected_blob), replacement)


class OAuthNavigationMiddlewareTests(SimpleTestCase):
    def test_only_loopback_callback_document_navigation_is_exempt(self):
        from django.test import RequestFactory
        from django.http import HttpResponse
        from .middleware import LocalOnlyMiddleware
        middleware = LocalOnlyMiddleware(lambda request: HttpResponse('callback'))
        headers = {'HTTP_SEC_FETCH_SITE': 'cross-site', 'HTTP_SEC_FETCH_MODE': 'navigate', 'HTTP_SEC_FETCH_DEST': 'document'}
        factory = RequestFactory()
        self.assertEqual(middleware(factory.get('/api/youtube/callback/?state=synthetic', **headers)).status_code, 200)
        self.assertEqual(middleware(factory.get('/api/youtube/status/', **headers)).status_code, 403)
        self.assertEqual(middleware(factory.post('/api/youtube/callback/', **headers)).status_code, 403)
        self.assertEqual(middleware(factory.get('/api/youtube/callback/', REMOTE_ADDR='192.0.2.4', **headers)).status_code, 403)
        headers['HTTP_SEC_FETCH_MODE'] = 'cors'
        self.assertEqual(middleware(factory.get('/api/youtube/callback/', **headers)).status_code, 403)


class OAuthLogTests(SimpleTestCase):
    def test_callback_code_and_state_never_appear_in_http_log_messages(self):
        import logging
        from .logging_filters import OAuthCallbackFilter
        record = logging.LogRecord('django.server', logging.INFO, '', 0, '%s %s %s',
            ('GET /api/youtube/callback/?code=one-use-secret&state=nonce HTTP/1.1', 200, 123), None)
        self.assertTrue(OAuthCallbackFilter().filter(record))
        self.assertNotIn('one-use-secret', record.getMessage())
        self.assertNotIn('nonce', record.getMessage())
        self.assertIn('/api/youtube/callback/?[redacted]', record.getMessage())
        self.assertIn('200 123', record.getMessage())
