import io
import unittest

from fastapi.testclient import TestClient

from app.main import app


def _docx_bytes() -> bytes:
    from docx import Document

    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph("Python developer with FastAPI, SQL, and AWS experience.")
    document.add_paragraph("Built data pipelines and REST APIs for four years.")
    document.save(buffer)
    return buffer.getvalue()


class ResumeUploadEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_txt_upload_extracts_text_and_stores_memory(self) -> None:
        response = self.client.post(
            "/api/resume/upload",
            data={"session_id": "upload-txt"},
            files={"file": ("resume.txt", b"Python developer with SQL and pandas.", "text/plain")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["filename"], "resume.txt")
        self.assertIn("Python developer", data["resume_text"])
        self.assertEqual(data["characters"], len(data["resume_text"]))
        self.assertIn("Python developer", data["memory"]["resume_text"])

    def test_docx_upload_extracts_paragraphs(self) -> None:
        response = self.client.post(
            "/api/resume/upload",
            data={"session_id": "upload-docx"},
            files={
                "file": (
                    "resume.docx",
                    _docx_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertIn("FastAPI", data["resume_text"])
        self.assertIn("data pipelines", data["resume_text"])

    def test_unsupported_extension_asks_for_supported_format(self) -> None:
        response = self.client.post(
            "/api/resume/upload",
            files={"file": ("resume.rtf", b"{\\rtf1 hello}", "application/rtf")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "needs_input")
        self.assertEqual(data["resume_text"], "")

    def test_legacy_doc_extension_is_rejected_with_guidance(self) -> None:
        response = self.client.post(
            "/api/resume/upload",
            files={"file": ("resume.doc", b"binary-doc-content", "application/msword")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "needs_input")
        self.assertIn("PDF or DOCX", data["message"])

    def test_corrupt_pdf_reports_error(self) -> None:
        response = self.client.post(
            "/api/resume/upload",
            files={"file": ("resume.pdf", b"not-a-real-pdf", "application/pdf")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "error")
        self.assertEqual(data["resume_text"], "")
