import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class ChatFlowEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_chat_can_handle_job_search_request(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={
                "session_id": "session-1",
                "text": "Find data analyst jobs in Bangalore",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("data analyst", data["reply"].lower())
        self.assertIn("Bangalore", data["reply"])

    def test_chat_can_handle_resume_analysis_request(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={
                "session_id": "session-2",
                "text": "Analyze my resume for a data analyst role",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("resume", data["reply"].lower())

    def test_chat_can_handle_generic_role_and_location_request(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={
                "session_id": "session-3",
                "text": "Find backend developer jobs in Chicago",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("backend developer", data["reply"].lower())
        self.assertIn("Chicago", data["reply"])

    def test_chat_requests_more_context_when_role_and_location_are_missing(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={
                "session_id": "session-4",
                "text": "Find me some jobs",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("role", data["reply"].lower())
        self.assertIn("city", data["reply"].lower())

    def test_chat_first_job_ask_suggests_resume_upload_then_falls_back_to_slots(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=None,
        ):
            first = self.client.post(
                "/api/chat",
                json={"session_id": "session-resume-first", "text": "Find me some jobs"},
            )
            second = self.client.post(
                "/api/chat",
                json={"session_id": "session-resume-first", "text": "Find me some jobs"},
            )

        self.assertEqual(first.status_code, 200)
        first_reply = first.json()["reply"].lower()
        self.assertIn("upload", first_reply)
        self.assertIn("resume", first_reply)

        self.assertEqual(second.status_code, 200)
        second_reply = second.json()["reply"].lower()
        self.assertNotIn("upload", second_reply)
        self.assertIn("role", second_reply)

    def test_chat_gives_career_advice(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=None,
        ), patch(
            "app.services.agent_service.generate_career_advice_with_langchain",
            return_value="Focus on system design practice and mock interviews.",
        ):
            response = self.client.post(
                "/api/chat",
                json={
                    "session_id": "session-advice",
                    "text": "Any advice on how I can grow my career?",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["route"], "CAREER_ADVICE")
        self.assertEqual(data["status"], "success")
        self.assertIn("system design", data["reply"].lower())

    def test_chat_career_advice_uses_fallback_when_llm_unavailable(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=None,
        ), patch(
            "app.services.agent_service.generate_career_advice_with_langchain",
            return_value=None,
        ):
            response = self.client.post(
                "/api/chat",
                json={
                    "session_id": "session-advice-fallback",
                    "text": "Any interview advice for me?",
                },
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["route"], "CAREER_ADVICE")
        self.assertEqual(data["status"], "fallback")
        self.assertIn("resume", data["reply"].lower())

    def test_chat_stream_endpoint_streams_advice_tokens(self) -> None:
        async def fake_stream(*args, **kwargs):
            yield "Practice "
            yield "interviews."

        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=None,
        ), patch(
            "app.services.agent_service.stream_career_advice_with_langchain",
            new=fake_stream,
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"session_id": "session-stream", "text": "Any interview advice for me?"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/event-stream", response.headers["content-type"])
        body = response.text
        self.assertIn("event: meta", body)
        self.assertIn("event: token", body)
        self.assertIn("Practice ", body)
        self.assertIn("event: done", body)
        self.assertIn("CAREER_ADVICE", body)

    def test_chat_stream_endpoint_handles_non_advice_routes(self) -> None:
        with patch(
            "app.services.agent_service.infer_chat_intent_with_langchain",
            return_value=None,
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"session_id": "session-stream-2", "text": "Find data analyst jobs in Bangalore"},
            )

        self.assertEqual(response.status_code, 200)
        body = response.text
        self.assertIn("event: done", body)
        self.assertIn("JOB_SEARCH", body)
        self.assertIn("data analyst", body.lower())


if __name__ == "__main__":
    unittest.main()
