from pathlib import Path
import tempfile
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase

from .live_export import capture_frames, report_frames
from .models import Course, Job


class CaptureTests(SimpleTestCase):
    def capture(self, message):
        run = Mock(side_effect=RuntimeError(message))
        capture_frames(run, 'node', Path('/app/scripts/export-short.mjs'), Path('/tmp/request.json'), lambda: False)

    def test_a_missing_browser_is_explained(self):
        with self.assertRaisesRegex(ValueError, 'needs Chrome or Chromium'):
            self.capture('Local media process failed: Error: TLDR_NO_BROWSER')

    def test_other_failures_stay_internal(self):
        with self.assertRaisesRegex(RuntimeError, 'secret path'):
            self.capture('Local media process failed: secret path')


class FrameProgressTests(TestCase):
    def test_activity_follows_the_frame_count(self):
        job = Job.objects.create(course=Course.objects.create(name='Export'), kind='short_export', status='running')
        with tempfile.TemporaryDirectory() as folder:
            poll = report_frames(job.pk, Path(folder), lambda: False)
            self.assertFalse(poll())
            self.assertEqual(Job.objects.get(pk=job.pk).progress, 0)
            (Path(folder) / 'progress.json').write_text('{"frame": 50, "total": 100}')
            self.assertFalse(poll())
            self.assertEqual(Job.objects.get(pk=job.pk).progress, 52)
