"""Realistic questions, wrapped PDF text and copied local settings."""
import os
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase

from .content import create_revision, propose_extraction, retrieve_content
from .ingestion import tesseract_command
from .jobs import question_evidence
from .models import Conversation, Course, Message, Page, Source
from .retrieval import index_page, retrieve, source_quote, validate_citations

GLYCOLYSIS = (
    "4.2 Glycolysis\r\n"
    "Glycolysis splits one glucose into two pyruvate molecules. It has a net yield of 2 ATP and 2\r\n"
    "NADH per glucose.\r\n"
    "Definition. Substrate-level phosphorylation is the direct transfer of a phosphate group to ADP.\r\n"
)


class SearchQualityTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(name="Biology")
        self.source = Source.objects.create(course=self.course, title="Chapter 4", kind="pdf", status="ready")
        self.glycolysis = self.page(1, GLYCOLYSIS)
        self.enzymes = self.page(2, "Enzymes lower the activation energy of a reaction. Competitive inhibitors raise apparent Km.")

    def page(self, number, text):
        page = Page.objects.create(source=self.source, number=number, text=text, original_text=text)
        index_page(page)
        return page

    def pages(self, question):
        return [item["page_id"] for item in retrieve(self.course.id, question)]

    def test_word_forms_match(self):
        self.assertEqual(self.pages("What does an enzyme do?"), [self.enzymes.id])
        self.assertEqual(self.pages("inhibitor"), [self.enzymes.id])

    def test_unrelated_question_has_no_evidence(self):
        self.assertEqual(self.pages("What is the capital of France?"), [])

    def test_quote_across_a_line_wrap_keeps_the_source_characters(self):
        evidence = retrieve(self.course.id, "glycolysis yield")
        citation = {"page_id": self.glycolysis.id, "quote": "It has a net yield of 2 ATP and 2 NADH per glucose."}
        saved = validate_citations([citation], evidence)[0]["quote"]
        self.assertIn(saved, GLYCOLYSIS)
        self.assertIn("2\r\nNADH", saved)

    def test_changed_words_are_still_rejected(self):
        evidence = retrieve(self.course.id, "glycolysis yield")
        for quote in ("It has a net yield of 4 ATP and 2 NADH per glucose.", "a net yield of 2 ATP NADH", "   "):
            with self.assertRaises(ValueError):
                validate_citations([{"page_id": self.glycolysis.id, "quote": quote}], evidence)

    def test_typographic_variants_match(self):
        self.assertEqual(source_quote("the cell's Substrate-level", "the cell\u2019s Substrate\u2011level step"), "the cell\u2019s Substrate\u2011level")

    def test_follow_up_reuses_the_previous_question(self):
        conversation = Conversation.objects.create(course=self.course, title="Chat")
        Message.objects.create(conversation=conversation, role="user", content="How does glycolysis work?")
        follow_up = Message.objects.create(conversation=conversation, role="user", content="Why is that?")
        evidence = question_evidence(self.course.id, conversation, {"content": follow_up.content, "user_message_id": follow_up.id})
        self.assertEqual([item["page_id"] for item in evidence], [self.glycolysis.id])

    def test_pdf_headings_and_short_final_lines_become_blocks(self):
        blocks = [block for block in propose_extraction(self.source)["document"]["blocks"] if block["page_id"] == self.glycolysis.id]
        self.assertEqual([block["kind"] for block in blocks], ["heading", "paragraph", "paragraph"])
        self.assertEqual(blocks[0]["text"], "4.2 Glycolysis")
        self.assertTrue(blocks[2]["text"].startswith("Definition."))

    def test_measurements_are_not_headings(self):
        self.page(3, "3.5 grams of glucose\r\nChapter 4 covers respiration.")
        kinds = {block["kind"] for block in propose_extraction(self.source)["document"]["blocks"] if "grams" in block["raw"]}
        self.assertEqual(kinds, {"paragraph"})

    def test_accepted_notes_use_stemmed_search(self):
        document = propose_extraction(self.source)["document"]
        for block in document["blocks"]:
            block.update(review="accepted", issues=[])
        create_revision(self.source.id, None, document, True)
        self.assertTrue(retrieve_content(self.course.id, "enzyme"))


class LocalSettingsTests(SimpleTestCase):
    def test_missing_tesseract_path_falls_back_to_the_installed_one(self):
        with mock.patch.dict(os.environ, {"TESSERACT_CMD": r"C:\Missing\tesseract.exe"}), \
                mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/tesseract" if name == "tesseract" else None):
            self.assertEqual(tesseract_command(), "/usr/bin/tesseract")

    @mock.patch.dict(os.environ)
    def test_env_file_values_are_literal(self):
        if os.name == "nt":
            self.skipTest("POSIX launcher")
        script = Path(__file__).resolve().parents[3] / "scripts" / "env.sh"
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "env"
            config.write_text("# note\r\nTLDR_A=C:\\Program Files\\x $(touch " + folder + "/ran)\r\nTLDR_B=1", newline="")
            run = subprocess.run(["bash", "-euc", f'. "{script}"; load_env "{config}"; printf "%s|%s" "$TLDR_A" "$TLDR_B"'],
                                 capture_output=True, text=True, check=True)
            self.assertEqual(run.stdout, "C:\\Program Files\\x $(touch " + folder + "/ran)|1")
            self.assertFalse((Path(folder) / "ran").exists())
            config.write_text("rm -rf something")
            self.assertNotEqual(subprocess.run(["bash", "-euc", f'. "{script}"; load_env "{config}"'], capture_output=True).returncode, 0)
