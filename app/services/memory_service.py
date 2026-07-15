"""Session-memory persistence: mirrors the in-process session store to the
database so conversations survive a backend restart.

Only JSON-safe facts and the chat transcript are persisted; live LangChain
objects are rebuilt on load. Every function is fail-soft: a database problem
must never break a chat turn, so errors are logged and swallowed.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import AIMessage, HumanMessage

from app.db.database import session_scope
from app.db.models import SessionRecord

logger = logging.getLogger(__name__)

# Facts worth keeping across restarts. Ephemeral flags (turn_recorded) and
# live objects (chat_history) are handled separately or dropped.
_PERSISTED_KEYS = (
    "role",
    "city",
    "location",
    "experience",
    "target_company",
    "company_intel",
    "company_briefed",
    "resume_text",
    "extracted_skills",
    "jobs_viewed",
    "selected_job",
    "cover_letter",
    "cover_letter_job",
    "pending_slot",
    "resume_prompt_shown",
)

_MAX_PERSISTED_TURNS = 30


def serialize_context(context: dict[str, Any]) -> dict[str, Any]:
    data = {key: context[key] for key in _PERSISTED_KEYS if context.get(key) is not None}
    history = context.get("chat_history")
    if isinstance(history, InMemoryChatMessageHistory) and history.messages:
        data["chat_turns"] = [
            {"type": message.type, "content": message.content}
            for message in history.messages[-_MAX_PERSISTED_TURNS:]
            if isinstance(message.content, str)
        ]
    return data


def hydrate_context(data: dict[str, Any]) -> dict[str, Any]:
    context: dict[str, Any] = {key: value for key, value in data.items() if key in _PERSISTED_KEYS}
    turns = data.get("chat_turns") or []
    if turns:
        history = InMemoryChatMessageHistory()
        for turn in turns:
            content = turn.get("content")
            if not isinstance(content, str):
                continue
            if turn.get("type") == "human":
                history.add_message(HumanMessage(content=content))
            else:
                history.add_message(AIMessage(content=content))
        context["chat_history"] = history
    return context


def load_session(session_id: str) -> dict[str, Any] | None:
    try:
        with session_scope() as db:
            record = db.get(SessionRecord, session_id)
            if record is None or not record.context:
                return None
            return hydrate_context(dict(record.context))
    except Exception:
        logger.warning("Could not load persisted session %s", session_id, exc_info=True)
        return None


def save_session(session_id: str, context: dict[str, Any]) -> None:
    try:
        data = serialize_context(context)
        with session_scope() as db:
            record = db.get(SessionRecord, session_id)
            if record is None:
                record = SessionRecord(session_id=session_id, context=data)
                db.add(record)
            else:
                record.context = data
    except Exception:
        logger.warning("Could not persist session %s", session_id, exc_info=True)


def delete_session(session_id: str) -> None:
    try:
        with session_scope() as db:
            record = db.get(SessionRecord, session_id)
            if record is not None:
                db.delete(record)
    except Exception:
        logger.warning("Could not delete persisted session %s", session_id, exc_info=True)
