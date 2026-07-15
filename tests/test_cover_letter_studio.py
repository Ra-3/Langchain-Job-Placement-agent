"""Cover Letter Studio: manual prompt/temperature overrides, exposed defaults,
company-name suggestion with human confirmation, and on-demand company intel."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import prompts
from app.main import app


RESUME = (
    "Python developer with 5 years of experience building FastAPI services, "
    "PostgreSQL databases, and Docker deployments on AWS."
)

GENERATE_PAYLOAD = {
    "session_id": "session-studio",
    "job_title": "Python Developer",
    "company_name": "TechNova",
    "job_description": "Build microservices in Python.",
    "resume_text": RESUME,
    "tone": "confident",
    "letter_type": "application",
}


class CoverLetterControlsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_controls_expose_the_real_langchain_defaults(self) -> None:
        response = self.client.get("/api/cover-letter/controls")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["system_prompt"], prompts.COVER_LETTER_SYSTEM)
        self.assertEqual(data["user_template"], prompts.COVER_LETTER_USER)
        self.assertEqual(data["temperature"], 0.7)
        self.assertIn("application", data["letter_types"])
        self.assertIn("professional", data["tones"])


class ManualOverrideGenerationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_manual_overrides_reach_the_chain(self) -> None:
        intel = {"summary": "TechNova builds data platforms.", "tech_stack": ["Python"]}
        with patch(
            "app.services.agent_service.generate_cover_letter_with_langchain",
            return_value="Dear Hiring Manager, ...",
        ) as chain_mock, patch(
            "app.services.company_service.get_company_intel",
            return_value=intel,
        ):
            response = self.client.post(
                "/api/cover-letter/generate",
                json={
                    **GENERATE_PAYLOAD,
                    "system_prompt": "Write like a pirate.",
                    "extra_instructions": "Mention my open-source work.",
                    "temperature": 0.15,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        kwargs = chain_mock.await_args.kwargs
        self.assertEqual(kwargs["system_prompt"], "Write like a pirate.")
        self.assertEqual(kwargs["extra_instructions"], "Mention my open-source work.")
        self.assertEqual(kwargs["temperature"], 0.15)
        self.assertEqual(kwargs["company_intel"], intel)

    def test_auto_mode_sends_no_overrides_and_company_intel_can_be_disabled(self) -> None:
        with patch(
            "app.services.agent_service.generate_cover_letter_with_langchain",
            return_value="Dear Hiring Manager, ...",
        ) as chain_mock, patch(
            "app.services.company_service.get_company_intel",
        ) as intel_mock:
            response = self.client.post(
                "/api/cover-letter/generate",
                json={**GENERATE_PAYLOAD, "use_company_intel": False},
            )

        self.assertEqual(response.status_code, 200)
        kwargs = chain_mock.await_args.kwargs
        self.assertIsNone(kwargs["system_prompt"])
        self.assertIsNone(kwargs["temperature"])
        self.assertIsNone(kwargs["company_intel"])
        intel_mock.assert_not_awaited()

    def test_out_of_range_temperature_is_rejected(self) -> None:
        response = self.client.post(
            "/api/cover-letter/generate",
            json={**GENERATE_PAYLOAD, "temperature": 1.5},
        )

        self.assertEqual(response.status_code, 422)


class CompanySuggestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_suggest_returns_best_match_with_alternatives(self) -> None:
        with patch(
            "app.services.company_service.fetch_company_candidates",
            return_value=["Knowledge graph: TechNova Solutions (Software company)"],
        ), patch(
            "app.services.company_service.suggest_company_name_with_langchain",
            return_value={
                "name": "TechNova Solutions",
                "reason": "Google's knowledge graph lists this software company.",
                "confidence": "high",
                "alternatives": ["TechNova Labs"],
            },
        ):
            response = self.client.post(
                "/api/company/suggest",
                json={"query": "technova", "role": "Python Developer"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["input"], "technova")
        self.assertEqual(data["name"], "TechNova Solutions")
        self.assertEqual(data["confidence"], "high")
        self.assertEqual(data["alternatives"], ["TechNova Labs"])
        self.assertTrue(data["grounded"])

    def test_suggest_keeps_the_typed_name_when_llm_is_unavailable(self) -> None:
        with patch(
            "app.services.company_service.fetch_company_candidates",
            return_value=[],
        ), patch(
            "app.services.company_service.suggest_company_name_with_langchain",
            return_value=None,
        ):
            response = self.client.post("/api/company/suggest", json={"query": "MyStartup"})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        # The human's input always survives: no suggestion means no replacement.
        self.assertEqual(data["name"], "MyStartup")
        self.assertEqual(data["confidence"], "low")
        self.assertFalse(data["grounded"])


class DocumentExtractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_extract_returns_text_without_touching_sessions(self) -> None:
        from app.services.agent_service import SESSION_MEMORY

        response = self.client.post(
            "/api/documents/extract",
            files={"file": ("job-description.txt", b"Build Python microservices on AWS.", "text/plain")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["text"], "Build Python microservices on AWS.")
        self.assertEqual(data["characters"], len(data["text"]))
        # Session-free by design: no session may gain this text as a resume.
        self.assertFalse(SESSION_MEMORY.get("default").get("resume_text"))

    def test_extract_rejects_unsupported_files(self) -> None:
        response = self.client.post(
            "/api/documents/extract",
            files={"file": ("photo.png", b"\x89PNG", "image/png")},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "needs_input")
        self.assertIn("unsupported file type", data["message"].lower())


class CompanyIntelEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_intel_endpoint_returns_research(self) -> None:
        intel = {
            "summary": "TechNova builds data platforms.",
            "tech_stack": ["Python", "AWS"],
            "tailoring_tips": ["Lead with cloud experience."],
        }
        with patch(
            "app.services.company_service.get_company_intel",
            return_value=intel,
        ):
            response = self.client.post(
                "/api/company/intel",
                json={"session_id": "session-intel", "company": "TechNova", "role": "Python Developer"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["intel"]["tech_stack"], ["Python", "AWS"])

    def test_intel_endpoint_falls_back_when_research_unavailable(self) -> None:
        with patch(
            "app.services.company_service.get_company_intel",
            return_value=None,
        ):
            response = self.client.post(
                "/api/company/intel",
                json={"session_id": "session-intel-down", "company": "TechNova"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "fallback")
        self.assertIsNone(data["intel"])


if __name__ == "__main__":
    unittest.main()
