"""Saved searches, the local scheduler, and the daily job digest.

A background asyncio task (started from the FastAPI lifespan) wakes every 15
minutes and runs any enabled saved search whose interval has elapsed - a local
scheduler rather than a cloud cron, because the data should stay on this
machine. Results are deduplicated against everything already seen (digest
items AND tracked applications) using the same normalized key as the tracker,
so a vacancy never appears twice. New finds land in the digest for review.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from app.db.database import session_scope
from app.db.models import Application, DigestItem, SavedSearch, now
from app.services import profile_service
from app.services.tracker_service import create_application, dedup_key_for

logger = logging.getLogger(__name__)

_TICK_SECONDS = 15 * 60
_scheduler_task: asyncio.Task | None = None


class SearchError(ValueError):
    pass


# --- Saved search CRUD --------------------------------------------------------


def list_searches() -> list[dict[str, Any]]:
    with session_scope() as db:
        searches = db.query(SavedSearch).order_by(SavedSearch.created_at).all()
        return [search.to_dict() for search in searches]


def create_search(payload: dict[str, Any]) -> dict[str, Any]:
    role = (payload.get("role") or "").strip()
    if not role:
        raise SearchError("The saved search needs a role.")
    with session_scope() as db:
        search = SavedSearch(
            name=(payload.get("name") or "").strip()
            or f"{role}" + (f" in {payload.get('location')}" if payload.get("location") else ""),
            role=role,
            location=(payload.get("location") or "").strip() or None,
            experience=(payload.get("experience") or "").strip() or None,
            interval_hours=int(payload.get("interval_hours") or 24),
            enabled=bool(payload.get("enabled", True)),
        )
        db.add(search)
        db.flush()
        return search.to_dict()


def update_search(search_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        search = db.get(SavedSearch, search_id)
        if search is None:
            raise SearchError("Saved search not found.")
        for field in ("name", "role", "location", "experience"):
            if field in patch:
                setattr(search, field, (patch[field] or "").strip() or None)
        if not search.role:
            raise SearchError("The saved search needs a role.")
        if "interval_hours" in patch:
            search.interval_hours = max(1, int(patch["interval_hours"]))
        if "enabled" in patch:
            search.enabled = bool(patch["enabled"])
        db.flush()
        return search.to_dict()


def delete_search(search_id: int) -> None:
    with session_scope() as db:
        db.query(DigestItem).filter(DigestItem.search_id == search_id).update(
            {DigestItem.search_id: None}
        )
        search = db.get(SavedSearch, search_id)
        if search is not None:
            db.delete(search)


# --- Digest --------------------------------------------------------------------


def list_digest(new_only: bool = True) -> list[dict[str, Any]]:
    with session_scope() as db:
        query = db.query(DigestItem)
        if new_only:
            query = query.filter(DigestItem.reviewed.is_(False))
        items = query.order_by(DigestItem.found_at.desc()).limit(100).all()
        return [item.to_dict() for item in items]


def review_digest_item(item_id: int | None = None) -> int:
    """Mark one item (or all, when item_id is None) as reviewed."""
    with session_scope() as db:
        query = db.query(DigestItem).filter(DigestItem.reviewed.is_(False))
        if item_id is not None:
            query = query.filter(DigestItem.id == item_id)
        return query.update({DigestItem.reviewed: True})


def save_digest_item(item_id: int) -> dict[str, Any]:
    """Promote a digest find into the application tracker (status: saved)."""
    with session_scope() as db:
        item = db.get(DigestItem, item_id)
        if item is None:
            raise SearchError("Digest item not found.")
        item.reviewed = True
        job = item.to_dict()
    application, _created = create_application(job, status="saved")
    return application


# --- Running searches -----------------------------------------------------------


def _fetch_jobs(role: str, location: str | None) -> list[dict[str, Any]]:
    """Live results via SerpAPI when configured; otherwise the sample catalog
    (deterministic, also used by tests)."""
    from app.services import agent_service

    postings = agent_service._search_serpapi(role, location)
    if postings:
        return [agent_service._posting_to_memory(posting) for posting in postings]

    normalized_role = agent_service._normalize_text(role)
    normalized_location = agent_service._normalize_text(location or "")
    filtered = agent_service._filter_catalog(
        agent_service.JOB_CATALOG or agent_service.SAMPLE_JOBS, normalized_role, normalized_location
    )
    return [agent_service._posting_to_memory(posting) for posting in filtered]


def run_search(search_id: int) -> dict[str, Any]:
    """Run one saved search now; store unseen results as digest items."""
    with session_scope() as db:
        search = db.get(SavedSearch, search_id)
        if search is None:
            raise SearchError("Saved search not found.")
        role, location = search.role, search.location

    jobs = _fetch_jobs(role, location)
    skills = profile_service.profile_skills()
    new_items = 0

    with session_scope() as db:
        for job in jobs:
            key = dedup_key_for(
                job.get("company"), job.get("title"), job.get("location"),
                job.get("link") or job.get("url"),
            )
            seen = db.query(DigestItem).filter(DigestItem.dedup_key == key).first()
            tracked = db.query(Application).filter(Application.dedup_key == key).first()
            if seen is not None or tracked is not None:
                continue
            match = job.get("match")
            if match is None and skills:
                from app.services.agent_service import _job_to_posting, _match_score

                match = _match_score(_job_to_posting(job), role, location, skills)
            db.add(
                DigestItem(
                    search_id=search_id,
                    dedup_key=key,
                    title=(job.get("title") or "Untitled role")[:200],
                    company=(job.get("company") or None),
                    location=(job.get("location") or None),
                    summary=job.get("summary"),
                    link=job.get("link") or job.get("url"),
                    salary=job.get("salary"),
                    match=match if isinstance(match, int) else None,
                )
            )
            new_items += 1
        search = db.get(SavedSearch, search_id)
        search.last_run_at = now()

    return {"search_id": search_id, "checked": len(jobs), "new_items": new_items}


async def run_due_searches() -> list[dict[str, Any]]:
    """Run every enabled search whose interval has elapsed."""
    due_ids: list[int] = []
    with session_scope() as db:
        for search in db.query(SavedSearch).filter(SavedSearch.enabled.is_(True)).all():
            if search.last_run_at is None or search.last_run_at + timedelta(
                hours=search.interval_hours
            ) <= now():
                due_ids.append(search.id)

    results = []
    for search_id in due_ids:
        # SerpAPI is a blocking HTTP call; keep the event loop free.
        results.append(await asyncio.to_thread(run_search, search_id))
    return results


async def _scheduler_loop() -> None:
    logger.info("Job-search scheduler started (tick every %ss).", _TICK_SECONDS)
    while True:
        try:
            ran = await run_due_searches()
            if ran:
                logger.info("Scheduler ran %d saved search(es): %s", len(ran), ran)
        except Exception:
            logger.warning("Scheduled search run failed; will retry next tick.", exc_info=True)
        await asyncio.sleep(_TICK_SECONDS)


def start_scheduler() -> None:
    """Must be called from a running event loop (the FastAPI lifespan)."""
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_scheduler_loop())


def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is not None:
        _scheduler_task.cancel()
        _scheduler_task = None
