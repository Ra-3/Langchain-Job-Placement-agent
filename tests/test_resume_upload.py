import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.agent_service import SESSION_MEMORY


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

    def test_pdf_upload_resets_existing_session_memory(self) -> None:
        session_id = "upload-pdf-reset"
        SESSION_MEMORY.get(session_id).update(
            {
                "role": "Data Analyst",
                "city": "Pune",
                "experience": "4 years",
                "jobs_viewed": [{"id": "old-job"}],
                "chat_history": object(),
            }
        )

        with patch(
            "app.services.agent_service._extract_pdf_text",
            return_value="Python developer with FastAPI and SQL experience.",
        ):
            response = self.client.post(
                "/api/resume/upload",
                data={"session_id": session_id, "clear_memory": "true"},
                files={"file": ("new-resume.pdf", b"valid-pdf", "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertIsNone(data["memory"]["role"])
        self.assertIsNone(data["memory"]["city"])
        self.assertIsNone(data["memory"]["experience"])
        self.assertEqual(data["memory"]["jobs_viewed"], [])
        self.assertIn("Python developer", data["memory"]["resume_text"])
        self.assertIn("Session memory cleared", data["message"])

    def test_pdf_upload_can_keep_existing_session_memory(self) -> None:
        session_id = "upload-pdf-keep"
        SESSION_MEMORY.get(session_id).update(
            {
                "role": "Data Analyst",
                "city": "Pune",
                "experience": "4 years",
                "jobs_viewed": [{"id": "old-job", "title": "Data Analyst"}],
            }
        )

        with patch(
            "app.services.agent_service._extract_pdf_text",
            return_value="Python developer with FastAPI and SQL experience.",
        ):
            response = self.client.post(
                "/api/resume/upload",
                data={"session_id": session_id, "clear_memory": "false"},
                files={"file": ("new-resume.pdf", b"valid-pdf", "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["memory"]["role"], "Data Analyst")
        self.assertEqual(data["memory"]["city"], "Pune")
        self.assertEqual(data["memory"]["experience"], "4 years")
        self.assertEqual(data["memory"]["jobs_viewed"][0]["id"], "old-job")
        self.assertIn("Python developer", data["memory"]["resume_text"])
