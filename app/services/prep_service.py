"""Reminders and the achievement library.

Reminders are stored locally and surfaced in the UI; each one exports as a
standard .ics event so it can be added to Google/Apple Calendar without
granting the app any calendar access (privacy-first: the file is generated
locally and imported by the user)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.db.database import session_scope
from app.db.models import Achievement, Application, Reminder, now


class PrepError(ValueError):
    pass


# --- Reminders ---------------------------------------------------------------


def list_reminders(include_done: bool = False) -> list[dict[str, Any]]:
    with session_scope() as db:
        query = db.query(Reminder)
        if not include_done:
            query = query.filter(Reminder.done.is_(False))
        reminders = query.order_by(Reminder.due_at).all()
        data = [reminder.to_dict() for reminder in reminders]
        # Attach the application label so the list is readable on its own.
        app_ids = {r["application_id"] for r in data if r["application_id"]}
        if app_ids:
            labels = {
                application.id: f"{application.title}"
                + (f" @ {application.company}" if application.company else "")
                for application in db.query(Application).filter(Application.id.in_(app_ids)).all()
            }
            for reminder in data:
                reminder["application_label"] = labels.get(reminder["application_id"])
        return data


def create_reminder(
    message: str,
    due_at: str | datetime | None = None,
    in_days: float | None = None,
    application_id: int | None = None,
) -> dict[str, Any]:
    if not (message or "").strip():
        raise PrepError("The reminder needs a message.")
    if due_at is None and in_days is None:
        raise PrepError("Give the reminder a due date (due_at) or an offset (in_days).")
    if due_at is not None and not isinstance(due_at, datetime):
        try:
            due_at = datetime.fromisoformat(str(due_at))
        except ValueError:
            raise PrepError(f"Invalid due date: {due_at!r}")
    if due_at is None:
        due_at = now() + timedelta(days=float(in_days))

    with session_scope() as db:
        if application_id is not None and db.get(Application, application_id) is None:
            raise PrepError("Application not found.")
        reminder = Reminder(
            message=message.strip(), due_at=due_at.replace(microsecond=0), application_id=application_id
        )
        db.add(reminder)
        db.flush()
        return reminder.to_dict()


def update_reminder(reminder_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        reminder = db.get(Reminder, reminder_id)
        if reminder is None:
            raise PrepError("Reminder not found.")
        if "done" in patch:
            reminder.done = bool(patch["done"])
        if "message" in patch and (patch["message"] or "").strip():
            reminder.message = patch["message"].strip()
        if "due_at" in patch and patch["due_at"]:
            try:
                reminder.due_at = datetime.fromisoformat(str(patch["due_at"]))
            except ValueError:
                raise PrepError(f"Invalid due date: {patch['due_at']!r}")
        db.flush()
        return reminder.to_dict()


def delete_reminder(reminder_id: int) -> None:
    with session_scope() as db:
        reminder = db.get(Reminder, reminder_id)
        if reminder is not None:
            db.delete(reminder)


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def reminder_ics(reminder_id: int) -> tuple[str, str]:
    """Return (filename, ics_text) for one reminder as a calendar event."""
    with session_scope() as db:
        reminder = db.get(Reminder, reminder_id)
        if reminder is None:
            raise PrepError("Reminder not found.")
        summary = reminder.message
        description = ""
        if reminder.application_id:
            application = db.get(Application, reminder.application_id)
            if application is not None:
                description = f"{application.title}" + (
                    f" at {application.company}" if application.company else ""
                )
                if application.source_url:
                    description += f"\n{application.source_url}"
        due = reminder.due_at

    stamp = now().strftime("%Y%m%dT%H%M%S")
    start = due.strftime("%Y%m%dT%H%M%S")
    end = (due + timedelta(minutes=30)).strftime("%Y%m%dT%H%M%S")
    ics = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Job Placement Agent//Reminders//EN",
            "BEGIN:VEVENT",
            f"UID:reminder-{reminder_id}@job-placement-agent.local",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{start}",
            f"DTEND:{end}",
            f"SUMMARY:{_ics_escape(summary)}",
            *( [f"DESCRIPTION:{_ics_escape(description)}"] if description else [] ),
            "BEGIN:VALARM",
            "TRIGGER:-PT30M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_ics_escape(summary)}",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in summary.lower())[:40]
    return f"reminder-{safe or reminder_id}.ics", ics


# --- Achievement library -----------------------------------------------------

_ACHIEVEMENT_FIELDS = ("title", "situation", "task", "action", "result", "metrics", "skills")


def list_achievements() -> list[dict[str, Any]]:
    with session_scope() as db:
        achievements = db.query(Achievement).order_by(Achievement.created_at.desc()).all()
        return [achievement.to_dict() for achievement in achievements]


def create_achievement(payload: dict[str, Any]) -> dict[str, Any]:
    if not (payload.get("title") or "").strip():
        raise PrepError("The achievement needs a title.")
    with session_scope() as db:
        achievement = Achievement(
            **{field: payload.get(field) for field in _ACHIEVEMENT_FIELDS if field != "skills"},
            skills=[s for s in (payload.get("skills") or []) if isinstance(s, str)],
        )
        achievement.title = achievement.title.strip()
        db.add(achievement)
        db.flush()
        return achievement.to_dict()


def update_achievement(achievement_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        achievement = db.get(Achievement, achievement_id)
        if achievement is None:
            raise PrepError("Achievement not found.")
        for field in _ACHIEVEMENT_FIELDS:
            if field in patch:
                setattr(achievement, field, patch[field])
        db.flush()
        return achievement.to_dict()


def delete_achievement(achievement_id: int) -> None:
    with session_scope() as db:
        achievement = db.get(Achievement, achievement_id)
        if achievement is not None:
            db.delete(achievement)
