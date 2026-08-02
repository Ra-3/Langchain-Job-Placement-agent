"""Live company research for company-targeted job searches.

Fetches internet findings about the target company via a SerpAPI Google web
search, then distills them with the LangChain company-intel chain into a short
brief, sharper search keywords, tailoring tips, and clarifying questions the
chat UI shows as tappable options.

Results are cached in the session context so each company is researched at
most once per session. Everything here is fail-soft: with no SerpAPI key or
no reachable LLM the search simply proceeds without intel.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from app.clients.langchain_client import (
    research_company_intel_with_langchain,
    suggest_company_name_with_langchain,
)
from app.core.config import settings
from app.core.observability import annotate_current_span, trace_workflow
from app.services import knowledge_service

logger = logging.getLogger(__name__)

_MAX_SNIPPETS = 8
_MAX_PAGES = 3
# Job boards and aggregators block scraping or add noise; research fetches
# only pages the company controls (or neutral references).
_SKIP_PAGE_HOSTS = (
    "linkedin.com", "glassdoor.", "indeed.", "naukri.com", "ambitionbox.com",
    "google.com", "youtube.com", "facebook.com", "instagram.com", "x.com",
    "twitter.com",
)


def normalize_company(company: str | None) -> str:
    return " ".join((company or "").split()).lower()


@trace_workflow("serpapi-company-findings", as_type="tool")
def fetch_company_findings(company: str, role: str | None = None) -> list[str]:
    """Top web-search snippets about the company's hiring and tech stack."""
    if not settings.serpapi_api_key:
        return []

    try:
        import requests
    except Exception:
        return []

    query = f"{company} {role or ''} jobs hiring tech stack interview process".strip()
    try:
        response = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google",
                "q": query,
                "num": 10,
                "api_key": settings.serpapi_api_key,
            },
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        logger.warning("Company findings search failed for %s", company, exc_info=True)
        annotate_current_span(level="ERROR", status_message="SerpAPI web search failed")
        return []

    snippets: list[str] = []
    answer_box = payload.get("answer_box") or {}
    if isinstance(answer_box.get("snippet"), str):
        snippets.append(answer_box["snippet"])
    for item in payload.get("organic_results") or []:
        snippet = item.get("snippet")
        if not snippet:
            continue
        title = item.get("title") or ""
        snippets.append(f"{title}: {snippet}" if title else snippet)
        if len(snippets) >= _MAX_SNIPPETS:
            break

    annotate_current_span(metadata={"query": query, "findings": len(snippets)})
    return snippets


@trace_workflow("serpapi-company-lookup", as_type="tool")
def fetch_company_candidates(query: str) -> list[str]:
    """Web-search evidence for resolving a typed company name: the knowledge
    graph entry (when Google recognises the company) plus top result titles."""
    if not settings.serpapi_api_key:
        return []

    try:
        import requests
    except Exception:
        return []

    try:
        response = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google",
                "q": f"{query} company",
                "num": 6,
                "api_key": settings.serpapi_api_key,
            },
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        logger.warning("Company lookup search failed for %s", query, exc_info=True)
        annotate_current_span(level="ERROR", status_message="SerpAPI company lookup failed")
        return []

    candidates: list[str] = []
    graph = payload.get("knowledge_graph") or {}
    if graph.get("title"):
        graph_type = graph.get("type") or "organization"
        candidates.append(f"Knowledge graph: {graph['title']} ({graph_type})")
        if graph.get("description"):
            candidates.append(str(graph["description"]))
    for item in (payload.get("organic_results") or [])[:5]:
        title = item.get("title")
        if title:
            candidates.append(str(title))

    annotate_current_span(metadata={"query": query, "candidates": len(candidates)})
    return candidates


async def suggest_company(query: str, role: str | None = None) -> dict[str, Any]:
    """Best-suited official company name for what the user typed. Fail-soft:
    the typed text is always a valid answer, so a missing SerpAPI key or an
    unreachable LLM just returns the input with low confidence."""
    typed = " ".join((query or "").split())
    fallback = {
        "input": typed,
        "name": typed,
        "reason": "",
        "confidence": "low",
        "alternatives": [],
        "grounded": False,
    }
    if not typed:
        return fallback

    findings = await asyncio.to_thread(fetch_company_candidates, typed)
    suggestion = await suggest_company_name_with_langchain(typed, role, findings)
    if not suggestion or not (suggestion.get("name") or "").strip():
        return fallback

    return {
        "input": typed,
        "name": suggestion["name"].strip(),
        "reason": suggestion.get("reason") or "",
        "confidence": suggestion.get("confidence") or "low",
        "alternatives": [
            alternative
            for alternative in suggestion.get("alternatives") or []
            if isinstance(alternative, str) and alternative.strip()
        ][:3],
        "grounded": bool(findings),
    }


@trace_workflow("fetch-company-pages", as_type="tool")
def fetch_company_pages(company: str, role: str | None = None) -> list[dict[str, str]]:
    """Fetch real pages about the company (its own about/careers pages and
    neutral references) so the brief is grounded in more than SERP snippets."""
    if not settings.serpapi_api_key:
        return []

    try:
        import requests
    except Exception:
        return []

    try:
        response = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google",
                "q": f"{company} company about careers",
                "num": 10,
                "api_key": settings.serpapi_api_key,
            },
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        logger.warning("Company page search failed for %s", company, exc_info=True)
        return []

    pages: list[dict[str, str]] = []
    seen_hosts: set[str] = set()
    for item in payload.get("organic_results") or []:
        url = item.get("link") or ""
        host = url.split("/")[2].lower().removeprefix("www.") if url.count("/") >= 2 else ""
        if not url or not host or any(skip in host for skip in _SKIP_PAGE_HOSTS):
            continue
        if host in seen_hosts:
            continue
        text = knowledge_service.fetch_page_text(url)
        if len(text) < 400:
            continue
        seen_hosts.add(host)
        pages.append({"url": url, "title": item.get("title") or host, "text": text})
        if len(pages) >= _MAX_PAGES:
            break

    annotate_current_span(metadata={"company": company, "pages": len(pages)})
    return pages


async def get_company_intel(
    context: dict[str, Any], company: str, role: str | None = None
) -> Optional[dict[str, Any]]:
    """Company intel with three layers of grounding and caching:

    1. Session cache (fastest, per conversation).
    2. Persistent brief in the pgvector store with a TTL - research is reused
       across sessions and users instead of re-burning API quota.
    3. Fresh research: SERP snippets + the company's real pages, ingested into
       the knowledge store, retrieved per-topic, and distilled by the LLM.
    """
    key = normalize_company(company)
    if not key:
        return None

    cache = context.setdefault("company_intel", {})
    if key in cache:
        return cache[key]

    stored = knowledge_service.get_brief(key)
    if stored:
        cache[key] = stored
        return stored

    # Blocking HTTP calls: run in worker threads so the event loop stays free.
    findings = await asyncio.to_thread(fetch_company_findings, company, role)
    pages = await asyncio.to_thread(fetch_company_pages, company, role)

    sources: list[str] = []
    if pages:
        sources = [page["url"] for page in pages]
        await asyncio.to_thread(knowledge_service.ingest_pages, key, pages)
        # Retrieval-grounded distillation: pull the most relevant chunks from
        # the freshly ingested pages, tagged with their source URL.
        retrieved = await asyncio.to_thread(
            knowledge_service.retrieve,
            key,
            f"what {company} does, products, customers, values, culture, hiring for {role or 'this role'}",
            6,
        )
        findings = list(findings) + [
            f"[from {hit['source_url']}] {hit['chunk'][:500]}" for hit in retrieved
        ]

    intel = await research_company_intel_with_langchain(company, role, findings)
    if intel is None:
        return None

    intel["company"] = company
    intel["grounded"] = bool(findings)
    intel["sources"] = sources
    cache[key] = intel
    knowledge_service.store_brief(key, intel)
    return intel
