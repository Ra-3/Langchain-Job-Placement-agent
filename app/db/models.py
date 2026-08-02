"""ORM models for the three memory levels and the personal job-search data.

- Permanent profile: ``UserProfile`` (single row) + ``ResumeVersion`` (master
  resume and its controlled variants).
- Session memory: ``SessionRecord`` mirrors the in-process session store so a
  backend restart no longer loses the conversation facts.
- Application memory: ``Application`` holds one job's whole workspace (job
  snapshot, match evidence, documents, interview prep, notes, dates).

Every ``to_dict`` returns plain JSON-serializable data for the API layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

# Kanban pipeline for the application tracker, in board order.
APPLICATION_STATUSES = [
    "discovered",
    "saved",
    "preparing",
    "applied",
    "interview",
    "offer",
    "rejected",
]


def now() -> datetime:
    """Naive local time: this is a single-user local app, so reminders and
    follow-ups are stored and compared in the user's own clock."""
    return datetime.now().replace(microsecond=0)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class UserProfile(Base):
    """Permanent profile (one row, id=1): survives every restart and session."""

    __tablename__ = "user_profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    full_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(40))
    headline: Mapped[str | None] = mapped_column(String(200))
    preferred_roles: Mapped[list] = mapped_column(JSON, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSON, default=list)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    experience: Mapped[str | None] = mapped_column(String(60))
    expected_salary: Mapped[str | None] = mapped_column(String(80))
    notice_period: Mapped[str | None] = mapped_column(String(80))
    remote_preference: Mapped[str | None] = mapped_column(String(20))  # remote|hybrid|onsite|any
    links: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "headline": self.headline,
            "preferred_roles": self.preferred_roles or [],
            "preferred_locations": self.preferred_locations or [],
            "skills": self.skills or [],
            "experience": self.experience,
            "expected_salary": self.expected_salary,
            "notice_period": self.notice_period,
            "remote_preference": self.remote_preference,
            "links": self.links or {},
            "updated_at": _iso(self.updated_at),
        }


class SessionRecord(Base):
    """Persisted copy of one session's short-term memory (facts + chat turns)."""

    __tablename__ = "session_memory"

    session_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ResumeVersion(Base):
    """Master resume plus named variants (e.g. 'Backend developer')."""

    __tablename__ = "resume_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Existing locally generated labels can include role, company, style, and a
    # timestamp; PostgreSQL enforces this limit whereas SQLite did not.
    name: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_master: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    def to_dict(self, include_content: bool = True) -> dict[str, Any]:
        data = {
            "id": self.id,
            "name": self.name,
            "notes": self.notes,
            "is_master": self.is_master,
            "characters": len(self.content or ""),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }
        if include_content:
            data["content"] = self.content
        return data


class Application(Base):
    """One tracked job application and its whole workspace."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(20), default="saved")
    title: Mapped[str] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(120))
    source_url: Mapped[str | None] = mapped_column(Text)
    job_description: Mapped[str | None] = mapped_column(Text)  # snapshot: listings disappear
    requirements: Mapped[list] = mapped_column(JSON, default=list)
    salary: Mapped[str | None] = mapped_column(String(120))
    match_score: Mapped[int | None] = mapped_column(Integer)
    match_evidence: Mapped[dict | None] = mapped_column(JSON)
    resume_version_id: Mapped[int | None] = mapped_column(ForeignKey("resume_versions.id"))
    cover_letter: Mapped[str | None] = mapped_column(Text)
    interview_prep: Mapped[dict | None] = mapped_column(JSON)
    company_research: Mapped[str | None] = mapped_column(Text)
    followup_email: Mapped[str | None] = mapped_column(Text)
    recruiter_name: Mapped[str | None] = mapped_column(String(120))
    recruiter_contact: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime)
    dedup_key: Mapped[str | None] = mapped_column(String(300), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    def to_dict(self, full: bool = False) -> dict[str, Any]:
        data = {
            "id": self.id,
            "status": self.status,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "source_url": self.source_url,
            "salary": self.salary,
            "match_score": self.match_score,
            "resume_version_id": self.resume_version_id,
            "recruiter_name": self.recruiter_name,
            "recruiter_contact": self.recruiter_contact,
            "applied_at": _iso(self.applied_at),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
            "has_cover_letter": bool(self.cover_letter),
            "has_interview_prep": bool(self.interview_prep),
            "has_match_evidence": bool(self.match_evidence),
        }
        if full:
            data.update(
                {
                    "job_description": self.job_description,
                    "requirements": self.requirements or [],
                    "match_evidence": self.match_evidence,
                    "cover_letter": self.cover_letter,
                    "interview_prep": self.interview_prep,
                    "company_research": self.company_research,
                    "followup_email": self.followup_email,
                    "notes": self.notes,
                }
            )
        return data


class SavedSearch(Base):
    """A reusable search profile the scheduler runs on an interval."""

    __tablename__ = "saved_searches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(120))
    location: Mapped[str | None] = mapped_column(String(120))
    experience: Mapped[str | None] = mapped_column(String(60))
    interval_hours: Mapped[int] = mapped_column(Integer, default=24)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "location": self.location,
            "experience": self.experience,
            "interval_hours": self.interval_hours,
            "enabled": self.enabled,
            "last_run_at": _iso(self.last_run_at),
            "created_at": _iso(self.created_at),
        }


class DigestItem(Base):
    """A deduplicated job found by a saved search; the daily digest shows the
    ones not reviewed yet."""

    __tablename__ = "digest_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    search_id: Mapped[int | None] = mapped_column(ForeignKey("saved_searches.id"))
    dedup_key: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(120))
    summary: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    salary: Mapped[str | None] = mapped_column(String(120))
    match: Mapped[int | None] = mapped_column(Integer)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    found_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "search_id": self.search_id,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "summary": self.summary,
            "link": self.link,
            "salary": self.salary,
            "match": self.match,
            "reviewed": self.reviewed,
            "found_at": _iso(self.found_at),
        }


class Reminder(Base):
    """Follow-up / interview reminders; exportable as .ics calendar events."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id"))
    message: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "application_id": self.application_id,
            "message": self.message,
            "due_at": _iso(self.due_at),
            "done": self.done,
            "overdue": (not self.done) and self.due_at is not None and self.due_at <= now(),
            "created_at": _iso(self.created_at),
        }


class Achievement(Base):
    """Reusable achievement library: strongest projects/results stored once,
    reused for STAR interview stories and cover letters."""

    __tablename__ = "achievements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    situation: Mapped[str | None] = mapped_column(Text)
    task: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    metrics: Mapped[str | None] = mapped_column(String(300))
    skills: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "situation": self.situation,
            "task": self.task,
            "action": self.action,
            "result": self.result,
            "metrics": self.metrics,
            "skills": self.skills or [],
            "created_at": _iso(self.created_at),
        }


class AppSetting(Base):
    """Key/value store for privacy and app settings."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
