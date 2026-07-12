import unittest
from fastapi.testclient import TestClient
from app.main import app


class ResumeAnalysisEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_resume_analysis_extracts_skills_and_highlights_gaps(self) -> None:
        from unittest.mock import patch

        with patch("app.services.agent_service.generate_resume_insights_with_langchain") as mock_insights:
            mock_insights.return_value = {
                "extracted_skills": ["python", "sql"],
                "skill_gaps": ["excel", "tableau"],
                "improvement_suggestions": ["Add Excel projects."]
            }
            response = self.client.post(
                "/api/resume/analyze",
                json={
                    "resume_text": "I have strong Python and SQL experience with FastAPI and pandas.",
                    "target_role": "Data Analyst",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("python", data["extracted_skills"])
        self.assertIn("sql", data["extracted_skills"])
        self.assertIn("excel", data["skill_gaps"])
        self.assertIn("tableau", data["skill_gaps"])

    def test_resume_analysis_infers_job_search_fields(self) -> None:
        from unittest.mock import patch

        resume = """ARUN KUMAR
Python Backend Developer
Bengaluru, Karnataka | arun@example.com

Backend developer with 3 years of experience building APIs with Python and FastAPI.
"""
        with patch("app.services.agent_service.generate_resume_insights_with_langchain") as mock_insights:
            mock_insights.return_value = {
                "extracted_skills": ["python", "fastapi"],
                "skill_gaps": [],
                "improvement_suggestions": [],
            }
            response = self.client.post(
                "/api/resume/analyze",
                json={"session_id": "profile-prefill", "resume_text": resume},
            )

        self.assertEqual(response.status_code, 200)
        memory = response.json()["memory"]
        self.assertEqual(memory["role"], "Python Backend Developer")
        self.assertEqual(memory["city"], "Bengaluru")
        self.assertEqual(memory["experience"], "3 years")


if __name__ == "__main__":
    unittest.main()
