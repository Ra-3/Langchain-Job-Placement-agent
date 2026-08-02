"""Application tracker + per-job workspace.

Pipeline: discovered -> saved -> preparing -> applied -> interview -> offer /
rejected. Saving a job snapshots the posting (listings disappear), and each
application carries its own workspace: evidence-based match, tailored resume
link, cover letter, interview prep, company research, follow-up email, notes.

Moving a card to "applied" stamps the date and auto-creates a follow-up
reminder five days out (if none is pending).
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Any

from app.clients.langchain_client import (
    generate_company_research_with_langchain,
    generate_cover_letter_with_langchain,
    generate_followup_email_with_langchain,
    generate_interview_prep_with_langchain,
)
from app.db.database import session_scope
from app.db.models import APPLICATION_STATUSES, Achievement, Application, Reminder, ResumeVersion, now
from app.services import company_service, privacy_service
from app.services.matching_service import evidence_match

logger = logging.getLogger(__name__)

FOLLOW_UP_DAYS = 5

WORKSPACE_KINDS = ("match", "cover_letter", "interview", "research", "followup")


class TrackerError(ValueError):
    pass


def _normalize(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def dedup_key_for(
    company: str | None, title: str | None, location: str | None, url: str | None
) -> str:
    """Stable key so the same vacancy never shows up twice (tracker or digest)."""
    base_url = _normalize(url).split("?")[0].rstrip("/")
    return "|".join([_normalize(company), _normalize(title), _normalize(location), base_url])[:300]


def _job_snapshot(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": (job.get("title") or "Untitled role").strip()[:200],
        "company": (job.get("company") or "").strip()[:200] or None,
        "location": (job.get("location") or "").strip()[:120] or None,
        "source_url": job.get("link") or job.get("url") or job.get("source_url"),
        "job_description": job.get("job_description") or job.get("summary") or job.get("description"),
        "requirements": [str(r) for r in (job.get("requirements") or [])][:12],
        "salary": job.get("salary"),
        "match_score": job.get("match") if isinstance(job.get("match"), int) else job.get("match_score"),
    }


def _as_match_job(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Shape an application snapshot like a job posting for evidence_match."""
    return {
        "title": snapshot.get("title"),
        "summary": snapshot.get("job_description") or "",
        "requirements": snapshot.get("requirements") or [],
    }


def create_application(
    job: dict[str, Any], status: str = "saved", resume_text: str | None = None
) -> tuple[dict[str, Any], bool]:
    """Save a job into the tracker. Returns (application, created); an existing
    application with the same dedup key is returned instead of duplicated."""
    if status not in APPLICATION_STATUSES:
        raise TrackerError(f"Unknown status '{status}'.")
    snapshot = _job_snapshot(job)
    key = dedup_key_for(
        snapshot["company"], snapshot["title"], snapshot["location"], snapshot["source_url"]
    )

    with session_scope() as db:
        existing = db.query(Application).filter(Application.dedup_key == key).first()
        if existing is not None:
            return existing.to_dict(full=True), False

        application = Application(status=status, dedup_key=key, **snapshot)
        resume = resume_text or _master_resume_content(db)
        match = evidence_match(resume, _as_match_job(snapshot))
        application.match_evidence = match
        if match["score"] is not None:
            application.match_score = match["score"]
        db.add(application)
        db.flush()
        return application.to_dict(full=True), True


def list_applications(status: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as db:
        query = db.query(Application)
        if status:
            query = query.filter(Application.status == status)
        applications = query.order_by(Application.updated_at.desc()).all()
        return [application.to_dict() for application in applications]


def board() -> dict[str, list[dict[str, Any]]]:
    """Applications grouped by status, in Kanban column order."""
    columns: dict[str, list[dict[str, Any]]] = {status: [] for status in APPLICATION_STATUSES}
    for application in list_applications():
        columns.setdefault(application["status"], []).append(application)
    return columns


def get_application(application_id: int) -> dict[str, Any]:
    with session_scope() as db:
        application = db.get(Application, application_id)
        if application is None:
            raise TrackerError("Application not found.")
        data = application.to_dict(full=True)
        if application.resume_version_id:
            version = db.get(ResumeVersion, application.resume_version_id)
            if version is not None:
                data["resume_version"] = version.to_dict(include_content=False)
        reminders = (
            db.query(Reminder)
            .filter(Reminder.application_id == application_id)
            .order_by(Reminder.due_at)
            .all()
        )
        data["reminders"] = [reminder.to_dict() for reminder in reminders]
        return data


_EDITABLE_FIELDS = (
    "title",
    "company",
    "location",
    "source_url",
    "salary",
    "recruiter_name",
    "recruiter_contact",
    "notes",
    "cover_letter",
    "followup_email",
    "company_research",
    "resume_version_id",
)


def update_application(application_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        application = db.get(Application, application_id)
        if application is None:
            raise TrackerError("Application not found.")

        if (
            "resume_version_id" in patch
            and patch["resume_version_id"] is not None
            and db.get(ResumeVersion, patch["resume_version_id"]) is None
        ):
            raise TrackerError("Resume version not found.")

        for field in _EDITABLE_FIELDS:
            if field in patch:
                setattr(application, field, patch[field])

        if "applied_at" in patch:
            application.applied_at = _parse_datetime(patch["applied_at"])

        new_status = patch.get("status")
        if new_status and new_status != application.status:
            if new_status not in APPLICATION_STATUSES:
                raise TrackerError(f"Unknown status '{new_status}'.")
            application.status = new_status
            if new_status == "applied":
                application.applied_at = application.applied_at or now()
                _ensure_follow_up_reminder(db, application)

        application.updated_at = now()
        db.flush()
        return application.to_dict(full=True)


def delete_application(application_id: int) -> None:
    with session_scope() as db:
        db.query(Reminder).filter(Reminder.application_id == application_id).delete()
        application = db.get(Application, application_id)
        if application is not None:
            db.delete(application)


def stale_applications(days: int = 7) -> list[dict[str, Any]]:
    """Applied applications with no movement for N days - 'no response yet'."""
    cutoff = now() - timedelta(days=days)
    with session_scope() as db:
        rows = (
            db.query(Application)
            .filter(Application.status == "applied", Application.updated_at <= cutoff)
            .order_by(Application.updated_at)
            .all()
        )
        return [row.to_dict() for row in rows]


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        raise TrackerError(f"Invalid date/time: {value!r}")


def _ensure_follow_up_reminder(db, application: Application) -> None:
    pending = (
        db.query(Reminder)
        .filter(Reminder.application_id == application.id, Reminder.done.is_(False))
        .first()
    )
    if pending is None:
        db.add(
            Reminder(
                application_id=application.id,
                message=f"Follow up on your application to {application.company or application.title}",
                due_at=now() + timedelta(days=FOLLOW_UP_DAYS),
            )
        )


def _master_resume_content(db) -> str | None:
    master = db.query(ResumeVersion).filter(ResumeVersion.is_master.is_(True)).first()
    return master.content if master else None


def _achievements_snapshot(db) -> list[dict[str, Any]]:
    achievements = db.query(Achievement).order_by(Achievement.created_at.desc()).limit(10).all()
    return [achievement.to_dict() for achievement in achievements]


def _achievements_block(achievements: list[dict[str, Any]]) -> str:
    lines = []
    for achievement in achievements:
        parts = [achievement["title"]]
        for label in ("situation", "task", "action", "result", "metrics"):
            if achievement.get(label):
                parts.append(f"{label.capitalize()}: {achievement[label]}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


# --- Offline fallbacks (no LLM provider available) ---------------------------


def _fallback_cover_letter(snapshot: dict[str, Any], resume_text: str | None) -> str:
    company = snapshot.get("company") or "your company"
    title = snapshot.get("title") or "the role"
    skills = ""
    if resume_text:
        match = evidence_match(resume_text, _as_match_job(snapshot))
        proven = [row["requirement"] for row in match["rows"] if row["strength"] != "gap"]
        skills = ", ".join(proven[:5])
    return (
        "Dear Hiring Manager,\n\n"
        f"I am excited to apply for the {title} role at {company}. "
        + (
            f"My background in {skills} aligns well with the responsibilities described for this position.\n\n"
            if skills
            else "My background aligns well with the responsibilities described for this position.\n\n"
        )
        + "In my recent work, I have focused on building reliable systems, collaborating clearly with "
        "stakeholders, and turning requirements into practical, maintainable solutions. I would welcome "
        f"the opportunity to bring that same ownership and care to {company}.\n\n"
        "Thank you for your time and consideration. I look forward to discussing how my experience can "
        "support your team.\n\nSincerely,\nYour Candidate"
    )


def _fallback_interview_prep(
    snapshot: dict[str, Any], resume_text: str | None, achievements: list[dict[str, Any]]
) -> dict[str, Any]:
    company = snapshot.get("company") or "the company"
    title = snapshot.get("title") or "the role"
    detected = evidence_match(resume_text or "", _as_match_job(snapshot))
    topics = [row["requirement"] for row in detected["rows"]][:6] or ["your core stack"]
    technical = [f"Walk me through a project where you used {topic}." for topic in topics[:4]]
    technical.append(f"How would you design a system for the main responsibility in this {title} role?")
    behavioral = [
        "Tell me about a time you disagreed with a teammate and how you resolved it.",
        "Describe a project that failed or slipped - what did you change afterwards?",
        "Tell me about the achievement you are most proud of and your specific role in it.",
    ]
    questions_to_ask = [
        "What does success look like in this role after six months?",
        "How does the team handle code review and deployments?",
        f"What is the biggest challenge the team at {company} is facing right now?",
    ]
    stories = []
    for achievement in achievements[:5]:
        story = f"{achievement['title']}: " + " ".join(
            filter(None, [achievement.get("situation"), achievement.get("task"),
                          achievement.get("action"), achievement.get("result")])
        )
        if achievement.get("metrics"):
            story += f" ({achievement['metrics']})"
        stories.append(story)
    return {
        "technical_questions": technical,
        "behavioral_questions": behavioral,
        "questions_to_ask": questions_to_ask,
        "star_stories": stories,
    }


def _fallback_research(snapshot: dict[str, Any]) -> str:
    company = snapshot.get("company") or "the company"
    title = snapshot.get("title") or "the role"
    return (
        f"## Research checklist for {company}\n\n"
        f"- What does {company} build/sell, and who are its customers?\n"
        f"- Recent news, funding, or product launches (check their site, LinkedIn, and news search).\n"
        f"- The team behind the '{title}' role - likely tech stack from the posting.\n\n"
        "## Questions to ask\n"
        "- What does the roadmap look like for the next two quarters?\n"
        "- How is the team structured and who would I work with day to day?\n"
        "- What separates a good hire from a great one in this role?\n\n"
        "(Generated offline - verify everything on the company's own channels.)"
    )


def _fallback_followup(snapshot: dict[str, Any]) -> str:
    applied = snapshot.get("applied_label") or "recently"
    company = snapshot.get("company") or "your company"
    title = snapshot.get("title") or "the role"
    return (
        f"Subject: Following up on my {title} application\n\n"
        "Dear Hiring Team,\n\n"
        f"I applied for the {title} position at {company} on {applied} and wanted to "
        "check in on the status of my application. I remain very interested in the role and believe my "
        "experience is a strong match for the responsibilities described.\n\n"
        "Please let me know if I can provide anything further.\n\n"
        "Best regards"
    )


async def generate_asset(application_id: int, kind: str, tone: str | None = None) -> dict[str, Any]:
    """Generate one workspace asset for an application and store it on the row."""
    if kind not in WORKSPACE_KINDS:
        raise TrackerError(f"Unknown workspace asset '{kind}'.")

    # One read to collect everything the generators need; LLM calls run with no
    # database session held open.
    with session_scope() as db:
        application = db.get(Application, application_id)
        if application is None:
            raise TrackerError("Application not found.")
        snapshot = application.to_dict(full=True)
        snapshot["applied_label"] = (
            application.applied_at.strftime("%d %b %Y") if application.applied_at else "recently"
        )
        resume_text = _master_resume_content(db)
        if application.resume_version_id:
            version = db.get(ResumeVersion, application.resume_version_id)
            if version is not None:
                resume_text = version.content
        achievements = _achievements_snapshot(db)

    title = snapshot["title"]
    company = snapshot.get("company") or "the company"
    description = snapshot.get("job_description") or ""
    masked_resume = privacy_service.mask_for_llm(resume_text)
    used_fallback = False

    if kind == "match":
        result = evidence_match(resume_text, _as_match_job(snapshot))
        stored = {"match_evidence": result}
        if result["score"] is not None:
            stored["match_score"] = result["score"]
        result_key = "match_evidence"

    elif kind == "cover_letter":
        result = None
        if resume_text:
            result = await generate_cover_letter_with_langchain(
                title, company, description, masked_resume, tone
            )
        if not result:
            used_fallback = True
            result = _fallback_cover_letter(snapshot, resume_text)
        stored = {"cover_letter": result}
        result_key = "cover_letter"

    elif kind == "interview":
        result = await generate_interview_prep_with_langchain(
            title, company, description, masked_resume or "not provided",
            _achievements_block(achievements),
        )
        if not result:
            used_fallback = True
            result = _fallback_interview_prep(snapshot, resume_text, achievements)
        result["generated_at"] = now().isoformat()
        stored = {"interview_prep": result}
        result_key = "interview_prep"

    elif kind == "research":
        # Ground the brief in live internet findings when SerpAPI is available.
        findings = await asyncio.to_thread(company_service.fetch_company_findings, company, title)
        result = await generate_company_research_with_langchain(
            title, company, description, internet_findings=findings
        )
        if not result:
            used_fallback = True
            result = _fallback_research(snapshot)
        stored = {"company_research": result}
        result_key = "company_research"

    else:  # followup
        result = await generate_followup_email_with_langchain(
            title, company, snapshot["applied_label"], snapshot.get("notes") or ""
        )
        if not result:
            used_fallback = True
            result = _fallback_followup(snapshot)
        stored = {"followup_email": result}
        result_key = "followup_email"

    _store(application_id, **stored)
    return {
        "application_id": application_id,
        "kind": kind,
        result_key: result,
        "used_fallback": used_fallback,
        "application": get_application(application_id),
    }


def _store(application_id: int, **fields: Any) -> None:
    with session_scope() as db:
        application = db.get(Application, application_id)
        if application is None:
            raise TrackerError("Application not found.")
        for key, value in fields.items():
            setattr(application, key, value)
        application.updated_at = now()
