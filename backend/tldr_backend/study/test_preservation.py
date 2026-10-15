import hashlib
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .content import create_revision, propose_extraction
from .content_models import ContentRevision
from .ingestion import clear_pages, ingest
from .jobs import claim, run_job
from .models import Course, Job, Page, Region, Source
from .preservation_models import PageExtractionProvenance, SourceExtractionVersion
from .serializers import SourceSerializer


class ExtractionPreservationTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=Path(self.temp.name) / "media", DATA_ROOT=Path(self.temp.name))
        self.override.enable()
        self.client = APIClient()
        self.course = Course.objects.create(name="Preservation")

    def tearDown(self):
        self.override.disable()
        self.temp.cleanup()

    def source_with_original(self, kind, content, name):
        source = Source(course=self.course, title="Source", kind=kind, status="queued")
        source.original.save(name, ContentFile(content), save=True)
        return source

    def test_text_ingestion_is_idempotent_and_never_clears_committed_pages(self):
        raw = b"Stable source text with x = y + 1."
        source = self.source_with_original("text", raw, "notes.txt")
        transaction_depth = len(connection.savepoint_ids)
        def embedding_outside_commit(text):
            self.assertEqual(len(connection.savepoint_ids), transaction_depth)
            return []
        with patch("study.ingestion.embedding", side_effect=embedding_outside_commit):
            first = ingest(source)
        page_ids = list(first.pages.values_list("id", flat=True))
        original_name = first.original.name
        self.assertEqual(first.status, "ready")
        self.assertEqual(first.pages.get().extraction_metadata.method, "source_text")
        with first.original.open("rb") as handle:
            self.assertEqual(handle.read(), raw)

        second = ingest(Source.objects.get(pk=source.id))
        self.assertEqual(second.id, first.id)
        self.assertEqual(list(second.pages.values_list("id", flat=True)), page_ids)
        self.assertEqual(Source.objects.filter(course=self.course).count(), 1)
        self.assertEqual(second.original.name, original_name)
        with self.assertRaisesRegex(ValueError, "Destructive page replacement is disabled"):
            clear_pages(second)

    def test_cancelled_staging_preserves_original_and_commits_nothing_before_retry(self):
        raw = ("A" * 13000 + "B" * 13000).encode()
        source = self.source_with_original("text", raw, "large.txt")
        calls = {"count": 0}

        def cancel_during_second_chunk():
            calls["count"] += 1
            return calls["count"] >= 2

        with self.assertRaises(InterruptedError):
            ingest(source, cancelled=cancel_during_second_chunk)
        self.assertFalse(source.pages.exists())
        self.assertFalse(SourceExtractionVersion.objects.filter(source=source).exists())
        with source.original.open("rb") as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), hashlib.sha256(raw).hexdigest())

        retried = ingest(Source.objects.get(pk=source.id))
        self.assertEqual(retried.pages.count(), 3)
        self.assertEqual(retried.status, "ready")

    def test_retry_preserves_legacy_partial_pages_and_regions_as_superseded_version(self):
        raw = b"Complete retry text"
        source = self.source_with_original("text", raw, "retry.txt")
        source.status, source.error = "error", "Old extractor stopped"
        source.save(update_fields=["status", "error"])
        partial = Page.objects.create(source=source, number=1, text="partial", original_text="partial")
        region = Region.objects.create(page=partial, x=0, y=0, width=1, height=1, text="partial")

        replacement = ingest(source)
        self.assertNotEqual(replacement.id, source.id)
        self.assertTrue(Page.objects.filter(pk=partial.id, source=source).exists())
        self.assertTrue(Region.objects.filter(pk=region.id, page=partial).exists())
        self.assertEqual(replacement.pages.get().original_text, "Complete retry text")
        source.refresh_from_db()
        self.assertEqual(source.status, "error")
        self.assertIn(str(replacement.id), source.error)
        self.assertEqual(replacement.extraction_version.predecessor_id, source.id)

    def test_actual_job_retry_reports_replacement_source_identity(self):
        raw = b"Recovered extraction"
        source = self.source_with_original("text", raw, "job-retry.txt")
        source.status, source.error = "error", "Interrupted legacy extraction"
        source.save(update_fields=["status", "error"])
        Page.objects.create(source=source, number=1, text="partial", original_text="partial")
        job = Job.objects.create(
            course=self.course,
            kind="ingest",
            status="failed",
            payload={"source_id": source.id},
        )
        response = self.client.post(f"/api/jobs/{job.id}/retry/?course={self.course.id}", {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        claimed = claim("generation")
        self.assertEqual(claimed.id, job.id)
        run_job(claimed)
        job.refresh_from_db()
        self.assertEqual(job.status, "complete")
        self.assertNotEqual(job.result["source_id"], source.id)
        self.assertEqual(job.result["predecessor_source_id"], source.id)
        self.assertTrue(Source.objects.filter(pk=job.result["source_id"], status="ready").exists())

    def test_changed_web_reingestion_creates_sibling_and_preserves_cited_version(self):
        url = "https://example.test/notes"
        source = Source.objects.create(course=self.course, title=url, kind="web", source_url=url, status="queued")
        html_one = "<article><h1>First</h1><p>" + ("Original timing explanation. " * 8) + "</p></article>"
        html_two = "<article><h1>Second</h1><p>" + ("Changed timing explanation. " * 8) + "</p></article>"
        with patch("study.web_ingestion.fetch_html", return_value=(html_one.encode(), html_one, url)):
            first = ingest(source)
        old_page = first.pages.get()
        old_region = Region.objects.create(page=old_page, x=0, y=0, width=1, height=1, text="Original timing explanation.")
        document = {
            "version": 1,
            "title": "Preserved",
            "blocks": [{
                "id": "paragraph-1", "kind": "paragraph", "page_id": old_page.id,
                "region_id": old_region.id, "raw": "Original timing explanation.",
                "provenance": "embedded", "review": "accepted", "issues": [],
                "text": "Original timing explanation.",
            }],
        }
        revision = create_revision(first.id, None, document, True)
        old_original_path = first.original.path
        old_bytes = Path(old_original_path).read_bytes()

        with patch("study.web_ingestion.fetch_html", return_value=(html_two.encode(), html_two, url)):
            second = ingest(Source.objects.get(pk=first.id))
        self.assertNotEqual(second.id, first.id)
        self.assertNotEqual(second.original.path, old_original_path)
        self.assertEqual(Path(old_original_path).read_bytes(), old_bytes)
        self.assertTrue(Page.objects.filter(pk=old_page.id, source=first).exists())
        self.assertTrue(Region.objects.filter(pk=old_region.id, page=old_page).exists())
        self.assertTrue(ContentRevision.objects.filter(pk=revision.id, source=first).exists())
        self.assertEqual(second.extraction_version.predecessor_id, first.id)
        self.assertEqual(second.extraction_version.number, 2)
        self.assertIn(b"Changed timing explanation", Path(second.original.path).read_bytes())

        with patch("study.web_ingestion.fetch_html", return_value=(html_two.encode(), html_two, url)):
            duplicate = ingest(Source.objects.get(pk=first.id))
        self.assertEqual(duplicate.id, second.id)
        self.assertEqual(Source.objects.filter(course=self.course).count(), 2)
        serialized = SourceSerializer(second).data
        self.assertEqual(serialized["extraction_lineage"]["version"], 2)
        self.assertEqual(serialized["pages"][0]["extraction_provenance"]["method"], "web_text")

    def test_pdf_records_embedded_and_ocr_fallback_per_page(self):
        source = self.source_with_original("pdf", b"%PDF-fake", "lecture.pdf")

        class FakeTextPage:
            def __init__(self, text): self.text = text
            def get_text_range(self): return self.text
            def close(self): pass

        class FakeBitmap:
            def to_pil(self): return Image.new("RGB", (40, 20), "white")
            def close(self): pass

        class FakePage:
            def __init__(self, text): self.text = text
            def get_textpage(self): return FakeTextPage(self.text)
            def get_size(self): return (40, 20)
            def render(self, scale): return FakeBitmap()
            def close(self): pass

        class FakeDocument:
            def __init__(self, stream): self.pages = [FakePage("Embedded equation x=1"), FakePage("")]
            def __len__(self): return len(self.pages)
            def __getitem__(self, index): return self.pages[index]
            def close(self): pass

        with patch("pypdfium2.PdfDocument", FakeDocument), patch("study.ingestion.ocr", return_value="OCR equation y=2"):
            extracted = ingest(source)
        methods = list(extracted.pages.order_by("number").values_list("extraction_metadata__method", flat=True))
        self.assertEqual(methods, ["embedded", "ocr"])
        self.assertEqual(extracted.pages.get(number=2).original_text, "OCR equation y=2")

    def test_failed_sibling_commit_rolls_back_database_and_copied_original(self):
        url = "https://example.test/rollback"
        source = Source.objects.create(course=self.course, title=url, kind="web", source_url=url, status="queued")
        first_html = "<article><p>" + ("First preserved body. " * 8) + "</p></article>"
        changed_html = "<article><p>" + ("Second changed body. " * 8) + "</p></article>"
        with patch("study.web_ingestion.fetch_html", return_value=(first_html.encode(), first_html, url)):
            first = ingest(source)
        original_files = sorted(path.relative_to(Path(self.temp.name)) for path in Path(self.temp.name).rglob("*") if path.is_file())
        page_ids = list(first.pages.values_list("id", flat=True))

        with patch("study.web_ingestion.fetch_html", return_value=(changed_html.encode(), changed_html, url)), \
             patch("study.ingestion._index_page_fts", side_effect=RuntimeError("index failed")):
            with self.assertRaisesRegex(RuntimeError, "index failed"):
                ingest(Source.objects.get(pk=first.id))
        self.assertEqual(Source.objects.filter(course=self.course).count(), 1)
        self.assertEqual(list(first.pages.values_list("id", flat=True)), page_ids)
        self.assertEqual(
            sorted(path.relative_to(Path(self.temp.name)) for path in Path(self.temp.name).rglob("*") if path.is_file()),
            original_files,
        )
        first.refresh_from_db()
        self.assertEqual(first.status, "ready")

    def test_legacy_page_provenance_is_visible_and_uncertain(self):
        source = Source.objects.create(course=self.course, title="Legacy", kind="pdf", status="ready")
        Page.objects.create(source=source, number=1, text="Legacy text", original_text="Legacy text")
        proposal = propose_extraction(source)
        block = proposal["document"]["blocks"][0]
        self.assertEqual(block["provenance"], "generated")
        self.assertEqual(block["review"], "uncertain")
        self.assertIn("provenance is unknown", " ".join(block["issues"]))
        self.assertFalse(PageExtractionProvenance.objects.filter(page__source=source).exists())
