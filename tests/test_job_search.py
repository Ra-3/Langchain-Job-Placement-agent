import unittest
from fastapi.testclient import TestClient
from app.main import app


class JobSearchEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_search_returns_matching_jobs_for_role_and_location(self) -> None:
        # Inject a small catalog into the service for the test
        from app import services as _services
        _services.agent_service.JOB_CATALOG[:] = [
            {
                "title": "Data Analyst",
                "company": "Acme Analytics",
                "location": "Bangalore",
                "summary": "Analyze business data and create executive dashboards.",
                "url": "https://example.com/jobs/1",
            }
        ]

        response = self.client.post(
            "/api/jobs/search",
            json={"role": "data analyst", "location": "Bangalore"},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["query"], "Data Analyst")
        self.assertGreaterEqual(len(data["jobs"]), 1)
        self.assertTrue(any(job["title"].lower().startswith("data analyst") for job in data["jobs"]))

    def test_search_falls_back_to_sample_jobs_when_no_provider(self) -> None:
        # Bug 2: with no live provider configured, an unmatched search returns
        # clearly-labelled sample listings instead of an empty, dead-end UI.
        response = self.client.post(
            "/api/jobs/search",
            json={"role": "quantum physicist", "location": "Tokyo"},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreater(len(data["jobs"]), 0)
        self.assertIn("sample", data["message"].lower())
        # The user-facing message must not leak backend env var names.
        self.assertNotIn("SERPAPI", data["message"].upper())

    def test_search_returns_empty_when_provider_configured_but_no_results(self) -> None:
        from unittest.mock import patch

        from app.core.config import settings

        # With a live provider configured, an empty provider result is a true
        # 'no results' outcome (no sample fallback).
        with patch.object(settings, "serpapi_api_key", "test-key"), patch(
            "app.services.agent_service._search_serpapi", return_value=[]
        ):
            response = self.client.post(
                "/api/jobs/search",
                json={"role": "quantum physicist", "location": "Tokyo"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["jobs"], [])
        self.assertEqual(data["status"], "no_results")


if __name__ == "__main__":
    unittest.main()
