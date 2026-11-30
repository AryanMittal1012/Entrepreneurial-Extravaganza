import unittest
from io import BytesIO

from docx import Document
from pptx import Presentation
from pypdf import PdfReader

from documents import (
    EVENT,
    LAKH_PAISE,
    SLOTS,
    missing_fields,
    preview_document,
    render_document,
)


def example(slot):
    return dict(
        slot_id=slot["id"],
        brand="Sample sponsor",
        audience="Student founders",
        objective="Host opt-in consultations",
        reporting="Report completed meetings",
        deliverables="Submit creative by 27 November",
        milestones="Balance due 3 December",
        price_paise=slot["price_paise"],
        status="approved",
        prize_recipient="Selected winner",
        disbursement_route="Organizer disburses against verified award results",
    )


class DocumentTests(unittest.TestCase):
    def test_catalog_and_every_slide_export(self):
        self.assertEqual(len({s["id"] for s in SLOTS}), 26)
        self.assertEqual(len({s["package"] for s in SLOTS}), 12)
        self.assertEqual(sum(s["price_paise"] for s in SLOTS), 109 * LAKH_PAISE)
        self.assertEqual(sum(s["restricted_paise"] for s in SLOTS), 8 * LAKH_PAISE)
        for slot in SLOTS:
            with self.subTest(slot=slot["id"]):
                payload = example(slot)
                ppt = Presentation(BytesIO(render_document("deck", "pptx", payload)))
                pdf = PdfReader(BytesIO(render_document("deck", "pdf", payload)))
                self.assertEqual(len(ppt.slides), len(pdf.pages))
                for slide, page in zip(ppt.slides, pdf.pages):
                    text = page.extract_text()
                    for shape in slide.shapes:
                        for line in shape.text.splitlines():
                            self.assertIn(line, text)
                self.assertIn(EVENT, pdf.pages[0].extract_text())

    def test_terms_and_award(self):
        payload = example(next(s for s in SLOTS if s["id"] == "pitch-lead-1"))
        pages = preview_document("deck", payload)
        self.assertIn("Restricted winner purse · INR 4,00,000", pages[-1]["lines"])
        self.assertIn("Festival allocation · INR 4,00,000", pages[-1]["lines"])
        payload["price_paise"] = 7 * LAKH_PAISE
        self.assertIn(
            "Festival allocation · INR 3,00,000",
            preview_document("deck", payload)[-1]["lines"],
        )
        payload["price_paise"] = LAKH_PAISE
        with self.assertRaises(ValueError):
            render_document("deck", "pdf", payload)

    def test_draft_and_review_requirements(self):
        payload = {"slot_id": "gold-1", "status": "draft"}
        missing = missing_fields("agreement", payload)
        self.assertIn("organizer_address", missing)
        doc = Document(BytesIO(render_document("agreement", "docx", payload)))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("DRAFT", text)
        self.assertIn("Pending: Sponsor registered address", text)
        payload["status"] = "approved"
        with self.assertRaises(ValueError):
            render_document("agreement", "docx", payload)
        payload.update({key: "Agreed & verified <term>" for key in missing})
        payload.update(price_paise=4 * LAKH_PAISE, brand="Example")
        for version in (1, 2):
            payload.update(version=version)
            pdf = PdfReader(BytesIO(render_document("agreement", "pdf", payload)))
            self.assertIn(f"VERSION {version}", pdf.pages[0].extract_text())
            body = " ".join(page.extract_text() for page in pdf.pages)
            self.assertNotIn("Pending:", body)
            self.assertIn("Agreed & verified <term>", body)

    def test_csr_project(self):
        payload = {"slot_id": "csr", "status": "draft"}
        text = str(preview_document("deck", payload))
        self.assertIn("outcome evidence", text)
        self.assertNotIn("Festival allocation", text)


if __name__ == "__main__":
    unittest.main()
