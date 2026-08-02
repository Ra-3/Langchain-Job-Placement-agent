"""API routes for the personal job-search features: profile, resume versions,
application tracker + workspaces, saved searches + digest, reminders,
achievements, and privacy controls.

Services raise ValueError subclasses for user-facing problems; the ``_guard``
helper maps those to 404/400 so route bodies stay declarative."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.auth import require_auth
from app.services import (
    prep_service,
    privacy_service,
    profile_service,
    resume_service,
    search_scheduler,
    tracker_service,
)

personal_router = APIRouter(tags=["personal"])


def _guard(error: ValueError) -> HTTPException:
    message = str(error)
    status = 404 if "not found" in message.lower() else 400
    return HTTPException(status_code=status, detail=message)


# --- Request bodies -----------------------------------------------------------


class ProfilePatch(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    headline: Optional[str] = None
    preferred_roles: Optional[List[str]] = None
    preferred_locations: Optional[List[str]] = None
    skills: Optional[List[str]] = None
    experience: Optional[str] = None
    expected_salary: Optional[str] = None
    notice_period: Optional[str] = None
    remote_preference: Optional[str] = None
    links: Optional[Dict[str, str]] = None


class MasterResumeBody(BaseModel):
    content: str
    name: str = "Master resume"


class ResumeVersionBody(BaseModel):
    name: str
    content: str
    notes: Optional[str] = None
    application_id: Optional[int] = None


class ResumeVersionPatch(BaseModel):
    name: Optional[str] = None
    content: Optional[str] = None
    notes: Optional[str] = None


class TailorBody(BaseModel):
    application_id: Optional[int] = None
    job: Optional[Dict[str, Any]] = None
    base_version_id: Optional[int] = None
    resume_text: Optional[str] = None  # tailor this text directly (chat session resume)
    style: Optional[str] = None  # who to appeal to: ats | human | networking
    achievement_ids: List[int] = Field(default_factory=list)


class ApplicationCreate(BaseModel):
    job: Dict[str, Any]
    status: str = "saved"
    session_id: Optional[str] = Field(
        None, description="Use this session's resume for the initial match evidence"
    )


class ApplicationPatch(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    source_url: Optional[str] = None
    salary: Optional[str] = None
    recruiter_name: Optional[str] = None
    recruiter_contact: Optional[str] = None
    notes: Optional[str] = None
    cover_letter: Optional[str] = None
    followup_email: Optional[str] = None
    company_research: Optional[str] = None
    resume_version_id: Optional[int] = None
    applied_at: Optional[str] = None


class GenerateBody(BaseModel):
    kind: str
    tone: Optional[str] = None


class SavedSearchBody(BaseModel):
    name: Optional[str] = None
    role: str
    location: Optional[str] = None
    experience: Optional[str] = None
    interval_hours: int = 24
    enabled: bool = True


class SavedSearchPatch(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    location: Optional[str] = None
    experience: Optional[str] = None
    interval_hours: Optional[int] = None
    enabled: Optional[bool] = None


class ReminderBody(BaseModel):
    message: str
    due_at: Optional[str] = None
    in_days: Optional[float] = None
    application_id: Optional[int] = None


class ReminderPatch(BaseModel):
    message: Optional[str] = None
    due_at: Optional[str] = None
    done: Optional[bool] = None


class AchievementBody(BaseModel):
    title: str
    situation: Optional[str] = None
    task: Optional[str] = None
    action: Optional[str] = None
    result: Optional[str] = None
    metrics: Optional[str] = None
    skills: List[str] = []


class AchievementPatch(BaseModel):
    title: Optional[str] = None
    situation: Optional[str] = None
    task: Optional[str] = None
    action: Optional[str] = None
    result: Optional[str] = None
    metrics: Optional[str] = None
    skills: Optional[List[str]] = None


class PrivacyPatch(BaseModel):
    mask_pii: Optional[bool] = None
    confirm_external_actions: Optional[bool] = None


# --- Profile -------------------------------------------------------------------


@personal_router.get("/profile")
async def get_profile(_claims: dict = Depends(require_auth)):
    return {"profile": profile_service.get_profile()}


@personal_router.put("/profile")
async def put_profile(body: ProfilePatch, _claims: dict = Depends(require_auth)):
    patch = body.model_dump(exclude_none=True)
    return {"profile": profile_service.update_profile(patch)}


# --- Resume versions -------------------------------------------------------------


@personal_router.get("/resumes")
async def list_resumes(_claims: dict = Depends(require_auth)):
    master = resume_service.get_master()
    return {
        "versions": resume_service.list_versions(),
        "master": master,
        "readiness": resume_service.audit_resume_readiness(
            master.get("content") if master else None
        ),
    }


@personal_router.put("/resumes/master")
async def put_master(body: MasterResumeBody, _claims: dict = Depends(require_auth)):
    try:
        return {"master": resume_service.set_master(body.content, body.name)}
    except ValueError as error:
        raise _guard(error)


@personal_router.post("/resumes")
async def create_resume(body: ResumeVersionBody, _claims: dict = Depends(require_auth)):
    try:
        return {
            "version": resume_service.create_version(
                body.name, body.content, body.notes, body.application_id
            )
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.post("/resumes/tailor")
async def tailor_resume(body: TailorBody, _claims: dict = Depends(require_auth)):
    job = body.job or {}
    if body.application_id is not None:
        try:
            application = tracker_service.get_application(body.application_id)
        except ValueError as error:
            raise _guard(error)
        job = {
            "title": application["title"],
            "company": application["company"],
            "job_description": application["job_description"],
            "requirements": application["requirements"],
            "link": application["source_url"],
        }
    if not job:
        raise HTTPException(status_code=400, detail="Provide an application_id or a job payload.")
    try:
        proposal = await resume_service.propose_tailored_resume(
            job,
            body.base_version_id,
            resume_text=body.resume_text,
            style=body.style,
            achievement_ids=body.achievement_ids,
        )
    except ValueError as error:
        raise _guard(error)
    return proposal


@personal_router.get("/resumes/{version_id}")
async def get_resume(version_id: int, _claims: dict = Depends(require_auth)):
    try:
        return {"version": resume_service.get_version(version_id)}
    except ValueError as error:
        raise _guard(error)


@personal_router.patch("/resumes/{version_id}")
async def patch_resume(
    version_id: int, body: ResumeVersionPatch, _claims: dict = Depends(require_auth)
):
    try:
        return {
            "version": resume_service.update_version(
                version_id, body.model_dump(exclude_unset=True)
            )
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.delete("/resumes/{version_id}")
async def delete_resume(version_id: int, _claims: dict = Depends(require_auth)):
    try:
        resume_service.delete_version(version_id)
    except ValueError as error:
        raise _guard(error)
    return {"status": "deleted"}


# --- Application tracker ---------------------------------------------------------


@personal_router.get("/applications/board")
async def application_board(_claims: dict = Depends(require_auth)):
    return {"board": tracker_service.board(), "statuses": tracker_service.APPLICATION_STATUSES}


@personal_router.get("/applications/stale")
async def stale_applications(days: int = 7, _claims: dict = Depends(require_auth)):
    return {"applications": tracker_service.stale_applications(days)}


@personal_router.get("/applications")
async def list_applications(status: Optional[str] = None, _claims: dict = Depends(require_auth)):
    return {"applications": tracker_service.list_applications(status)}


@personal_router.post("/applications")
async def create_application(body: ApplicationCreate, _claims: dict = Depends(require_auth)):
    resume_text = None
    if body.session_id:
        from app.services.agent_service import SESSION_MEMORY

        resume_text = SESSION_MEMORY.get(body.session_id).get("resume_text")
    try:
        application, created = tracker_service.create_application(
            body.job, body.status, resume_text
        )
    except ValueError as error:
        raise _guard(error)
    return {"application": application, "created": created}


@personal_router.get("/applications/{application_id}")
async def get_application(application_id: int, _claims: dict = Depends(require_auth)):
    try:
        return {"application": tracker_service.get_application(application_id)}
    except ValueError as error:
        raise _guard(error)


@personal_router.patch("/applications/{application_id}")
async def patch_application(
    application_id: int, body: ApplicationPatch, _claims: dict = Depends(require_auth)
):
    try:
        return {
            "application": tracker_service.update_application(
                application_id, body.model_dump(exclude_unset=True)
            )
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.delete("/applications/{application_id}")
async def delete_application(application_id: int, _claims: dict = Depends(require_auth)):
    tracker_service.delete_application(application_id)
    return {"status": "deleted"}


@personal_router.post("/applications/{application_id}/generate")
async def generate_workspace_asset(
    application_id: int, body: GenerateBody, _claims: dict = Depends(require_auth)
):
    try:
        return await tracker_service.generate_asset(application_id, body.kind, body.tone)
    except ValueError as error:
        raise _guard(error)


# --- Saved searches + digest -----------------------------------------------------


@personal_router.get("/searches")
async def list_searches(_claims: dict = Depends(require_auth)):
    return {"searches": search_scheduler.list_searches()}


@personal_router.post("/searches")
async def create_search(body: SavedSearchBody, _claims: dict = Depends(require_auth)):
    try:
        return {"search": search_scheduler.create_search(body.model_dump())}
    except ValueError as error:
        raise _guard(error)


@personal_router.patch("/searches/{search_id}")
async def patch_search(
    search_id: int, body: SavedSearchPatch, _claims: dict = Depends(require_auth)
):
    try:
        return {
            "search": search_scheduler.update_search(search_id, body.model_dump(exclude_unset=True))
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.delete("/searches/{search_id}")
async def delete_search(search_id: int, _claims: dict = Depends(require_auth)):
    search_scheduler.delete_search(search_id)
    return {"status": "deleted"}


@personal_router.post("/searches/{search_id}/run")
async def run_search(search_id: int, _claims: dict = Depends(require_auth)):
    import asyncio

    try:
        return await asyncio.to_thread(search_scheduler.run_search, search_id)
    except ValueError as error:
        raise _guard(error)


@personal_router.get("/digest")
async def get_digest(new_only: bool = True, _claims: dict = Depends(require_auth)):
    return {"items": search_scheduler.list_digest(new_only)}


@personal_router.post("/digest/review-all")
async def review_all_digest(_claims: dict = Depends(require_auth)):
    return {"reviewed": search_scheduler.review_digest_item(None)}


@personal_router.post("/digest/{item_id}/review")
async def review_digest(item_id: int, _claims: dict = Depends(require_auth)):
    return {"reviewed": search_scheduler.review_digest_item(item_id)}


@personal_router.post("/digest/{item_id}/save")
async def save_digest(item_id: int, _claims: dict = Depends(require_auth)):
    try:
        return {"application": search_scheduler.save_digest_item(item_id)}
    except ValueError as error:
        raise _guard(error)


# --- Reminders --------------------------------------------------------------------


@personal_router.get("/reminders")
async def list_reminders(include_done: bool = False, _claims: dict = Depends(require_auth)):
    return {"reminders": prep_service.list_reminders(include_done)}


@personal_router.post("/reminders")
async def create_reminder(body: ReminderBody, _claims: dict = Depends(require_auth)):
    try:
        return {
            "reminder": prep_service.create_reminder(
                body.message, body.due_at, body.in_days, body.application_id
            )
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.patch("/reminders/{reminder_id}")
async def patch_reminder(
    reminder_id: int, body: ReminderPatch, _claims: dict = Depends(require_auth)
):
    try:
        return {
            "reminder": prep_service.update_reminder(reminder_id, body.model_dump(exclude_unset=True))
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.delete("/reminders/{reminder_id}")
async def delete_reminder(reminder_id: int, _claims: dict = Depends(require_auth)):
    prep_service.delete_reminder(reminder_id)
    return {"status": "deleted"}


@personal_router.get("/reminders/{reminder_id}/ics")
async def reminder_ics(reminder_id: int, _claims: dict = Depends(require_auth)):
    try:
        filename, ics = prep_service.reminder_ics(reminder_id)
    except ValueError as error:
        raise _guard(error)
    return Response(
        content=ics,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Achievement library -------------------------------------------------------------


@personal_router.get("/achievements")
async def list_achievements(_claims: dict = Depends(require_auth)):
    return {"achievements": prep_service.list_achievements()}


@personal_router.post("/achievements")
async def create_achievement(body: AchievementBody, _claims: dict = Depends(require_auth)):
    try:
        return {"achievement": prep_service.create_achievement(body.model_dump())}
    except ValueError as error:
        raise _guard(error)


@personal_router.patch("/achievements/{achievement_id}")
async def patch_achievement(
    achievement_id: int, body: AchievementPatch, _claims: dict = Depends(require_auth)
):
    try:
        return {
            "achievement": prep_service.update_achievement(
                achievement_id, body.model_dump(exclude_unset=True)
            )
        }
    except ValueError as error:
        raise _guard(error)


@personal_router.delete("/achievements/{achievement_id}")
async def delete_achievement(achievement_id: int, _claims: dict = Depends(require_auth)):
    prep_service.delete_achievement(achievement_id)
    return {"status": "deleted"}


# --- Privacy ---------------------------------------------------------------------------


@personal_router.get("/privacy")
async def get_privacy(_claims: dict = Depends(require_auth)):
    return {
        "settings": privacy_service.get_settings(),
        "data": privacy_service.data_summary(),
        "storage": (
            "One local PostgreSQL database with pgvector. Configured AI, search, "
            "and observability providers still receive data required for their requests."
        ),
    }


@personal_router.put("/privacy/settings")
async def put_privacy(body: PrivacyPatch, _claims: dict = Depends(require_auth)):
    return {"settings": privacy_service.update_settings(body.model_dump(exclude_none=True))}


@personal_router.delete("/privacy/data")
async def delete_all_data(_claims: dict = Depends(require_auth)):
    return {"status": "deleted", "removed": privacy_service.wipe_all_data()}
