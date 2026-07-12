import unittest
from fastapi.testclient import TestClient
from app.main import app


class ChatMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_chat_remembers_previous_role_and_location(self) -> None:
        first_response = self.client.post(
            "/api/chat",
            json={"session_id": "memory-1", "text": "Find data analyst jobs in Bangalore"},
        )
        second_response = self.client.post(
            "/api/chat",
            json={"session_id": "memory-1", "text": "What about Hyderabad?"},
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        second_reply = second_response.json()["reply"]
        self.assertIn("data analyst", second_reply.lower())
        self.assertIn("Hyderabad", second_reply)


if __name__ == "__main__":
    unittest.main()
