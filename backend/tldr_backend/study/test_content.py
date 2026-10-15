import hashlib
import io
import json
import tempfile
import zipfile
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .content import retrieve_content, search_accepted_content
from .content_models import ContentRevision, ContentSearchProjection
from .models import Course, Page, Region, Source


class StructuredContentTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=Path(self.temp.name) / "media", DATA_ROOT=Path(self.temp.name))
        self.override.enable()
        self.client = APIClient()
        self.course = Course.objects.create(name="ECE224")
        self.other_course = Course.objects.create(name="Private")
        self.source = Source(course=self.course, title="Timing notes", kind="text", status="ready")
        self.source.original.save("timing.txt", ContentFile(b"preserved original bytes"), save=True)
        self.page = Page.objects.create(
            source=self.source,
            number=1,
            text="Raw searchable OCR must remain unchanged.",
            original_text="# Timing\nThe interval uses $t_{setup}$.\nV = I R\nx = x_0 + vt",
        )
        self.region = Region.objects.create(
            page=self.page,
            label="interval",
            x=0.1,
            y=0.2,
            width=0.7,
            height=0.2,
            text="The interval uses $t_{setup}$.",
            confirmed=True,
        )

    def tearDown(self):
        self.override.disable()
        self.temp.cleanup()

    def document(self, paragraph="The accepted correction uses {{setup}}.", *, equation=r"V=IR"):
        return {
            "version": 1,
            "title": "Setup and hold timing",
            "blocks": [
                {
                    "id": "heading-1",
                    "kind": "heading",
                    "page_id": self.page.id,
                    "raw": "# Timing",
                    "provenance": "embedded",
                    "review": "accepted",
                    "issues": [],
                    "text": "Timing",
                    "level": 1,
                },
                {
                    "id": "paragraph-1",
                    "kind": "paragraph",
                    "page_id": self.page.id,
                    "region_id": self.region.id,
                    "bbox": [0.1, 0.2, 0.7, 0.2],
                    "raw": "The interval uses $t_{setup}$.",
                    "provenance": "manual",
                    "review": "accepted",
                    "issues": [],
                    "text": paragraph,
                    "inline_math": [{"id": "setup", "latex": r"t_{setup}"}],
                },
                {
                    "id": "equation-1",
                    "kind": "equation",
                    "page_id": self.page.id,
                    "raw": "V = I R",
                    "provenance": "manual",
                    "review": "accepted",
                    "issues": [],
                    "latex": equation,
                    "label": "Ohm's law",
                },
            ],
        }

    def post_revision(self, document, base=None, accept=True):
        return self.client.post(
            f"/api/sources/{self.source.id}/content/",
            {"base_revision_id": base, "document": document, "accept": accept},
            format="json",
        )

    def test_tex_character_encoding_cannot_bypass_command_validation(self):
        response = self.post_revision(self.document(equation=r'^^5cinput{private}'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ContentRevision.objects.count(), 0)

    def test_removed_block_identity_cannot_be_rebound(self):
        first = self.post_revision(self.document())
        removed = self.document()
        removed['blocks'] = removed['blocks'][:2]
        second = self.post_revision(removed, first.data['id'])
        different_page = Page.objects.create(source=self.source, number=2, text='Other page', original_text='Other page')
        reinserted = self.document()
        reinserted['blocks'][2]['page_id'] = different_page.id
        response = self.post_revision(reinserted, second.data['id'])
        self.assertEqual(response.status_code, 400)

    def test_equation_id_is_global_and_cannot_be_reparented_across_lineage(self):
        duplicate = self.document()
        duplicate['blocks'].append({
            'id':'paragraph-2','kind':'paragraph','page_id':self.page.id,'raw':'other',
            'provenance':'manual','review':'accepted','issues':[],
            'text':'Duplicate {{setup}}.','inline_math':[{'id':'setup','latex':'x'}],
        })
        response = self.post_revision(duplicate)
        self.assertEqual(response.status_code, 400)
        self.assertIn('used more than once', str(response.data))

        first = self.post_revision(self.document())
        removed = self.document()
        removed['blocks'] = [removed['blocks'][0], removed['blocks'][2]]
        second = self.post_revision(removed, first.data['id'])
        reparented = removed
        reparented['blocks'].append({
            'id':'paragraph-2','kind':'paragraph','page_id':self.page.id,'raw':'other',
            'provenance':'manual','review':'accepted','issues':[],
            'text':'Moved {{setup}}.','inline_math':[{'id':'setup','latex':'x'}],
        })
        response = self.post_revision(reparented, second.data['id'])
        self.assertEqual(response.status_code, 400)
        self.assertIn('cannot be moved', str(response.data))


    def test_immutable_optimistic_revisions_and_newest_first(self):
        first = self.post_revision(self.document())
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["number"], 1)
        self.assertEqual(first.data["source_digest"], hashlib.sha256(b"preserved original bytes").hexdigest())
        self.assertEqual(first.data["source_provenance"]["bindings"][1]["region_id"], self.region.id)
        self.assertNotIn(str(Path(self.temp.name)), json.dumps(first.data["source_provenance"]))

        second = self.post_revision(self.document("A newer accepted correction uses {{setup}}."), first.data["id"])
        self.assertEqual(second.status_code, 201, second.data)
        stale = self.post_revision(self.document("Stale {{setup}}."), first.data["id"])
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["latest_revision_id"], second.data["id"])
        self.assertEqual(ContentRevision.objects.count(), 2)

        listed = self.client.get(f"/api/sources/{self.source.id}/content/")
        self.assertEqual([item["id"] for item in listed.data], [second.data["id"], first.data["id"]])
        revision = ContentRevision.objects.get(pk=first.data["id"])
        revision.accepted = False
        with self.assertRaisesRegex(ValueError, "immutable"):
            revision.save()

    def test_accepted_projection_replaces_prior_index_without_changing_raw_page(self):
        first = self.post_revision(self.document("Capacitance correction {{setup}}."))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(ContentSearchProjection.objects.filter(source=self.source).count(), 3)
        draft = self.post_revision(self.document("Unaccepted inductance {{setup}}."), first.data["id"], accept=False)
        self.assertEqual(draft.status_code, 201)
        self.assertTrue(search_accepted_content(self.course.id, "capacitance"))
        self.assertFalse(search_accepted_content(self.course.id, "inductance"))
        accepted = self.post_revision(self.document("Inductance correction {{setup}}."), draft.data["id"], accept=True)
        self.assertEqual(accepted.status_code, 201)
        self.assertFalse(search_accepted_content(self.course.id, "capacitance"))
        evidence = retrieve_content(self.course.id, "inductance")
        self.assertEqual(evidence[0]["id"], f"c{accepted.data['id']}:paragraph-1")
        self.assertEqual(evidence[0]["provenance"], "accepted_transcription")
        self.assertFalse(evidence[0]["quotation"])
        self.assertIn(r"\(t_{setup}\)", evidence[0]["text"])
        self.assertNotIn("{{setup}}", evidence[0]["text"])
        old_revision = ContentRevision.objects.get(pk=first.data["id"])
        self.assertEqual(old_revision.document["blocks"][1]["text"], "Capacitance correction {{setup}}.")
        self.assertEqual(self.client.get(f"/api/sources/{self.source.id}/content/").status_code, 200)
        self.page.refresh_from_db()
        self.assertEqual(self.page.text, "Raw searchable OCR must remain unchanged.")

    def test_schema_course_binding_and_tex_security_fail_closed(self):
        foreign_source = Source.objects.create(course=self.other_course, title="Other", kind="text")
        foreign_page = Page.objects.create(source=foreign_source, number=1, text="private", original_text="private")
        document = self.document()
        document["blocks"][0]["page_id"] = foreign_page.id
        response = self.post_revision(document)
        self.assertEqual(response.status_code, 400)
        self.assertIn("does not belong", str(response.data))

        document = self.document(equation=r"\input{secrets}")
        response = self.post_revision(document)
        self.assertEqual(response.status_code, 400)
        self.assertIn("unsupported commands: input", str(response.data))

        document = self.document()
        document["blocks"][1]["text"] = "<img src=https://example.test/track> {{setup}}"
        response = self.post_revision(document)
        self.assertEqual(response.status_code, 400)
        self.assertIn("plain text", str(response.data))
        document = self.document()
        document["blocks"][1]["bbox"] = [0.9, 0.2, 0.4, 0.2]
        response = self.post_revision(document)
        self.assertEqual(response.status_code, 400)
        self.assertIn("normalized rectangle", str(response.data))
        self.assertEqual(ContentRevision.objects.count(), 0)

    def test_bounded_math_set_preserves_derivatives_matrices_cases_and_alignment(self):
        document = self.document(equation=r"\frac{d}{dx}x^2=2x")
        document["blocks"].extend([
            {
                "id": "matrix-1", "kind": "equation", "page_id": self.page.id, "raw": "matrix",
                "provenance": "manual", "review": "accepted", "issues": [],
                "latex": r"M=\begin{bmatrix}1&0\\0&1\end{bmatrix}", "label": "matrix",
            },
            {
                "id": "cases-1", "kind": "equation", "page_id": self.page.id, "raw": "cases",
                "provenance": "manual", "review": "accepted", "issues": [],
                "latex": r"f(x)=\begin{cases}x^2&x\geq 0\\-x&x<0\end{cases}", "label": "cases",
            },
            {
                "id": "aligned-1", "kind": "equation", "page_id": self.page.id, "raw": "aligned",
                "provenance": "manual", "review": "accepted", "issues": [],
                "latex": r"\begin{aligned}a&=b+c\\&=d\end{aligned}", "label": "derivation",
            },
        ])
        response = self.post_revision(document)
        self.assertEqual(response.status_code, 201, response.data)
        saved = response.data["document"]["blocks"]
        self.assertEqual(saved[2]["latex"], r"\frac{d}{dx}x^2=2x")
        self.assertIn(r"\begin{bmatrix}", saved[3]["latex"])
        self.assertIn(r"\begin{cases}", saved[4]["latex"])
        self.assertIn(r"\begin{aligned}", saved[5]["latex"])

    def test_uncertain_blocks_do_not_enter_accepted_search_projection(self):
        document = self.document()
        document["blocks"][2]["review"] = "uncertain"
        document["blocks"][2]["issues"] = ["The multiplication symbol is ambiguous."]
        response = self.post_revision(document, accept=True)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(ContentSearchProjection.objects.filter(source=self.source).count(), 2)
        self.assertFalse(search_accepted_content(self.course.id, "V IR"))

    def test_extraction_recovers_structure_and_marks_inferred_equations_uncertain(self):
        response = self.client.post(f"/api/sources/{self.source.id}/content/extract/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        blocks = response.data["document"]["blocks"]
        self.assertEqual(blocks[0]["kind"], "heading")
        paragraph = next(block for block in blocks if block["kind"] == "paragraph")
        self.assertEqual(paragraph["region_id"], self.region.id)
        self.assertEqual(paragraph["inline_math"][0]["latex"], r"t_{setup}")
        derivation = next(block for block in blocks if block["kind"] == "derivation")
        self.assertEqual(derivation["review"], "uncertain")
        self.assertIn("compare every symbol", derivation["issues"][0])
        self.assertEqual(ContentRevision.objects.count(), 0, "Extraction is proposal-only")

    def test_tex_zip_contains_full_document_local_figure_and_review_report(self):
        pixels = io.BytesIO()
        Image.new("RGB", (80, 40), "white").save(pixels, format="PNG")
        self.page.image.save("page.png", ContentFile(pixels.getvalue()), save=True)
        self.page.width, self.page.height = 80, 40
        self.page.save(update_fields=["width", "height"])
        document = self.document(equation=r"A=\begin{bmatrix}1&0\\0&1\end{bmatrix}")
        document["blocks"].extend([
            {
                "id": "table-1", "kind": "table", "page_id": self.page.id,
                "raw": "Signal | Meaning", "provenance": "manual", "review": "accepted", "issues": [],
                "headers": ["Signal", "Meaning"], "rows": [["CLK", "Clock"]],
            },
            {
                "id": "figure:source", "kind": "figure", "page_id": self.page.id,
                "region_id": self.region.id, "raw": "diagram", "provenance": "embedded",
                "review": "pending", "issues": ["Confirm labels"], "caption": "Original timing diagram",
            },
        ])
        saved = self.post_revision(document, accept=False)
        self.assertEqual(saved.status_code, 201, saved.data)
        response = self.client.get(f"/api/content/{saved.data['id']}/tex/")
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = archive.namelist()
            self.assertIn("main.tex", names)
            self.assertIn("EXPORT-REPORT.txt", names)
            self.assertTrue(any(name.startswith("figures/figure-") and name.endswith(".png") for name in names))
            main = archive.read("main.tex").decode()
            self.assertIn(r"\begin{bmatrix}1&0\\0&1\end{bmatrix}", main)
            self.assertIn(r"\begin{longtable}{ll}", main)
            self.assertNotIn(str(Path(self.temp.name)), main)
            self.assertIn("Confirm labels", archive.read("EXPORT-REPORT.txt").decode())

    def test_export_detects_changed_original_asset(self):
        pixels = io.BytesIO(); Image.new("RGB", (20, 20), "white").save(pixels, format="PNG")
        self.page.image.save("page.png", ContentFile(pixels.getvalue()), save=True)
        self.page.width = self.page.height = 20; self.page.save(update_fields=["width", "height"])
        document = self.document()
        document["blocks"].append({
            "id": "figure-1", "kind": "figure", "page_id": self.page.id, "raw": "diagram",
            "provenance": "embedded", "review": "pending", "issues": ["review"], "caption": "Diagram",
        })
        saved = self.post_revision(document, accept=False)
        self.assertEqual(saved.status_code, 201)
        changed = io.BytesIO(); Image.new("RGB", (20, 20), "black").save(changed, format="PNG")
        with open(self.page.image.path, "wb") as handle:
            handle.write(changed.getvalue())
        response = self.client.get(f"/api/content/{saved.data['id']}/tex/")
        self.assertEqual(response.status_code, 422)
        self.assertIn("changed", " ".join(response.data["errors"]))

    def test_export_revalidates_stored_content_and_fts_cleans_up_on_source_delete(self):
        saved = self.post_revision(self.document())
        self.assertEqual(saved.status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM study_content_fts WHERE source=%s", [self.source.id])
            self.assertEqual(cursor.fetchone()[0], 3)
        corrupted = self.document(equation=r"\write18{attack}")
        ContentRevision.objects.filter(pk=saved.data["id"]).update(document=corrupted)
        response = self.client.get(f"/api/content/{saved.data['id']}/tex/")
        self.assertEqual(response.status_code, 422)
        self.assertIn("unsupported commands: write", " ".join(response.data["errors"]))
        source_id = self.source.id
        self.source.delete()
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM study_content_fts WHERE source=%s", [source_id])
            self.assertEqual(cursor.fetchone()[0], 0)
        self.assertFalse(ContentSearchProjection.objects.filter(source_id=source_id).exists())

    def test_provenance_detects_region_and_raw_binding_drift(self):
        saved = self.post_revision(self.document())
        self.assertEqual(saved.status_code, 201)
        Region.objects.filter(pk=self.region.id).update(text="Changed crop transcription")
        response = self.client.get(f"/api/content/{saved.data['id']}/tex/")
        self.assertEqual(response.status_code, 422)
        self.assertIn("region text", " ".join(response.data["errors"]))

        Region.objects.filter(pk=self.region.id).update(text="The interval uses $t_{setup}$.")
        changed_document = self.document()
        changed_document["blocks"][1]["raw"] = "Different raw extraction"
        ContentRevision.objects.filter(pk=saved.data["id"]).update(document=changed_document)
        response = self.client.get(f"/api/content/{saved.data['id']}/tex/")
        self.assertEqual(response.status_code, 422)
        self.assertIn("Raw extraction binding", " ".join(response.data["errors"]))
