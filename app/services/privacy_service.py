"""Privacy controls for a single-user local deployment.

- Application and RAG data share one local PostgreSQL database.
- ``mask_for_llm`` optionally strips contact details before resume text is
  sent to an external model.
- ``wipe_all_data`` is the "delete all my data" switch: every table plus the
  in-process session store.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import text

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

_KNOWLEDGE_TABLES = ("company_docs", "company_briefs")
_POSTGRES_PURGE_TABLES = (
    "reminders",
    "digest_items",
    "applications",
    "resume_versions",
    "saved_searches",
    "achievements",
    "session_memory",
    "user_profile",
    "app_settings",
    "company_docs",
    "company_briefs",
)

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
        # Privacy must fail closed.  Even when the settings/profile lookup is
        # unavailable, the stateless redactor can still remove contact details
        # without a database connection.  Names may remain because they depend
        # on the profile, but the original email/phone/link must never leak.
        logger.warning("PII masking lookup failed; applying baseline redaction.", exc_info=True)
        return mask_pii(text)


def _knowledge_tables(db) -> list[str]:
    """Return knowledge tables present in the unified PostgreSQL database.

    Tests still use an isolated SQLite database, where pgvector is intentionally
    disabled and these tables do not exist.
    """
    if db.get_bind().dialect.name != "postgresql":
        return []
    rows = db.execute(
        text(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN ('company_docs', 'company_briefs')
            """
        )
    ).scalars()
    return [name for name in rows if name in _KNOWLEDGE_TABLES]


def _data_summary(db) -> dict[str, int]:
    counts: dict[str, int] = {}
    counts["profile"] = db.query(UserProfile).count()
    counts["sessions"] = db.query(SessionRecord).count()
    counts["applications"] = db.query(Application).count()
    counts["resume_versions"] = db.query(ResumeVersion).count()
    counts["saved_searches"] = db.query(SavedSearch).count()
    counts["digest_items"] = db.query(DigestItem).count()
    counts["reminders"] = db.query(Reminder).count()
    counts["achievements"] = db.query(Achievement).count()
    counts["app_settings"] = db.query(AppSetting).count()
    knowledge_tables = _knowledge_tables(db)
    counts["knowledge_chunks"] = (
        int(db.execute(text("SELECT count(*) FROM company_docs")).scalar_one())
        if "company_docs" in knowledge_tables
        else 0
    )
    counts["company_briefs"] = (
        int(db.execute(text("SELECT count(*) FROM company_briefs")).scalar_one())
        if "company_briefs" in knowledge_tables
        else 0
    )
    return counts


def data_summary() -> dict[str, int]:
    """What is stored locally right now — shown on the privacy page."""
    with session_scope() as db:
        return _data_summary(db)


def wipe_all_data() -> dict[str, int]:
    """Delete every application and RAG row in one database transaction."""
    with session_scope() as db:
        if db.get_bind().dialect.name == "postgresql":
            existing = set(
                db.execute(
                    text(
                        """
                        SELECT table_name
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                        """
                    )
                ).scalars()
            )
            missing = [name for name in _POSTGRES_PURGE_TABLES if name not in existing]
            if missing:
                raise RuntimeError(
                    "Refusing an incomplete data purge; missing PostgreSQL tables: "
                    + ", ".join(missing)
                )

            names = ", ".join(_POSTGRES_PURGE_TABLES)
            # The lock makes the inventory and wipe one consistent operation.
            # PostgreSQL TRUNCATE is transactional and no CASCADE is used, so a
            # forgotten future FK table causes a rollback instead of data residue.
            db.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))
            removed = _data_summary(db)
            db.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY"))
        else:
            # Isolated unit tests use SQLite; production always takes the
            # PostgreSQL path above.
            removed = _data_summary(db)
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
