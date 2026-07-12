import unittest
from fastapi.testclient import TestClient
from app.main import app


class CoverLetterEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_cover_letter_generation_returns_a_personalized_letter(self) -> None:
        from unittest.mock import patch

        with patch("app.services.agent_service.generate_cover_letter_with_langchain") as mock_cover:
            mock_cover.return_value = "Dear Acme Analytics,\nI am excited to apply for Data Analyst.\nSincerely"
            response = self.client.post(
                "/api/cover-letter",
                json={
                    "job_title": "Data Analyst",
                    "company_name": "Acme Analytics",
                    "job_description": "Analyze business data and create insights for stakeholders.",
                    "resume_text": "I have strong Python, SQL, and Excel experience.",
                    "tone": "professional",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["cover_letter"].strip())
        self.assertIn("Acme Analytics", data["cover_letter"])
        self.assertIn("Data Analyst", data["cover_letter"])


if __name__ == "__main__":
    unittest.main()
