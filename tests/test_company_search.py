"""Company-targeted search: live company intel, clarifying questions in the
chat response, and the LangChain-refined job-board query."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas import JobPosting


COMPANY_INTENT = {
    "intent": "job_search",
    "role": "python developer",
    "location": "Bangalore",
    "company": "TechNova",
    "follow_up": False,
    "needs_more_context": False,
}

COMPANY_INTEL = {
    "summary": "TechNova builds cloud data platforms and hires Python engineers year-round.",
    "tech_stack": ["Python", "AWS", "Docker"],
    "hiring_insights": ["Currently growing its Bangalore platform team."],
    "search_keywords": ["microservices", "data pipelines"],
    "tailoring_tips": ["Lead with cloud and pipeline experience."],
    "clarifying_questions": [
        {
            "question": "TechNova is hiring for platform and data teams - which fits you better?",
            "options": ["Platform engineering", "Data pipelines"],
        }
    ],
}


class CompanyTargetedChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _post_chat(self, text: str, session_id: str = "session-company"):
        return self.client.post("/api/chat", json={"session_id": session_id, "text": text})

    def test_company_search_briefs_and_asks_clarifying_questions(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=dict(COMPANY_INTENT),
        ), patch(
            "app.services.company_service.fetch_company_findings",
            return_value=["TechNova careers: hiring Python engineers in Bangalore"],
        ), patch(
            "app.services.company_service.research_company_intel_with_langchain",
            return_value=dict(COMPANY_INTEL),
        ):
            response = self._post_chat("Find me a python developer job at TechNova in Bangalore")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["route"], "JOB_SEARCH")
        self.assertEqual(data["company"], "TechNova")
        self.assertIn("at TechNova", data["reply"])
        self.assertIn("cloud data platforms", data["reply"])
        self.assertEqual(len(data["questions"]), 1)
        self.assertEqual(
            data["questions"][0]["options"], ["Platform engineering", "Data pipelines"]
        )
        # The target company's sample listing is boosted to the top.
        self.assertEqual(data["jobs"][0]["company"], "TechNova")
        self.assertEqual(data["memory"]["target_company"], "TechNova")

    def test_company_questions_are_only_asked_once_per_company(self) -> None:
        follow_up_intent = dict(COMPANY_INTENT, follow_up=True, location="Remote", company=None)
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            side_effect=[dict(COMPANY_INTENT), follow_up_intent],
        ), patch(
            "app.services.company_service.fetch_company_findings",
            return_value=[],
        ), patch(
            "app.services.company_service.research_company_intel_with_langchain",
            return_value=dict(COMPANY_INTEL),
        ) as research_mock:
            first = self._post_chat("Find python developer jobs at TechNova in Bangalore")
            second = self._post_chat("what about remote roles?")

        self.assertEqual(len(first.json()["questions"]), 1)
        # Second turn keeps the company but repeats neither the brief nor the
        # questions, and the cached intel avoids a second research round-trip.
        self.assertEqual(second.json()["questions"], [])
        self.assertEqual(second.json()["company"], "TechNova")
        research_mock.assert_awaited_once()

    def test_company_search_still_works_when_intel_unavailable(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=dict(COMPANY_INTENT),
        ), patch(
            "app.services.company_service.fetch_company_findings",
            return_value=[],
        ), patch(
            "app.services.company_service.research_company_intel_with_langchain",
            return_value=None,
        ):
            response = self._post_chat("Find python developer jobs at TechNova in Bangalore")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["route"], "JOB_SEARCH")
        self.assertEqual(data["questions"], [])
        self.assertIn("at TechNova", data["reply"])


class RefinedQueryJobSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_search_uses_langchain_refined_query_for_live_provider(self) -> None:
        plan = {
            "query": "senior python developer jobs at technova in bengaluru",
            "alternate_query": "python developer jobs in bengaluru",
            "focus_keywords": ["aws", "docker"],
        }
        live_job = JobPosting(
            id="live-1",
            title="Senior Python Developer",
            company="TechNova",
            location="Bengaluru",
            summary="Build data pipelines with Python, AWS, and Docker.",
            requirements=["Python", "AWS", "Docker"],
        )
        with patch.object(settings, "serpapi_api_key", "test-key"), patch(
            "app.services.agent_service.plan_job_search_with_langchain",
            return_value=plan,
        ) as plan_mock, patch(
            "app.services.agent_service._search_serpapi",
            return_value=[live_job],
        ) as serp_mock:
            response = self.client.post(
                "/api/jobs/search",
                json={
                    "session_id": "session-refined",
                    "role": "Python Developer",
                    "location": "Bengaluru",
                    "company": "TechNova",
                    "experience": "5",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["query_used"], plan["query"])
        plan_mock.assert_awaited_once()
        serp_mock.assert_called_once_with("Python Developer", "Bengaluru", plan["query"])
        self.assertEqual(data["jobs"][0]["company"], "TechNova")

    def test_search_retries_with_alternate_query_when_refined_query_is_empty(self) -> None:
        plan = {
            "query": "python developer jobs at technova in pune",
            "alternate_query": "python developer jobs in pune",
            "focus_keywords": [],
        }
        with patch.object(settings, "serpapi_api_key", "test-key"), patch(
            "app.services.agent_service.plan_job_search_with_langchain",
            return_value=plan,
        ), patch(
            "app.services.agent_service._search_serpapi",
            side_effect=[[], []],
        ) as serp_mock:
            response = self.client.post(
                "/api/jobs/search",
                json={
                    "session_id": "session-alt",
                    "role": "Python Developer",
                    "location": "Pune",
                    "company": "TechNova",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "no_results")
        self.assertEqual(data["query_used"], plan["alternate_query"])
        self.assertEqual(serp_mock.call_count, 2)
        serp_mock.assert_called_with("Python Developer", "Pune", plan["alternate_query"])


if __name__ == "__main__":
    unittest.main()
