import asyncio
from unittest.mock import patch

from langchain_core.language_models import FakeListChatModel

from app.clients.langchain_client import _complete


class _RecordingChatModel(FakeListChatModel):
    calls: int = 0

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


class _FailingChatModel(_RecordingChatModel):
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        raise RuntimeError("provider unavailable")


def test_groq_is_used_when_gemini_fails():
    gemini = _FailingChatModel(responses=["unused"])
    groq = _RecordingChatModel(responses=["Groq response"])

    with patch(
        "app.clients.langchain_client._chat_models",
        return_value=iter([("gemini", gemini), ("groq", groq)]),
    ):
        assert asyncio.run(_complete("system", "user")) == "Groq response"

    assert gemini.calls == 1
    assert groq.calls == 1


def test_groq_is_not_called_when_gemini_succeeds():
    gemini = _RecordingChatModel(responses=["Gemini response"])
    groq = _RecordingChatModel(responses=["should not be used"])

    with patch(
        "app.clients.langchain_client._chat_models",
        return_value=iter([("gemini", gemini), ("groq", groq)]),
    ):
        assert asyncio.run(_complete("system", "user")) == "Gemini response"

    assert gemini.calls == 1
    assert groq.calls == 0
