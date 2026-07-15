"""Floating letter chat: POST /cover-letter/refine applies one instruction to
the current draft and keeps the session's stored letter up to date."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


ORIGINAL_LETTER = (
    "Dear Hiring Manager,\n\nI am excited to apply for the Python Developer role at "
    "TechNova. My background in Python and FastAPI aligns well with this position.\n\n"
    "Sincerely,\nYour Candidate"
)

SHORTENED_LETTER = (
    "Dear Hiring Manager,\n\nMy Python and FastAPI experience fits the Python Developer "
    "role at TechNova.\n\nSincerely,\nYour Candidate"
)


class CoverLetterRefineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _refine(self, payload: dict):
        return self.client.post("/api/cover-letter/refine", json=payload)

    def test_refine_updates_letter_with_instruction(self) -> None:
        with patch(
            "app.services.agent_service.refine_cover_letter_with_langchain",
            return_value=SHORTENED_LETTER,
        ) as refine_mock:
            response = self._refine(
                {
                    "session_id": "session-refine",
                    "instruction": "Make it shorter",
                    "cover_letter": ORIGINAL_LETTER,
                }
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["cover_letter"], SHORTENED_LETTER)
        refine_mock.assert_awaited_once()
        self.assertEqual(refine_mock.await_args.args[0], ORIGINAL_LETTER)
        self.assertEqual(refine_mock.await_args.args[1], "Make it shorter")

    def test_refine_defaults_to_the_session_letter_for_follow_ups(self) -> None:
        with patch(
            "app.services.agent_service.refine_cover_letter_with_langchain",
            side_effect=[SHORTENED_LETTER, ORIGINAL_LETTER],
        ) as refine_mock:
            first = self._refine(
                {
                    "session_id": "session-follow-up",
                    "instruction": "Make it shorter",
                    "cover_letter": ORIGINAL_LETTER,
                }
            )
            # No cover_letter in the second call: it must build on the stored
            # result of the first refinement, not the original draft.
            second = self._refine(
                {
                    "session_id": "session-follow-up",
                    "instruction": "Actually make it longer again",
                }
            )

        self.assertEqual(first.json()["cover_letter"], SHORTENED_LETTER)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "success")
        self.assertEqual(refine_mock.await_args.args[0], SHORTENED_LETTER)

    def test_refine_requires_an_existing_letter(self) -> None:
        response = self._refine(
            {"session_id": "session-no-letter", "instruction": "Make it shorter"}
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "needs_input")
        self.assertIn("generate a cover letter first", data["message"].lower())

    def test_refine_keeps_letter_unchanged_when_llm_unavailable(self) -> None:
        with patch(
            "app.services.agent_service.refine_cover_letter_with_langchain",
            return_value=None,
        ):
            response = self._refine(
                {
                    "session_id": "session-refine-down",
                    "instruction": "Make it shorter",
                    "cover_letter": ORIGINAL_LETTER,
                }
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "fallback")
        self.assertEqual(data["cover_letter"], ORIGINAL_LETTER)
        self.assertIn("unchanged", data["message"].lower())


if __name__ == "__main__":
    unittest.main()
