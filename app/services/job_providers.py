"""Optional external job-portal providers beyond SerpAPI Google Jobs.

Portal reality check: LinkedIn and Naukri do not offer public job-search
APIs (LinkedIn's is partner-gated, Naukri has none), so portal coverage comes
from aggregators:

- SerpAPI Google Jobs (agent_service._search_serpapi) already indexes
  postings FROM LinkedIn, Naukri, Indeed, Glassdoor and more; each result's
  ``via`` field names the portal and is surfaced as ``JobPosting.source``.
- JSearch (RapidAPI) aggregates LinkedIn, Indeed, Glassdoor, and
  ZipRecruiter postings. Enable with ``JSEARCH_API_KEY``.
- Adzuna has a genuinely public API with Indian listings. Enable with
  ``ADZUNA_APP_ID`` + ``ADZUNA_APP_KEY``.

Every provider fails soft: a missing key, timeout, or API error returns []
so the search continues with whatever providers remain. All calls are
blocking HTTP and are expected to run inside ``asyncio.to_thread``.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.core.observability import annotate_current_span, trace_workflow

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 8
_MAX_RESULTS_PER_PROVIDER = 10
_SUMMARY_CHARS = 400


def extra_providers_configured() -> bool:
    return bool(settings.jsearch_api_key or (settings.adzuna_app_id and settings.adzuna_app_key))


def _clip(text: Any) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = " ".join(text.split())
    return cleaned[: _SUMMARY_CHARS - 3] + "..." if len(cleaned) > _SUMMARY_CHARS else cleaned


@trace_workflow("jsearch-jobs", as_type="tool")
def search_jsearch(role: str, location: str | None) -> list[dict[str, Any]]:
    """JSearch (RapidAPI) - aggregates LinkedIn/Indeed/Glassdoor postings."""
    if not settings.jsearch_api_key:
        return []
    try:
        import requests

        query = f"{role} in {location}" if location else role
        response = requests.get(
            # search-v2 is the current endpoint; the original /search returns
            # 404 on new subscriptions.
            "https://jsearch.p.rapidapi.com/search-v2",
            params={"query": query, "num_pages": 1, "country": "in"},
            headers={
                "X-RapidAPI-Key": settings.jsearch_api_key,
                "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
            },
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json().get("data") or []
        # v2 wraps the list as {"cursor": ..., "jobs": [...]}; the old shape
        # was a bare list. Accept both.
        results = payload.get("jobs") or [] if isinstance(payload, dict) else payload
    except Exception:
        logger.warning("JSearch lookup failed; continuing without it.", exc_info=True)
        annotate_current_span(level="WARNING", status_message="JSearch request failed")
        return []

    jobs: list[dict[str, Any]] = []
    for item in results[:_MAX_RESULTS_PER_PROVIDER]:
        if not isinstance(item, dict) or not item.get("job_title"):
            continue
        description = item.get("job_description")
        city = item.get("job_city") or item.get("job_location")
        country = item.get("job_country")
        salary = None
        if item.get("job_min_salary") and item.get("job_max_salary"):
            salary = f"{item['job_min_salary']}-{item['job_max_salary']} {item.get('job_salary_currency') or ''}".strip()
        jobs.append(
            {
                "title": item.get("job_title"),
                "company": item.get("employer_name"),
                "location": ", ".join(part for part in (city, country) if part) or None,
                "summary": _clip(description),
                "description": description,
                "requirements": (item.get("job_highlights") or {}).get("Qualifications") or [],
                "salary": salary,
                "link": item.get("job_apply_link"),
                # The originating portal (e.g. "LinkedIn") - JSearch is the
                # aggregator, the publisher is what the user cares about.
                "source": item.get("job_publisher") or "JSearch",
            }
        )
    annotate_current_span(metadata={"results": len(jobs)})
    return jobs


@trace_workflow("adzuna-jobs", as_type="tool")
def search_adzuna(role: str, location: str | None) -> list[dict[str, Any]]:
    """Adzuna public jobs API (India endpoint)."""
    if not (settings.adzuna_app_id and settings.adzuna_app_key):
        return []
    try:
        import requests

        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "what": role,
            "results_per_page": _MAX_RESULTS_PER_PROVIDER,
            "content-type": "application/json",
        }
        if location and location.strip().lower() not in ("remote", "anywhere"):
            params["where"] = location
        response = requests.get(
            "https://api.adzuna.com/v1/api/jobs/in/search/1",
            params=params,
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        results = response.json().get("results") or []
    except Exception:
        logger.warning("Adzuna lookup failed; continuing without it.", exc_info=True)
        annotate_current_span(level="WARNING", status_message="Adzuna request failed")
        return []

    jobs: list[dict[str, Any]] = []
    for item in results[:_MAX_RESULTS_PER_PROVIDER]:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        description = item.get("description")
        salary = None
        if item.get("salary_min") and item.get("salary_max"):
            salary = f"{int(item['salary_min'])}-{int(item['salary_max'])} INR"
        jobs.append(
            {
                "title": item.get("title"),
                "company": (item.get("company") or {}).get("display_name"),
                "location": (item.get("location") or {}).get("display_name"),
                "summary": _clip(description),
                "description": description,
                "requirements": [],
                "salary": salary,
                "link": item.get("redirect_url"),
                "source": "Adzuna",
            }
        )
    annotate_current_span(metadata={"results": len(jobs)})
    return jobs


def extra_provider_jobs(role: str, location: str | None) -> list[dict[str, Any]]:
    """All configured extra portals, in order. Runs in a worker thread."""
    return search_jsearch(role, location) + search_adzuna(role, location)
