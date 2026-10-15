"""Failure after rendering must clean only the current partial movie."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from . import live_export


class ExportCleanupTests(SimpleTestCase):
    def test_metadata_failure_and_late_cancellation_preserve_prior_movie(self):
        for failure in ('metadata', 'cancel'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                frontend = root / 'frontend' / 'tldr-frontend'
                (frontend / 'scripts').mkdir(parents=True)
                (frontend / 'scripts' / 'export-live.mjs').write_text('// fixture')
                (frontend / 'dist').mkdir()
                (frontend / 'dist' / 'index.html').write_text('fixture')
                media = root / 'media'
                media.mkdir()
                for name in ('audio.wav', 'captions.vtt'):
                    (media / name).write_bytes(b'fixture')
                folder = media / 'live_exports' / '7' / 'cache-key'
                folder.mkdir(parents=True)
                previous = folder / 'lesson.mp4'
                previous.write_bytes(b'previous completed movie')
                revision = SimpleNamespace(id=7, live_definition={}, live_manifest={
                    'duration_seconds': 1, 'audio_url': '/media/audio.wav',
                    'captions_url': '/media/captions.vtt'})
                job = SimpleNamespace(id=9, payload={'revision_id': 7}, lesson_id=2, course_id=3)

                def run(command, **kwargs):
                    if command[0] == 'node':
                        request = json.loads(Path(command[-1]).read_text())
                        Path(request['output']).write_bytes(b'partial movie')

                with override_settings(MEDIA_ROOT=media), \
                        patch.object(live_export, '__file__', str(root / 'backend/tldr_backend/study/live_export.py')), \
                        patch.object(live_export.Revision.objects, 'get', return_value=revision), \
                        patch.object(live_export.Job.objects, 'filter'), \
                        patch('study.live.verify_bundle', return_value=True), \
                        patch('study.live.canonical_hash', return_value='cache-key'), \
                        patch('study.jobs.cancelled', return_value=failure == 'cancel'), \
                        patch.object(live_export.shutil, 'which', return_value='node'), \
                        patch.object(live_export, 'ffmpeg_path', return_value='ffmpeg'), \
                        patch.object(live_export, '_run', side_effect=run), \
                        patch.object(live_export, 'inspect_export', side_effect=ValueError('bad metadata') if failure == 'metadata' else None, return_value={}):
                    with self.assertRaises(ValueError if failure == 'metadata' else InterruptedError):
                        live_export.export_job(job)
                self.assertEqual(previous.read_bytes(), b'previous completed movie')
                self.assertFalse((folder / 'lesson-9.partial.mp4').exists())
                self.assertFalse((folder / 'complete.json').exists())
