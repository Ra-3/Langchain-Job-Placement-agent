"""Regression tests for the flow bugs fixed in the agent service."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class BugFixRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_bug1_followup_reply_never_says_none(self) -> None:
        """Follow-up job search must reuse remembered role/city in the reply,
        not print 'None in None'."""
        self.client.post(
            "/api/chat",
            json={"session_id": "b1", "text": "Find data analyst jobs in Hyderabad"},
        )
        follow_up = self.client.post(
            "/api/chat",
            json={"session_id": "b1", "text": "show me more"},
        )

        self.assertEqual(follow_up.status_code, 200)
        reply = follow_up.json()["reply"]
        self.assertNotIn("None", reply)

    def test_bug3_experience_string_is_normalized_to_years(self) -> None:
        """A numeric-string experience ('4') is stored as '4 years'."""
        response = self.client.post(
            "/api/jobs/search",
            json={"role": "python developer", "location": "Bangalore", "experience": "4"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["memory"]["experience"], "4 years")

    def test_bug4_chat_cover_letter_targets_named_company(self) -> None:
        """Naming a company in chat selects that job, not the first result."""
        # Seed jobs then request a cover letter for the second company by name.
        search = self.client.post(
            "/api/jobs/search",
            json={"session_id": "b4", "role": "developer"},
        )
        jobs = search.json()["memory"]["jobs_viewed"]
        self.assertGreaterEqual(len(jobs), 2)
        # Pick a job that is NOT the first result, to prove name-matching works
        # rather than the old always-first-job behaviour.
        target = jobs[1]

        # Provide a resume so cover letter generation can proceed.
        self.client.post(
            "/api/resume/analyze",
            json={
                "session_id": "b4",
                "resume_text": "Experienced Python developer with FastAPI, SQL, Git and 3 years building APIs.",
            },
        )

        with patch(
            "app.services.agent_service.generate_cover_letter_with_langchain",
            return_value=None,
        ):
            response = self.client.post(
                "/api/chat",
                json={"session_id": "b4", "text": f"Write a cover letter for the {target['company']} role"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertIn(target["company"], data["letter"])

    def test_bug8_short_resume_is_rejected_even_with_target_role(self) -> None:
        """A too-short body is rejected regardless of a target role being set."""
        response = self.client.post(
            "/api/resume/analyze",
            json={
                "session_id": "b8",
                "resume_text": "hi there",
                "target_role": "Developer",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "error")
        self.assertIn("full resume", data["message"].lower())

    def test_session_reset_clears_memory(self) -> None:
        self.client.post(
            "/api/chat",
            json={"session_id": "reset-1", "text": "Find data analyst jobs in Pune"},
        )
        before = self.client.get("/api/sessions/reset-1/memory").json()["memory"]
        self.assertTrue(before["role"])

        deleted = self.client.delete("/api/sessions/reset-1/memory")
        self.assertEqual(deleted.status_code, 200)
        after = deleted.json()["memory"]
        self.assertFalse(after["role"])


if __name__ == "__main__":
    unittest.main()
