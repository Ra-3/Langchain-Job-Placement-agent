"""Privacy controls for a single-user local deployment.

- Everything is stored in a local SQLite file; nothing syncs anywhere.
- ``mask_for_llm`` optionally strips contact details before resume text is
  sent to an external model.
- ``wipe_all_data`` is the "delete all my data" switch: every table plus the
  in-process session store.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.db.database import session_scope
from app.db.models import (
    Achievement,
    Application,
    AppSetting,
    DigestItem,
    Reminder,
    ResumeVersion,
    SavedSearch,
    SessionRecord,
    UserProfile,
)

logger = logging.getLogger(__name__)

_SETTINGS_KEY = "privacy"

DEFAULT_SETTINGS: dict[str, Any] = {
    # Redact emails/phones/links (and the profile name) before resume text is
    # sent to an external LLM provider.
    "mask_pii": False,
    # Require an explicit confirmation step in the UI before anything is sent
    # to an external service (kept client-side; stored here as the source of truth).
    "confirm_external_actions": True,
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)")
_URL_RE = re.compile(r"https?://\S+|www\.\S+|linkedin\.com/\S+|github\.com/\S+", re.I)


def get_settings() -> dict[str, Any]:
    try:
        with session_scope() as db:
            record = db.get(AppSetting, _SETTINGS_KEY)
            stored = dict(record.value) if record and isinstance(record.value, dict) else {}
    except Exception:
        logger.warning("Could not read privacy settings; using defaults.", exc_info=True)
        stored = {}
    return {**DEFAULT_SETTINGS, **stored}


def update_settings(patch: dict[str, Any]) -> dict[str, Any]:
    cleaned = {key: bool(value) for key, value in patch.items() if key in DEFAULT_SETTINGS}
    with session_scope() as db:
        record = db.get(AppSetting, _SETTINGS_KEY)
        if record is None:
            record = AppSetting(key=_SETTINGS_KEY, value={})
            db.add(record)
        record.value = {**(record.value or {}), **cleaned}
    return get_settings()


def mask_pii(text: str, extra_names: list[str] | None = None) -> str:
    """Redact contact details from free text before it leaves the machine."""
    masked = _EMAIL_RE.sub("[email removed]", text)
    masked = _URL_RE.sub("[link removed]", masked)
    masked = _PHONE_RE.sub("[phone removed]", masked)
    for name in extra_names or []:
        if name and len(name) >= 3:
            masked = re.sub(re.escape(name), "[name removed]", masked, flags=re.I)
    return masked


def mask_for_llm(text: str | None) -> str | None:
    """Apply PII masking when the setting is on; otherwise pass through."""
    if not text:
        return text
    try:
        if not get_settings().get("mask_pii"):
            return text
        names: list[str] = []
        with session_scope() as db:
            profile = db.get(UserProfile, 1)
            if profile and profile.full_name:
                names.append(profile.full_name)
        return mask_pii(text, extra_names=names)
    except Exception:
        logger.warning("PII masking failed; sending original text.", exc_info=True)
        return text


def data_summary() -> dict[str, int]:
    """What is stored locally right now — shown on the privacy page."""
    counts = {}
    with session_scope() as db:
        counts["profile"] = db.query(UserProfile).count()
        counts["sessions"] = db.query(SessionRecord).count()
        counts["applications"] = db.query(Application).count()
        counts["resume_versions"] = db.query(ResumeVersion).count()
        counts["saved_searches"] = db.query(SavedSearch).count()
        counts["digest_items"] = db.query(DigestItem).count()
        counts["reminders"] = db.query(Reminder).count()
        counts["achievements"] = db.query(Achievement).count()
    return counts


def wipe_all_data() -> dict[str, int]:
    """Delete every stored row. Returns the counts that were removed."""
    removed = data_summary()
    with session_scope() as db:
        # Children before parents to satisfy foreign keys.
        db.query(Reminder).delete()
        db.query(DigestItem).delete()
        db.query(Application).delete()
        db.query(ResumeVersion).delete()
        db.query(SavedSearch).delete()
        db.query(Achievement).delete()
        db.query(SessionRecord).delete()
        db.query(UserProfile).delete()
        db.query(AppSetting).delete()

    # Also clear the live in-process store so the running server forgets too.
    from app.services.agent_service import SESSION_MEMORY

    SESSION_MEMORY.clear()
    return removed
