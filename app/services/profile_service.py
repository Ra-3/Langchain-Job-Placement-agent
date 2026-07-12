"""Permanent user profile: the top memory level.

One row that survives restarts and session resets: contact details, skills,
preferred roles/locations, salary expectations. Resume analysis feeds it
automatically (merge-only: it fills blanks and unions skills, never
overwrites what the user typed)."""

from __future__ import annotations

import logging
from typing import Any

from app.db.database import session_scope
from app.db.models import ResumeVersion, UserProfile, now

logger = logging.getLogger(__name__)

_EDITABLE_FIELDS = (
    "full_name",
    "email",
    "phone",
    "headline",
    "preferred_roles",
    "preferred_locations",
    "skills",
    "experience",
    "expected_salary",
    "notice_period",
    "remote_preference",
    "links",
)


def _get_or_create(db) -> UserProfile:
    profile = db.get(UserProfile, 1)
    if profile is None:
        profile = UserProfile(id=1)
        db.add(profile)
        db.flush()
    return profile


def get_profile() -> dict[str, Any]:
    with session_scope() as db:
        return _get_or_create(db).to_dict()


def update_profile(patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        profile = _get_or_create(db)
        for field in _EDITABLE_FIELDS:
            if field in patch:
                setattr(profile, field, patch[field])
        profile.updated_at = now()
        db.flush()
        return profile.to_dict()


def merge_resume_facts(
    role: str | None = None,
    location: str | None = None,
    experience: str | None = None,
    skills: list[str] | None = None,
    resume_text: str | None = None,
) -> None:
    """Fold facts learned during a session into the permanent profile.

    Merge-only semantics: lists are unioned, scalars fill blanks. Also saves
    the first uploaded resume as the master version so tailoring has a base.
    Fail-soft: profile enrichment must never break resume analysis."""
    try:
        with session_scope() as db:
            profile = _get_or_create(db)
            if role and role not in (profile.preferred_roles or []):
                profile.preferred_roles = [*(profile.preferred_roles or []), role]
            if location and location not in (profile.preferred_locations or []):
                profile.preferred_locations = [*(profile.preferred_locations or []), location]
            if experience and not profile.experience:
                profile.experience = experience
            if skills:
                merged = {skill.lower(): skill for skill in (profile.skills or [])}
                for skill in skills:
                    if isinstance(skill, str) and skill.strip():
                        merged.setdefault(skill.lower(), skill)
                profile.skills = sorted(merged.values(), key=str.lower)
            profile.updated_at = now()

            if resume_text and len(resume_text.strip()) >= 40:
                has_master = (
                    db.query(ResumeVersion).filter(ResumeVersion.is_master.is_(True)).first()
                )
                if has_master is None:
                    db.add(
                        ResumeVersion(
                            name="Master resume",
                            content=resume_text,
                            is_master=True,
                            notes="Auto-saved from the first analyzed resume.",
                        )
                    )
    except Exception:
        logger.warning("Could not merge resume facts into profile.", exc_info=True)


def profile_skills() -> list[str]:
    """Skills from the permanent profile, for match scoring outside a session."""
    try:
        with session_scope() as db:
            profile = db.get(UserProfile, 1)
            return list(profile.skills or []) if profile else []
    except Exception:
        return []
