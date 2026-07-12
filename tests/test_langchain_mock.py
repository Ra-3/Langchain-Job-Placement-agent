import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app


class LangChainMockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    @patch("app.services.agent_service.generate_resume_insights_with_langchain")
    def test_resume_analysis_uses_langchain_when_available(self, mock_insights):
        mock_insights.return_value = {
            "extracted_skills": ["python", "sql"],
            "skill_gaps": ["excel", "tableau"],
            "improvement_suggestions": ["Add Excel projects."]
        }

        resp = self.client.post(
            "/api/resume/analyze",
            json={
                "resume_text": "Experienced data professional skilled in Python and SQL with several years of analytics work.",
                "target_role": "Data Analyst",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["extracted_skills"], ["python", "sql"])
        self.assertEqual(data["skill_gaps"], ["excel", "tableau"]) 

    @patch("app.services.agent_service.generate_cover_letter_with_langchain")
    def test_cover_letter_uses_langchain_when_available(self, mock_cover):
        mock_cover.return_value = "Dear Acme Analytics,\nI am great.\nSincerely"
        resp = self.client.post(
            "/api/cover-letter",
            json={
                "job_title": "Data Analyst",
                "company_name": "Acme Analytics",
                "job_description": "Analyze data",
                "resume_text": "I have Python",
                "tone": "professional",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("Acme Analytics", data["cover_letter"])


if __name__ == "__main__":
    unittest.main()
