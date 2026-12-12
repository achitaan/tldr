"""Local media serving must never escape MEDIA_ROOT or render stored files as active content."""
import tempfile
from pathlib import Path
from django.test import RequestFactory, SimpleTestCase, override_settings
from .views import serve_media


class MediaServingSecurityTests(SimpleTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.media = base / 'media'
        (self.media / 'originals').mkdir(parents=True)
        (self.media / 'lessons').mkdir()
        (self.media / 'originals' / 'x.html').write_text('<script>alert(1)</script>')
        (self.media / 'lessons' / 'captions.vtt').write_text('WEBVTT\n')
        (base / 'secret.txt').write_text('private')
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.factory = RequestFactory()

    def get(self, path, **headers):
        return serve_media(self.factory.get('/media/' + path, **headers), path)

    def test_paths_outside_media_root_are_not_served(self):
        for path in ('../secret.txt', 'lessons/../../secret.txt', str(Path(self.temp.name) / 'secret.txt'), 'missing.mp4', 'lessons'):
            self.assertEqual(self.get(path).status_code, 404, path)

    def test_originals_are_downloads_inside_a_sandbox(self):
        response = self.get('originals/x.html')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))
        self.assertIn('sandbox', response['Content-Security-Policy'])
        response.close()

    def test_captions_have_the_text_track_type(self):
        response = self.get('lessons/captions.vtt')
        self.assertEqual(response['Content-Type'], 'text/vtt; charset=utf-8')
        response.close()

    def test_invalid_ranges_are_rejected(self):
        self.assertEqual(self.get('lessons/captions.vtt', HTTP_RANGE='bytes=999-1000').status_code, 416)
        self.assertEqual(self.get('lessons/captions.vtt', HTTP_RANGE='bytes=-').status_code, 416)
        self.assertEqual(self.get('lessons/captions.vtt', HTTP_RANGE='bytes=0-3').status_code, 206)
