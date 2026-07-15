from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import BaseMessage, trim_messages
from langchain_core.runnables import RunnableBranch, RunnableLambda

from app.core.config import settings
from app.core.observability import annotate_current_span, trace_workflow
from app.schemas import (
    ChatRequest,
    ChatResponse,
    CompanyIntelRequest,
    CompanyIntelResponse,
    CoverLetterRefineRequest,
    CoverLetterRequest,
    CoverLetterResponse,
    DocumentExtractResponse,
    JobPosting,
    JobSearchRequest,
    JobSearchResponse,
    ResumeAnalysisRequest,
    ResumeAnalysisResponse,
    ResumeUploadResponse,
    TraceMetadata,
)
from app.clients.langchain_client import generate_career_advice_with_langchain
from app.clients.langchain_client import stream_career_advice_with_langchain
from app.clients.langchain_client import generate_resume_insights_with_langchain
from app.clients.langchain_client import generate_cover_letter_with_langchain
from app.clients.langchain_client import refine_cover_letter_with_langchain
from app.clients.langchain_client import infer_chat_intent_with_langchain
from app.clients.langchain_client import plan_job_search_with_langchain
from app.services import company_service, memory_service, privacy_service, profile_service


logger = logging.getLogger(__name__)


class SessionStore:
    """Thread-safe, size-bounded short-term memory, mirrored to the database.

    FastAPI runs sync handlers in a threadpool, so concurrent requests can
    mutate the same session dict; a lock keeps reads/writes consistent. The
    store also evicts the least-recently-used session once MAX_SESSIONS is
    reached so a long-running server does not grow without limit.

    Sessions are persisted via memory_service: a cache miss re-hydrates from
    the database, so a backend restart no longer loses the conversation.
    """

    MAX_SESSIONS = 500

    def __init__(self) -> None:
        self._store: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session_id: str | None) -> dict[str, Any]:
        key = session_id or "default"
        with self._lock:
            context = self._store.get(key)
            if context is None:
                context = memory_service.load_session(key) or {}
                self._store[key] = context
            self._store.move_to_end(key)
            while len(self._store) > self.MAX_SESSIONS:
                self._store.popitem(last=False)
            return context

    def persist(self, session_id: str | None) -> None:
        """Write the session's serializable facts through to the database."""
        key = session_id or "default"
        with self._lock:
            context = self._store.get(key)
            snapshot = dict(context) if context else None
        if snapshot:
            memory_service.save_session(key, snapshot)

    def reset(self, session_id: str | None) -> None:
        key = session_id or "default"
        with self._lock:
            self._store.pop(key, None)
        memory_service.delete_session(key)

    # Dict-style helpers so existing call sites keep working.
    def setdefault(self, session_id: str, default: dict[str, Any]) -> dict[str, Any]:
        return self.get(session_id)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


SESSION_MEMORY = SessionStore()

# Tests may inject data here. Production uses SerpAPI when SERPAPI_API_KEY is set.
JOB_CATALOG: list[dict[str, Any]] = []

# Shown when no live job provider (SerpAPI) is configured, so the UI is never
# empty during a demo. These are clearly labelled sample listings.
SAMPLE_JOBS: list[dict[str, Any]] = [
    {
        "title": "Backend Engineer",
        "company": "Acme Corp",
        "location": "Bangalore",
        "summary": "Build and scale REST APIs. Work with Python, FastAPI, PostgreSQL, and Docker in a cloud-native team.",
        "requirements": ["Python", "FastAPI", "PostgreSQL", "Docker", "REST API"],
        "salary": "18-28 LPA",
        "link": "https://example.com/jobs/acme-backend-engineer",
    },
    {
        "title": "Python Developer",
        "company": "TechNova",
        "location": "Bangalore",
        "summary": "Develop microservices and data pipelines. Exposure to AWS, Docker, and CI/CD pipelines preferred.",
        "requirements": ["Python", "AWS", "Docker", "SQL", "Git"],
        "salary": "15-24 LPA",
        "link": "https://example.com/jobs/technova-python-developer",
    },
    {
        "title": "Data Analyst",
        "company": "InsightWorks",
        "location": "Hyderabad",
        "summary": "Turn raw data into dashboards and insights using SQL, Excel, and Tableau. Strong analytical mindset required.",
        "requirements": ["SQL", "Excel", "Tableau", "Pandas"],
        "salary": "8-14 LPA",
        "link": "https://example.com/jobs/insightworks-data-analyst",
    },
    {
        "title": "Full Stack Developer",
        "company": "Globex",
        "location": "Pune",
        "summary": "Own features end to end across a React frontend and a FastAPI backend. Comfortable with SQL and Git.",
        "requirements": ["Python", "FastAPI", "React", "SQL", "Git"],
        "salary": "12-20 LPA",
        "link": "https://example.com/jobs/globex-full-stack-developer",
    },
    {
        "title": "Machine Learning Engineer",
        "company": "DeepMatrix",
        "location": "Remote",
        "summary": "Design and deploy ML models to production. Python, Docker, and AWS experience expected; LangChain a plus.",
        "requirements": ["Python", "Docker", "AWS", "LangChain"],
        "salary": "20-32 LPA",
        "link": "https://example.com/jobs/deepmatrix-ml-engineer",
    },
    {
        "title": "Junior Software Engineer",
        "company": "BrightApps",
        "location": "Bangalore",
        "summary": "Great first role for early-career developers. Learn Python, SQL, Git, and testing on a supportive team.",
        "requirements": ["Python", "SQL", "Git", "Testing"],
        "salary": "6-10 LPA",
        "link": "https://example.com/jobs/brightapps-junior-software-engineer",
    },
]

KNOWN_SKILLS = [
    "python",
    "fastapi",
    "flask",
    "django",
    "sql",
    "mysql",
    "postgresql",
    "aws",
    "docker",
    "langchain",
    "rest api",
    "git",
    "redis",
    "testing",
    "pandas",
    "excel",
    "tableau",
]

ROLE_GAP_HINTS = {
    "backend": ["fastapi", "docker", "aws", "testing"],
    "data": ["sql", "excel", "tableau", "pandas"],
    "python": ["fastapi", "docker", "aws", "testing"],
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _trace(endpoint: str, route: str, status: str, started_at: float) -> TraceMetadata:
    return TraceMetadata(
        id=f"lf-{uuid.uuid4().hex[:8]}",
        endpoint=endpoint,
        route=route,
        status=status,
        latency_ms=int((time.perf_counter() - started_at) * 1000),
        started_at=_now_iso(),
    )


def _normalize_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def _public_memory(context: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": context.get("role"),
        "city": context.get("city") or context.get("location"),
        "experience": context.get("experience"),
        "target_company": context.get("target_company"),
        "resume_text": context.get("resume_text"),
        "extracted_skills": context.get("extracted_skills", []),
        "jobs_viewed": context.get("jobs_viewed", []),
        "selected_job": context.get("selected_job"),
    }


def _session_history(context: dict[str, Any]) -> InMemoryChatMessageHistory:
    """LangChain chat history for this session, stored alongside the slot
    facts (never serialized into the public memory payload)."""
    history = context.get("chat_history")
    if not isinstance(history, InMemoryChatMessageHistory):
        history = InMemoryChatMessageHistory()
        context["chat_history"] = history
    return history


def _recent_turns(context: dict[str, Any], limit: int = 8) -> list[BaseMessage]:
    """Rolling window of the latest turns for MessagesPlaceholder('history')."""
    messages = _session_history(context).messages
    if not messages:
        return []
    return trim_messages(
        messages,
        max_tokens=limit,
        token_counter=len,
        strategy="last",
        start_on="human",
    )


def _remember_turn(context: dict[str, Any], user_text: str, reply: str) -> None:
    history = _session_history(context)
    history.add_user_message(user_text)
    history.add_ai_message(reply)


def _known_facts(context: dict[str, Any]) -> dict[str, Any]:
    """Compact context for LLM prompts: the distilled facts, never the full
    resume text or job payloads."""
    return {
        "role": context.get("role"),
        "city": context.get("city") or context.get("location"),
        "experience": context.get("experience"),
        "target_company": context.get("target_company"),
        "skills": (context.get("extracted_skills") or [])[:12],
    }


def get_session_memory(session_id: str) -> dict[str, Any]:
    return _public_memory(SESSION_MEMORY.get(session_id))


def reset_session_memory(session_id: str) -> dict[str, Any]:
    """Clear a session's short-term memory (maps to the 'memory resets when the
    session ends' requirement)."""
    SESSION_MEMORY.reset(session_id)
    return _public_memory(SESSION_MEMORY.get(session_id))


def _model_to_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    if isinstance(value, dict):
        return value
    return {}


def _job_to_posting(job: dict[str, Any], index: int = 0) -> JobPosting:
    link = job.get("link") or job.get("url") or job.get("share_link")
    requirements = job.get("requirements") or job.get("detected_extensions") or []
    if isinstance(requirements, dict):
        # detected_extensions mixes text values with boolean flags such as
        # work_from_home: true - render flags as their prettified key.
        requirements = [
            key.replace("_", " ").capitalize() if value is True else str(value)
            for key, value in requirements.items()
            if value
        ]
    if isinstance(requirements, str):
        requirements = [requirements]

    posting = JobPosting(
        id=job.get("id") or f"job-{uuid.uuid5(uuid.NAMESPACE_URL, str(job) + str(index)).hex[:8]}",
        title=job.get("title") or job.get("job_title") or "Untitled role",
        company=job.get("company") or job.get("company_name") or job.get("employer_name"),
        location=job.get("location"),
        summary=job.get("summary") or job.get("description") or job.get("snippet"),
        requirements=requirements[:6],
        match=job.get("match"),
        salary=job.get("salary"),
        link=link,
        url=link,
    )
    return posting


def _match_score(
    job: JobPosting,
    role: str | None,
    location: str | None,
    user_skills: list[str],
) -> int:
    """Deterministic fit score (35-98): role fit in the title/description,
    location fit, and overlap with the skills extracted from the user's resume."""

    haystack = _normalize_text(
        " ".join([job.title or "", job.summary or "", " ".join(job.requirements or [])])
    )
    title = _normalize_text(job.title or "")
    score = 40

    role_tokens = [token for token in _normalize_text(role).split() if len(token) > 2]
    if role_tokens:
        title_hits = sum(token in title for token in role_tokens) / len(role_tokens)
        text_hits = sum(token in haystack for token in role_tokens) / len(role_tokens)
        score += round(20 * title_hits + 5 * text_hits)

    if location and _normalize_text(location) in _normalize_text(job.location or ""):
        score += 5

    skills = [skill for skill in user_skills if isinstance(skill, str) and skill.strip()]
    if skills:
        considered = min(len(skills), 8)
        hits = sum(1 for skill in skills if _normalize_text(skill) in haystack)
        score += round(30 * min(hits, considered) / considered)

    return max(35, min(score, 98))


def _posting_to_memory(job: JobPosting) -> dict[str, Any]:
    data = _model_to_dict(job)
    if data.get("link") and not data.get("url"):
        data["url"] = data["link"]
    if data.get("url") and not data.get("link"):
        data["link"] = data["url"]
    return data


def _normalize_role_value(role: str | None) -> str | None:
    if not role:
        return None

    cleaned = role.strip().lower()
    for prefix in ["find ", "search ", "looking for ", "look for ", "seek ", "need ", "for ", "as "]:
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()

    cleaned = re.sub(
        r"\b(i|me|some|the|a|an|my|your|please|help|find|get|search|want|need|looking|for|to|as)\b",
        "",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -")

    if cleaned in {"", "job", "jobs", "role", "roles", "position", "positions"}:
        return None

    # Reject junk like a single leftover letter ("i") that isn't a real title.
    if len(cleaned) < 2:
        return None

    return cleaned.title()


def _extract_experience(text: str) -> str | None:
    normalized = _normalize_text(text)
    if any(
        word in normalized
        for word in ["fresher", "fresh graduate", "entry level", "entry-level",
                     "no experience", "just graduated", "beginner"]
    ):
        return "Fresher"
    match = re.search(r"\b(\d{1,2})\s*(?:\+?\s*)?(?:years?|yrs?)\b", text, flags=re.I)
    if match:
        return f"{match.group(1)} years"
    return None


def _normalize_experience(value: str | int | None) -> str | None:
    """Return a consistent 'N years' label from an int, a numeric string like
    '4', or an already-formatted string like '3 years' / '2-4 years'."""
    if value is None:
        return None
    if isinstance(value, int):
        return f"{value} years"
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{1,2}", text):
        return f"{text} years"
    return text


def _filter_catalog(
    catalog: list[dict[str, Any]], normalized_role: str, normalized_location: str
) -> list[JobPosting]:
    """Return catalog entries whose title/summary match the role and whose
    location matches (when a location was provided)."""
    matches: list[JobPosting] = []
    for index, job in enumerate(catalog):
        title = _normalize_text(job.get("title"))
        summary = _normalize_text(job.get("summary"))
        location = _normalize_text(job.get("location"))
        role_match = not normalized_role or normalized_role in title or normalized_role in summary
        location_match = not normalized_location or normalized_location in location
        if role_match and location_match:
            matches.append(_job_to_posting(job, index))
    return matches


def _extract_resume_role(text: str) -> str | None:
    """Find a likely target role near the top of a resume."""
    role_pattern = re.compile(r"\b(developer|engineer|analyst|scientist|architect|consultant)\b", flags=re.I)
    for line in text.splitlines()[:15]:
        candidate = line.strip().strip("|-,:;")
        if role_pattern.search(candidate) and 3 <= len(candidate) <= 60 and " with " not in candidate.lower():
            return candidate.title()
    return None


def _extract_resume_location(text: str) -> str | None:
    """Extract a common Indian job-search city from the resume header."""
    cities = (
        "Bengaluru", "Bangalore", "Mumbai", "Pune", "Hyderabad", "Chennai", "Delhi",
        "New Delhi", "Noida", "Gurugram", "Gurgaon", "Kolkata", "Ahmedabad", "Kochi",
        "Coimbatore", "Jaipur", "Chandigarh", "Indore", "Lucknow", "Bhubaneswar",
    )
    header = "\n".join(text.splitlines()[:12])
    match = re.search(rf"\b({'|'.join(map(re.escape, cities))})\b", header, flags=re.I)
    return match.group(1).title() if match else None


async def _infer_chat_intent(text: str, context: dict[str, Any]) -> dict[str, object]:
    parsed = await infer_chat_intent_with_langchain(
        text, _known_facts(context), history=_recent_turns(context)
    )
    if isinstance(parsed, dict):
        intent = parsed.get("intent") or "greeting"
        role = parsed.get("role")
        location = parsed.get("location")
        company = parsed.get("company")
        return {
            "intent": intent,
            "role": role if isinstance(role, str) and role.strip() else None,
            "location": location if isinstance(location, str) and location.strip() else None,
            "company": company.strip() if isinstance(company, str) and company.strip() else None,
            "follow_up": bool(parsed.get("follow_up")),
            "needs_more_context": bool(parsed.get("needs_more_context")),
        }

    normalized_text = _normalize_text(text)
    intent = "greeting"
    if any(keyword in normalized_text for keyword in ["cover", "letter"]):
        intent = "cover_letter"
    elif any(keyword in normalized_text for keyword in ["resume", "analyze", "analysis", "skills", "gap"]):
        intent = "resume_analysis"
    elif any(
        keyword in normalized_text
        for keyword in ["advice", "career", "interview", "salary", "negotiat", "upskill", "certification", "should i learn", "how do i become"]
    ):
        intent = "career_advice"
    elif any(keyword in normalized_text for keyword in ["job", "jobs", "search", "find", "role", "opportunity", "opportunities"]):
        intent = "job_search"

    role = context.get("role")
    location = context.get("city") or context.get("location")

    role_match = re.search(
        r"\b(?:find|search for|looking for|seeking)?\s*([a-z0-9][a-z0-9\s/&+-]{1,50})\s+(?:jobs?|roles?|positions?|opportunities)\b",
        normalized_text,
    )
    if role_match:
        role = role_match.group(1).strip()

    location_match = re.search(r"\b(?:in|at|near|about)\s+([a-z][a-z\s-]{1,40})\b", normalized_text)
    if location_match:
        location = location_match.group(1).strip().title()

    return {
        "intent": intent,
        "role": _normalize_role_value(role),
        "location": location,
        # The keyword fallback cannot reliably tell companies from cities;
        # company targeting needs the LLM router.
        "company": None,
        "follow_up": bool(context.get("role")) and any(keyword in normalized_text for keyword in ["what about", "similar", "other"]),
        "needs_more_context": False,
    }


def _extract_skills(resume_text: str) -> list[str]:
    normalized = _normalize_text(resume_text)
    found = [skill for skill in KNOWN_SKILLS if skill in normalized]
    return sorted(set(found))


def _skill_gaps(extracted_skills: list[str], target_role: str | None, jobs: list[JobPosting]) -> list[str]:
    required: set[str] = set()
    normalized_role = _normalize_text(target_role)
    for key, values in ROLE_GAP_HINTS.items():
        if key in normalized_role:
            required.update(values)

    for job in jobs:
        for requirement in job.requirements:
            requirement_text = _normalize_text(requirement)
            for skill in KNOWN_SKILLS:
                if skill in requirement_text:
                    required.add(skill)

    if not required:
        required.update(["fastapi", "docker", "aws", "testing"])

    return sorted(skill for skill in required if skill not in extracted_skills)


ANALYSIS_TYPE_LABELS = {
    "ats": "ATS scan",
    "keywords": "keyword match",
    "formatting": "experience & formatting check",
    "human": "recruiter-style review",
}

# Deterministic, mode-specific advice for when no LLM provider is reachable.
_ANALYSIS_TYPE_SUGGESTIONS = {
    "ats": [
        "Use standard section headings (Experience, Skills, Education) so ATS parsers find them.",
        "Mirror the exact keywords from the job description - ATS scoring counts literal matches.",
        "Avoid tables, text boxes, and graphics; export a simple single-column PDF.",
    ],
    "keywords": [
        "Work the missing keywords above into real bullet points - never as a hidden keyword list.",
        "Use the posting's exact phrasing for skills you genuinely have (e.g. 'REST API' vs 'web services').",
        "Repeat the highest-value skills in both your summary and your experience bullets.",
    ],
    "formatting": [
        "Keep work history in reverse-chronological order with month + year on every role.",
        "Explain any employment gap longer than three months in one honest line.",
        "Stick to one column, standard fonts, and consistent bullets so software parses it cleanly.",
    ],
    "human": [
        "Lead each role with your strongest, quantified achievement - recruiters skim the first bullet.",
        "Tell one coherent career story: make it clear why each move led to the next.",
        "Cut anything you could not defend in an interview; depth beats breadth for human readers.",
    ],
}


def _fallback_resume_insights(
    resume_text: str,
    target_role: str | None,
    jobs: list[JobPosting],
    analysis_type: str | None = None,
) -> dict[str, Any]:
    extracted = _extract_skills(resume_text)
    gaps = _skill_gaps(extracted, target_role, jobs)
    suggestions = _ANALYSIS_TYPE_SUGGESTIONS.get(
        analysis_type or "",
        [
            "Add measurable impact to your most relevant project bullets.",
            "Name the frameworks, databases, cloud tools, and testing tools used in recent work.",
            "Mirror high-priority job requirements with honest, evidence-backed resume bullets.",
        ],
    )
    return {
        "extracted_skills": extracted,
        "skill_gaps": gaps,
        "improvement_suggestions": suggestions,
    }


def _fallback_cover_letter(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    tone: str | None,
    letter_type: str | None = "application",
) -> str:
    skills = ", ".join(_extract_skills(resume_text)[:5]) or "relevant technical experience"

    if letter_type == "prospecting":
        return (
            "Dear Hiring Team,\n\n"
            f"I am writing to express my strong interest in {company_name}. While I understand you may "
            f"not have an open {job_title} position advertised right now, my background in {skills} is a "
            "close fit for the work your team does, and I would love to be considered for current or "
            "future openings.\n\n"
            "I would welcome a short conversation about where someone with my experience could add value. "
            "Could you point me to the right person to speak with?\n\n"
            "Thank you for your time and consideration.\n\n"
            "Sincerely,\nYour Candidate"
        )

    if letter_type == "networking":
        return (
            "Hello,\n\n"
            f"I hope you are doing well. I am currently exploring {job_title} opportunities and "
            f"{company_name} keeps coming up as a team doing exactly the kind of work I care about. "
            f"My background is in {skills}.\n\n"
            "I am not writing to ask for a job directly - I would really value fifteen minutes of your "
            "perspective on the team and the field, and if you know anyone hiring for roles like this, "
            "an introduction would mean a lot.\n\n"
            "Thank you for any guidance you can share.\n\n"
            "Warm regards,\nYour Candidate"
        )

    return (
        "Dear Hiring Manager,\n\n"
        f"I am excited to apply for the {job_title} role at {company_name}. "
        f"My background in {skills} aligns well with the responsibilities described for this position.\n\n"
        "In my recent work, I have focused on building reliable systems, collaborating clearly with stakeholders, "
        "and turning requirements into practical, maintainable solutions. I would welcome the opportunity to bring "
        f"that same ownership and care to {company_name}.\n\n"
        "Thank you for your time and consideration. I look forward to discussing how my experience can support your team.\n\n"
        "Sincerely,\n"
        "Your Candidate"
    )


@trace_workflow("serpapi-google-jobs", as_type="tool")
def _search_serpapi(role: str, location: str | None, query: str | None = None) -> list[JobPosting]:
    """Live Google Jobs search. When the LangChain search planner produced a
    refined query it is used verbatim; otherwise fall back to the naive
    '<role> jobs in <location>' string."""
    if not settings.serpapi_api_key:
        return []

    try:
        import requests
    except Exception:
        return []

    if not query:
        query = f"{role} jobs"
        if location:
            query = f"{query} in {location}"
    # Google Jobs can return an empty SERP for title-cased queries that work in
    # lowercase (e.g. "Python Backend Developer jobs in Bengaluru").
    query = query.lower()

    payload = None
    # Uncached queries trigger a fresh Google Jobs scrape on SerpAPI's side,
    # which can take well over 10s; retry once before giving up.
    for attempt in range(2):
        try:
            response = requests.get(
                "https://serpapi.com/search.json",
                params={
                    "engine": "google_jobs",
                    "q": query,
                    "api_key": settings.serpapi_api_key,
                },
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            break
        except requests.exceptions.Timeout:
            logger.warning("SerpAPI timed out (attempt %d) for query: %s", attempt + 1, query)
            continue
        except Exception:
            logger.warning("SerpAPI job search failed; returning no results.", exc_info=True)
            annotate_current_span(level="ERROR", status_message="SerpAPI request failed")
            return []

    if payload is None:
        annotate_current_span(level="ERROR", status_message="SerpAPI timed out after retries")
        return []

    results = payload.get("jobs_results") or []
    annotate_current_span(metadata={"query": query, "results": len(results)})
    return [_job_to_posting(job, index) for index, job in enumerate(results[:10])]


def _match_job_from_text(text: str, context: dict[str, Any]) -> dict[str, Any] | None:
    """Find which viewed job the user is referring to by company or title, or by
    a 1-based index ('job 2'). Returns the matching job dict or None."""
    jobs = context.get("jobs_viewed") or []
    if not jobs:
        return None

    normalized = _normalize_text(text)

    index_match = re.search(r"\b(?:job|role|option|number|#)\s*(\d{1,2})\b", normalized)
    if index_match:
        idx = int(index_match.group(1)) - 1
        if 0 <= idx < len(jobs):
            return jobs[idx]

    for job in jobs:
        company = _normalize_text(job.get("company") or "")
        if company and company in normalized:
            return job

    for job in jobs:
        title = _normalize_text(job.get("title") or "")
        if title and title in normalized:
            return job

    return None


def _clean_slot_value(answer: str) -> str | None:
    """Clean a short slot answer like 'in Bangalore' or 'a data analyst' into a
    plain value. Returns None if nothing meaningful remains."""
    cleaned = _normalize_text(answer)
    cleaned = re.sub(
        r"\b(i|am|a|an|the|want|need|looking|for|in|at|near|as|is|my|of|to|please|role|job|jobs|find|get|search|show|give|me|some|us)\b",
        "",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -,.")
    return cleaned.title() if cleaned else None


def _next_missing_slot(context: dict[str, Any]) -> str | None:
    """Which required field to ask for next: role -> location. Experience is
    captured when volunteered but never blocks a search."""
    if not context.get("role"):
        return "role"
    if not (context.get("city") or context.get("location")):
        return "location"
    return None


def _slot_question(slot: str) -> str:
    return {
        "role": "Sure, I can help you find a job! What role or job title are you looking for? (e.g. Data Analyst, Python Developer)",
        "location": "Great. Which city or location should I search in? (or say 'remote')",
        "experience": "Got it. How much experience do you have? You can say a number of years, or 'fresher' if you're just starting out.",
    }.get(slot, "Could you share a bit more detail?")


_GREETING_WORDS = {
    "hi", "hii", "hey", "hello", "yo", "hola", "greetings",
    "good morning", "good afternoon", "good evening",
    "thanks", "thank you", "ty", "thankyou",
}

_CAPABILITIES_LINE = (
    "Here's what I can help with:\n"
    "- Search live job listings (just tell me a role and city)\n"
    "- Analyze your resume and find skill gaps\n"
    "- Write a tailored cover letter for any role\n"
    "- Give career advice (interviews, skills to learn, growth)"
)

_RESUME_FIRST_PROMPT = (
    "Happy to help! The fastest way to get tailored matches is to upload your "
    "resume (PDF or DOCX) in the Resume Gap Analysis panel - I'll pull your "
    "role, city, and skills from it automatically.\n\n"
    "Prefer to type instead? Just tell me the role you're looking for."
)


def _fallback_career_advice(context: dict[str, Any]) -> str:
    """Deterministic advice when every LLM provider is unavailable."""
    role = context.get("role")
    focus = f" for {role} roles" if role else ""
    return (
        f"Here's what reliably moves a job search forward{focus}:\n"
        "- Tailor your resume to each posting: mirror the top 3 skills in the description\n"
        "- Build one small public project that proves your core skill\n"
        "- Practice interview answers out loud - especially 'walk me through a project'\n"
        "- Apply within 48 hours of a posting going live; early applicants get seen\n\n"
        "Upload your resume here and I can point out specific skill gaps too."
    )


def _greeting_or_offtopic_reply(text: str) -> str:
    """Warm, human reply for greetings and a polite scope note for off-topic
    questions (e.g. weather, sports) - instead of one robotic menu for both."""
    normalized = _normalize_text(text)

    if not normalized:
        return f"Hi! {_CAPABILITIES_LINE}"

    # Pure greeting / thanks -> friendly welcome.
    if normalized in _GREETING_WORDS or all(
        word in _GREETING_WORDS for word in normalized.split()
    ):
        return (
            "Hi there! I'm your job placement assistant. "
            f"{_CAPABILITIES_LINE}\n\n"
            "Tip: upload your resume in the Resume Gap Analysis panel and "
            "I'll personalize everything to it. What would you like to start with?"
        )

    # Anything else the router couldn't map -> acknowledge it's out of scope,
    # then steer back to what the agent actually does.
    return (
        "That's a bit outside what I do - I'm focused on your job search, not "
        "general questions like that. But I'd be glad to help with your career!\n\n"
        f"{_CAPABILITIES_LINE}"
    )


@trace_workflow("agent-chat", trace_io=True)
async def handle_chat(request: ChatRequest) -> ChatResponse:
    """Route one chat message, then record the turn in the session's LangChain
    chat history so later prompts see the conversation."""
    response = await _handle_chat(request)
    context = SESSION_MEMORY.get(response.session_id)
    text = (request.message or request.text or "").strip()
    # The career-advice chain records its own turn via RunnableWithMessageHistory.
    if not context.pop("turn_recorded", False) and text and response.reply:
        _remember_turn(context, text, response.reply)
    SESSION_MEMORY.persist(response.session_id)
    return response


async def _prepare_turn(request: ChatRequest) -> tuple[dict[str, Any], ChatResponse | None]:
    """Shared guards, intent inference, and slot-filling for one chat turn.
    Returns the router state plus an early response for turns that never
    reach the router (validation errors, simulated outages)."""
    started_at = time.perf_counter()
    text = request.message or request.text or ""
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)
    state: dict[str, Any] = {
        "text": text,
        "session_id": session_id,
        "context": context,
        "started_at": started_at,
        "intent": "greeting",
        "parsed": {},
        "role": None,
        "location": None,
        "company": None,
        "experience": None,
    }

    if not text.strip():
        status = "error"
        return state, ChatResponse(
            session_id=session_id,
            reply="The message field is required before I can route the request.",
            status=status,
            route="VALIDATION",
            memory=_public_memory(context),
            trace=_trace("/chat", "VALIDATION", status, started_at),
        )

    if "simulate timeout" in _normalize_text(text):
        status = "fallback"
        return state, ChatResponse(
            session_id=session_id,
            reply="Job service is busy right now. Try again shortly, or give me a different role/location.",
            status=status,
            route="JOB_SEARCH",
            memory=_public_memory(context),
            trace=_trace("/chat", "JOB_SEARCH", status, started_at),
        )

    parsed = await _infer_chat_intent(text, context)
    intent = str(parsed.get("intent") or "greeting")
    role = parsed.get("role") or context.get("role")
    location = parsed.get("location") or context.get("city") or context.get("location")
    company = parsed.get("company")
    experience = _extract_experience(text) or context.get("experience")

    # Slot-filling: if we previously asked for a specific field, treat this reply
    # as the answer to that field even if the parser didn't recognise it.
    pending = context.get("pending_slot")
    if pending and intent in ("job_search", "greeting"):
        answer = text.strip()
        if pending == "role" and not role:
            role = _clean_slot_value(answer) or role
        elif pending == "location" and not (parsed.get("location")):
            location = _clean_slot_value(answer) or location
        elif pending == "experience" and not _extract_experience(text):
            experience = _clean_slot_value(answer) or experience
        if role or location or experience:
            intent = "job_search"

    # follow_up only re-enters the search flow when the message isn't a clear
    # request for another route (e.g. "shorten that advice" is not a search).
    if intent == "greeting" and parsed.get("follow_up"):
        intent = "job_search"

    state.update(
        parsed=parsed, intent=intent, role=role, location=location, company=company,
        experience=experience,
    )
    return state, None


async def _job_search_turn(state: dict[str, Any]) -> ChatResponse:
    context = state["context"]
    session_id = state["session_id"]
    started_at = state["started_at"]

    # Persist whatever we now know.
    if state["role"]:
        context["role"] = state["role"]
    if state["location"]:
        context["city"] = state["location"]
        context["location"] = state["location"]
    if state.get("company"):
        context["target_company"] = state["company"]
    if state["experience"]:
        context["experience"] = state["experience"]

    # Ask for the first missing slot, in order: role -> location.
    missing = _next_missing_slot(context)
    if missing:
        context["pending_slot"] = missing
        # First ask of the session: offer the resume shortcut instead of a
        # question round; typed answers still fill the pending slot.
        if not context.get("resume_text") and not context.get("resume_prompt_shown"):
            context["resume_prompt_shown"] = True
            reply = _RESUME_FIRST_PROMPT
        else:
            reply = _slot_question(missing)
        return ChatResponse(
            session_id=session_id,
            reply=reply,
            status="needs_input",
            route="JOB_SEARCH",
            memory=_public_memory(context),
            trace=_trace("/chat", "JOB_SEARCH", "needs_input", started_at),
        )

    # All slots known -> clear the prompt and run the search.
    context.pop("pending_slot", None)
    search_role = str(context.get("role"))
    search_location = str(context.get("city") or "")
    target_company = context.get("target_company")

    # Company-targeted search: research the company first (live internet
    # findings + LLM distillation, cached per session) so the search query,
    # the brief, and the clarifying questions are grounded in what that
    # company is actually hiring for.
    intel = None
    if target_company:
        intel = await company_service.get_company_intel(context, target_company, search_role)

    search_response = await search_jobs(
        JobSearchRequest(
            session_id=session_id,
            role=search_role,
            location=search_location,
            company=target_company,
            experience=context.get("experience"),
        )
    )
    job_count = len(search_response.jobs)
    location_phrase = f" in {search_location}" if search_location else ""
    company_phrase = f" at {target_company}" if target_company else ""
    reply = (
        f"I found {job_count} matching roles for {search_role}{company_phrase}{location_phrase}."
        if job_count
        else (
            f"No matching {search_role} roles found{company_phrase}{location_phrase}. "
            "Want to broaden the location or try a related role?"
        )
    )

    # First search against a company: add the grounded brief and surface the
    # clarifying questions as tappable options in the UI.
    questions: list[dict[str, Any]] = []
    if intel:
        briefed = context.setdefault("company_briefed", [])
        key = company_service.normalize_company(target_company)
        if key not in briefed:
            briefed.append(key)
            if intel.get("summary"):
                reply += f"\n\n{intel['summary']}"
            if intel.get("tailoring_tips"):
                reply += f"\n\nTip for {target_company}: {intel['tailoring_tips'][0]}"
            questions = [
                question
                for question in intel.get("clarifying_questions") or []
                if isinstance(question, dict) and question.get("question")
            ][:3]
            if questions:
                reply += "\n\nA couple of quick questions so I can narrow this down:"

    return ChatResponse(
        session_id=session_id,
        reply=reply,
        status=search_response.status,
        route="JOB_SEARCH",
        jobs=search_response.jobs,
        company=target_company,
        questions=questions,
        memory=search_response.memory,
        trace=_trace("/chat", "JOB_SEARCH", search_response.status, started_at),
    )


async def _resume_analysis_turn(state: dict[str, Any]) -> ChatResponse:
    context = state["context"]
    session_id = state["session_id"]
    resume_response = await analyze_resume(
        ResumeAnalysisRequest(
            session_id=session_id,
            resume_text=state["text"],
            target_role=str(state["role"] or context.get("role") or ""),
        )
    )
    return ChatResponse(
        session_id=session_id,
        reply=resume_response.message or "I extracted your resume skills and prepared recommendations.",
        status=resume_response.status,
        route="RESUME_ANALYSIS",
        analysis={
            "skills": resume_response.extracted_skills,
            "gaps": resume_response.skill_gaps,
            "suggestions": resume_response.improvement_suggestions,
            "comparedJobs": resume_response.compared_jobs,
        },
        memory=resume_response.memory,
        trace=_trace("/chat", "RESUME_ANALYSIS", resume_response.status, state["started_at"]),
    )


async def _cover_letter_turn(state: dict[str, Any]) -> ChatResponse:
    context = state["context"]
    session_id = state["session_id"]
    # Bug 4 fix: let the user name a job in chat ("cover letter for the
    # TechNova role") instead of always defaulting to the first result.
    matched_job = _match_job_from_text(state["text"], context)
    if matched_job is not None:
        context["selected_job"] = matched_job
    cover_response = await generate_cover_letter(CoverLetterRequest(session_id=session_id))
    return ChatResponse(
        session_id=session_id,
        reply=cover_response.message or "Here is your tailored cover letter.",
        status=cover_response.status,
        route="COVER_LETTER",
        letter=cover_response.cover_letter,
        memory=cover_response.memory,
        trace=_trace("/chat", "COVER_LETTER", cover_response.status, state["started_at"]),
    )


async def _career_advice_turn(state: dict[str, Any]) -> ChatResponse:
    context = state["context"]
    text = state["text"]
    advice = await generate_career_advice_with_langchain(
        text,
        _known_facts(context),
        get_history=lambda _session_id: _session_history(context),
    )
    if advice:
        # RunnableWithMessageHistory already stored this turn.
        context["turn_recorded"] = True
        status = "success"
    else:
        advice = _fallback_career_advice(context)
        status = "fallback"
    return ChatResponse(
        session_id=state["session_id"],
        reply=advice,
        status=status,
        route="CAREER_ADVICE",
        memory=_public_memory(context),
        trace=_trace("/chat", "CAREER_ADVICE", status, state["started_at"]),
    )


async def _greeting_turn(state: dict[str, Any]) -> ChatResponse:
    context = state["context"]
    status = "needs_input"
    return ChatResponse(
        session_id=state["session_id"],
        reply=_greeting_or_offtopic_reply(state["text"]),
        status=status,
        route="UNKNOWN",
        memory=_public_memory(context),
        trace=_trace("/chat", "UNKNOWN", status, state["started_at"]),
    )


# Declarative route dispatch: the first matching condition wins, the last
# runnable is the default branch.
_CHAT_ROUTER = RunnableBranch(
    (lambda state: state["intent"] == "job_search", RunnableLambda(_job_search_turn)),
    (lambda state: state["intent"] == "resume_analysis", RunnableLambda(_resume_analysis_turn)),
    (lambda state: state["intent"] == "cover_letter", RunnableLambda(_cover_letter_turn)),
    (lambda state: state["intent"] == "career_advice", RunnableLambda(_career_advice_turn)),
    RunnableLambda(_greeting_turn),
)


async def _handle_chat(request: ChatRequest) -> ChatResponse:
    state, early_response = await _prepare_turn(request)
    if early_response is not None:
        return early_response
    return await _CHAT_ROUTER.ainvoke(state)


async def stream_chat(request: ChatRequest) -> AsyncIterator[dict[str, Any]]:
    """SSE flow for POST /chat/stream: emits meta -> token(s) -> done events.
    Career advice streams real tokens via astream; other routes resolve
    normally and emit their reply as a single token."""

    def _event(name: str, data: dict[str, Any]) -> dict[str, Any]:
        return {"event": name, "data": data}

    state, early_response = await _prepare_turn(request)
    if early_response is not None:
        yield _event("meta", {"route": early_response.route, "session_id": early_response.session_id})
        yield _event("token", {"text": early_response.reply})
        yield _event("done", early_response.model_dump(mode="json"))
        return

    context = state["context"]
    text = state["text"]

    if state["intent"] == "career_advice":
        yield _event("meta", {"route": "CAREER_ADVICE", "session_id": state["session_id"]})
        collected = ""
        try:
            async for token in stream_career_advice_with_langchain(
                text,
                _known_facts(context),
                history=_recent_turns(context),
            ):
                collected += token
                yield _event("token", {"text": token})
        except Exception:
            logger.warning("Career advice stream failed mid-response.", exc_info=True)

        if collected:
            status = "success"
        else:
            collected = _fallback_career_advice(context)
            status = "fallback"
            yield _event("token", {"text": collected})
        # The streaming path bypasses the history wrapper, so record here.
        _remember_turn(context, text, collected)
        SESSION_MEMORY.persist(state["session_id"])
        response = ChatResponse(
            session_id=state["session_id"],
            reply=collected,
            status=status,
            route="CAREER_ADVICE",
            memory=_public_memory(context),
            trace=_trace("/chat/stream", "CAREER_ADVICE", status, state["started_at"]),
        )
        yield _event("done", response.model_dump(mode="json"))
        return

    response = await _CHAT_ROUTER.ainvoke(state)
    if not context.pop("turn_recorded", False) and text.strip() and response.reply:
        _remember_turn(context, text, response.reply)
    SESSION_MEMORY.persist(state["session_id"])
    yield _event("meta", {"route": response.route, "session_id": response.session_id})
    yield _event("token", {"text": response.reply})
    yield _event("done", response.model_dump(mode="json"))


@trace_workflow("job-search", trace_io=True)
async def search_jobs(request: JobSearchRequest) -> JobSearchResponse:
    started_at = time.perf_counter()
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)
    normalized_role = _normalize_text(request.role)
    normalized_location = _normalize_text(request.location or "")
    target_company = request.company

    filtered_jobs = _filter_catalog(JOB_CATALOG, normalized_role, normalized_location)

    # Let the LangChain search planner refine the raw slots into a precise
    # job-board query (seniority, company, phrasing) before hitting the live
    # provider. Fail-soft: with no plan the naive query is used.
    plan: dict[str, Any] | None = None
    query_used: str | None = None
    if not filtered_jobs and settings.serpapi_api_key:
        intel = None
        if target_company:
            intel = (context.get("company_intel") or {}).get(
                company_service.normalize_company(target_company)
            )
        plan = await plan_job_search_with_langchain(
            request.role,
            request.location,
            _normalize_experience(request.experience or request.experience_years),
            context.get("extracted_skills") or [],
            target_company,
            (intel or {}).get("search_keywords"),
        )
        query_used = (plan or {}).get("query") or None

    used_sample_data = False
    if not filtered_jobs:
        # Blocking HTTP call: run in a worker thread so slow SerpAPI scrapes
        # never stall the event loop.
        filtered_jobs = await asyncio.to_thread(
            _search_serpapi, request.role, request.location, query_used
        )
        # Refined query came up empty: retry once with the planner's broader
        # fallback query before giving up.
        alternate = (plan or {}).get("alternate_query")
        if not filtered_jobs and alternate and alternate != query_used:
            query_used = alternate
            filtered_jobs = await asyncio.to_thread(
                _search_serpapi, request.role, request.location, query_used
            )

    # Bug 2 fix: when no live provider is configured and nothing matched, fall
    # back to sample listings so the UI is never empty during a demo.
    if not filtered_jobs and not settings.serpapi_api_key:
        filtered_jobs = _filter_catalog(SAMPLE_JOBS, normalized_role, normalized_location)
        if not filtered_jobs:
            filtered_jobs = [_job_to_posting(job, index) for index, job in enumerate(SAMPLE_JOBS)]
        used_sample_data = bool(filtered_jobs)

    user_skills = list(context.get("extracted_skills") or [])
    # Planner focus keywords sharpen the ranking beyond resume skills alone.
    for keyword in (plan or {}).get("focus_keywords") or []:
        if isinstance(keyword, str) and keyword and keyword not in user_skills:
            user_skills.append(keyword)
    normalized_company = company_service.normalize_company(target_company)
    for job in filtered_jobs:
        if job.match is None:
            job.match = _match_score(job, request.role, request.location, user_skills)
            if normalized_company and normalized_company in _normalize_text(job.company or ""):
                job.match = min(98, job.match + 10)
    if normalized_company:
        # Surface roles at the target company first.
        filtered_jobs.sort(key=lambda job: job.match or 0, reverse=True)

    # Bug 3 fix: the frontend sends experience as a string ("4"); normalize both
    # numeric and numeric-string values to a consistent "N years" label.
    experience = _normalize_experience(request.experience or request.experience_years)

    context["role"] = request.role
    context["city"] = request.location
    context["location"] = request.location
    if target_company:
        context["target_company"] = target_company
    if experience:
        context["experience"] = experience
    context["jobs_viewed"] = [_posting_to_memory(job) for job in filtered_jobs]
    if filtered_jobs:
        context["selected_job"] = _posting_to_memory(filtered_jobs[0])

    status = "success" if filtered_jobs else "no_results"
    company_phrase = f" at {target_company}" if target_company else ""
    if used_sample_data:
        message = (
            f"Showing {len(filtered_jobs)} sample roles for {request.role} "
            "(live job provider not configured)."
        )
    elif filtered_jobs:
        message = f"Found {len(filtered_jobs)} matching roles for {request.role}{company_phrase}."
    else:
        message = "No matching roles found. Try a broader role or a different location."
    SESSION_MEMORY.persist(session_id)
    return JobSearchResponse(
        session_id=session_id,
        query=request.role.title(),
        query_used=query_used,
        jobs=filtered_jobs,
        status=status,
        message=message,
        memory=_public_memory(context),
        trace=_trace("/jobs/search", "JOB_SEARCH", status, started_at),
    )


RESUME_UPLOAD_MAX_BYTES = 5 * 1024 * 1024
RESUME_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


def _extract_pdf_text(data: bytes) -> str:
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx_text(data: bytes) -> str:
    import io

    from docx import Document

    document = Document(io.BytesIO(data))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(part for part in parts if part and part.strip())


def _read_upload_text(filename: str, content: bytes, noun: str = "resume") -> tuple[str | None, str, str]:
    """Shared validation + text extraction for uploaded documents. Returns
    (error_status, message, text); error_status None means success."""
    extension = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if extension == ".doc":
        return (
            "needs_input",
            f"Legacy .doc files are not supported. Save the {noun} as PDF or DOCX and upload again.",
            "",
        )
    if extension not in RESUME_UPLOAD_EXTENSIONS:
        return (
            "needs_input",
            f"Unsupported file type. Upload the {noun} as PDF, DOCX, TXT, or Markdown.",
            "",
        )
    if len(content) > RESUME_UPLOAD_MAX_BYTES:
        return ("error", f"The file is larger than 5 MB. Upload a smaller {noun}.", "")
    if not content:
        return ("error", "The uploaded file is empty.", "")

    try:
        if extension == ".pdf":
            text = _extract_pdf_text(content)
        elif extension == ".docx":
            text = _extract_docx_text(content)
        else:
            text = content.decode("utf-8", errors="replace")
    except Exception:
        logger.warning("Text extraction failed for %s", filename, exc_info=True)
        return (
            "error",
            "Could not read that file. Make sure it is a valid, unencrypted PDF or DOCX.",
            "",
        )

    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    if not text:
        return (
            "needs_input",
            "No text could be extracted. Scanned or image-only PDFs are not supported - export a text-based copy.",
            "",
        )
    return None, "", text


@trace_workflow("document-extract", trace_io=True)
async def extract_document_text(filename: str, content: bytes) -> DocumentExtractResponse:
    """Session-free text extraction for the cover-letter studio's resume and
    job-description uploads: nothing is written to any session memory."""
    started_at = time.perf_counter()
    error_status, message, text = _read_upload_text(filename, content, noun="document")
    status = error_status or "success"
    return DocumentExtractResponse(
        filename=filename,
        text=text,
        characters=len(text),
        status=status,
        message=message or f"Extracted {len(text)} characters from {filename}.",
        trace=_trace("/documents/extract", "DOCUMENT_EXTRACT", status, started_at),
    )


@trace_workflow("resume-upload", trace_io=True)
async def extract_resume_upload(
    session_id: str | None,
    filename: str,
    content: bytes,
    *,
    clear_memory: bool = False,
) -> ResumeUploadResponse:
    started_at = time.perf_counter()
    session_id = session_id or "default"
    context = SESSION_MEMORY.get(session_id)

    def _respond(status: str, message: str, resume_text: str = "") -> ResumeUploadResponse:
        return ResumeUploadResponse(
            session_id=session_id,
            filename=filename,
            resume_text=resume_text,
            characters=len(resume_text),
            status=status,
            message=message,
            memory=_public_memory(context),
            trace=_trace("/resume/upload", "RESUME_UPLOAD", status, started_at),
        )

    extension = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    error_status, message, resume_text = _read_upload_text(filename, content, noun="resume")
    if error_status:
        return _respond(error_status, message)

    # Clear all prior facts and chat history only when the user explicitly
    # requests a fresh context. Do it after extraction succeeds so an invalid
    # or unreadable PDF cannot destroy the current session.
    if extension == ".pdf" and clear_memory:
        SESSION_MEMORY.reset(session_id)
        context = SESSION_MEMORY.get(session_id)

    context["resume_text"] = resume_text
    SESSION_MEMORY.persist(session_id)
    memory_message = "Session memory cleared. " if extension == ".pdf" and clear_memory else ""
    return _respond(
        "success",
        f"{memory_message}Extracted {len(resume_text)} characters from {filename}. Ready for analysis.",
        resume_text=resume_text,
    )


@trace_workflow("resume-analysis", trace_io=True)
async def analyze_resume(request: ResumeAnalysisRequest) -> ResumeAnalysisResponse:
    started_at = time.perf_counter()
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)
    resume_text = request.resume_text or ""

    # Bug 8 fix: validate resume length regardless of whether a target role is
    # set. A short/empty body is never a real resume, even mid-conversation.
    if len(resume_text.strip()) < 40:
        status = "error"
        return ResumeAnalysisResponse(
            session_id=session_id,
            status=status,
            message="That does not look like a full resume yet. Paste the complete resume text.",
            memory=_public_memory(context),
            trace=_trace("/resume/analyze", "RESUME_ANALYSIS", status, started_at),
        )

    jobs = request.jobs or [JobPosting(**job) for job in context.get("jobs_viewed", [])]
    inferred_role = request.target_role or context.get("role") or _extract_resume_role(resume_text)
    inferred_location = context.get("city") or context.get("location") or _extract_resume_location(resume_text)
    inferred_experience = context.get("experience") or _extract_experience(resume_text)
    analysis_type = request.analysis_type if request.analysis_type in ANALYSIS_TYPE_LABELS else None
    # Respect the privacy setting: contact details can be stripped before the
    # resume leaves the machine for an external LLM provider.
    llm_result = await generate_resume_insights_with_langchain(
        privacy_service.mask_for_llm(resume_text), inferred_role, analysis_type
    )
    if not llm_result:
        llm_result = _fallback_resume_insights(resume_text, inferred_role, jobs, analysis_type)

    extracted_skills = llm_result.get("extracted_skills", [])
    skill_gaps = llm_result.get("skill_gaps", [])
    improvement_suggestions = llm_result.get("improvement_suggestions", [])
    extracted_skills = extracted_skills if isinstance(extracted_skills, list) else []
    skill_gaps = skill_gaps if isinstance(skill_gaps, list) else []
    improvement_suggestions = improvement_suggestions if isinstance(improvement_suggestions, list) else []

    context["resume_text"] = resume_text
    context["extracted_skills"] = extracted_skills
    if inferred_role:
        context["role"] = inferred_role
    if inferred_location:
        context["city"] = inferred_location
    if inferred_experience:
        context["experience"] = inferred_experience

    # Feed the permanent profile (merge-only) and persist the session, so the
    # analysis survives restarts and powers the tracker's match evidence.
    profile_service.merge_resume_facts(
        role=inferred_role,
        location=inferred_location,
        experience=inferred_experience,
        skills=extracted_skills,
        resume_text=resume_text,
    )
    SESSION_MEMORY.persist(session_id)

    status = "success" if jobs else "needs_context"
    if analysis_type:
        message = (
            f"I ran a {ANALYSIS_TYPE_LABELS[analysis_type]} on your resume"
            + (" against the jobs you viewed." if jobs else ". Search jobs next for a sharper comparison.")
        )
    else:
        message = (
            "I extracted your resume skills and compared them against viewed jobs."
            if jobs
            else "I extracted your resume skills. Search jobs next so I can compare against real requirements."
        )
    return ResumeAnalysisResponse(
        session_id=session_id,
        extracted_skills=extracted_skills,
        skill_gaps=skill_gaps,
        improvement_suggestions=improvement_suggestions,
        status=status,
        message=message,
        compared_jobs=len(jobs),
        memory=_public_memory(context),
        trace=_trace("/resume/analyze", "RESUME_ANALYSIS", status, started_at),
    )


@trace_workflow("cover-letter-generation", trace_io=True)
async def generate_cover_letter(request: CoverLetterRequest) -> CoverLetterResponse:
    started_at = time.perf_counter()
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)
    job = request.job or (JobPosting(**context["selected_job"]) if context.get("selected_job") else None)

    job_title = request.job_title or (job.title if job else None)
    company_name = request.company_name or (job.company if job else None)
    job_description = request.job_description or (job.summary if job else None)
    resume_text = request.resume_text or context.get("resume_text")

    if not job_title or not company_name or not job_description:
        status = "needs_input"
        return CoverLetterResponse(
            session_id=session_id,
            cover_letter="",
            status=status,
            message="Select a job first so I know which role to target.",
            memory=_public_memory(context),
            trace=_trace("/cover-letter/generate", "COVER_LETTER", status, started_at),
        )

    if not resume_text:
        status = "needs_input"
        return CoverLetterResponse(
            session_id=session_id,
            cover_letter="",
            status=status,
            message="Share your resume first so I can personalize the letter.",
            memory=_public_memory(context),
            trace=_trace("/cover-letter/generate", "COVER_LETTER", status, started_at),
        )

    letter_type = request.letter_type if request.letter_type in ("application", "prospecting", "networking") else "application"

    # Studio customization: tailor with live company research (cached per
    # session) unless the user turned it off for this letter.
    company_intel = None
    if request.use_company_intel and company_name:
        company_intel = await company_service.get_company_intel(context, company_name, job_title)

    cover_letter = await generate_cover_letter_with_langchain(
        job_title,
        company_name,
        job_description,
        privacy_service.mask_for_llm(resume_text),
        request.tone,
        letter_type,
        system_prompt=request.system_prompt,
        extra_instructions=request.extra_instructions,
        temperature=request.temperature,
        company_intel=company_intel,
    )
    if not cover_letter:
        cover_letter = _fallback_cover_letter(
            job_title, company_name, job_description, resume_text, request.tone, letter_type
        )

    context["selected_job"] = _posting_to_memory(job) if job else context.get("selected_job")
    # Remember the draft and its target so the floating letter chat can refine
    # it without the frontend re-sending the job context every time.
    context["cover_letter"] = cover_letter
    context["cover_letter_job"] = {
        "job_title": job_title,
        "company_name": company_name,
        "job_description": job_description,
    }
    SESSION_MEMORY.persist(session_id)

    status = "success"
    return CoverLetterResponse(
        session_id=session_id,
        cover_letter=cover_letter,
        status=status,
        message=f"Drafted a tailored cover letter for {company_name}.",
        memory=_public_memory(context),
        trace=_trace("/cover-letter/generate", "COVER_LETTER", status, started_at),
    )


@trace_workflow("company-intel", trace_io=True)
async def research_company(request: CompanyIntelRequest) -> CompanyIntelResponse:
    """On-demand company research for the cover-letter studio: live internet
    findings + LLM distillation, cached in the session like chat searches."""
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)
    company = (request.company or "").strip()
    if not company:
        return CompanyIntelResponse(
            company="", status="needs_input", message="Name a company to research."
        )

    intel = await company_service.get_company_intel(context, company, request.role)
    SESSION_MEMORY.persist(session_id)
    if intel is None:
        return CompanyIntelResponse(
            company=company,
            status="fallback",
            message="Live research is unavailable right now; letters will generate without company intel.",
        )
    return CompanyIntelResponse(
        company=company, intel=intel, status="success", message=f"Research ready for {company}."
    )


@trace_workflow("cover-letter-refine", trace_io=True)
async def refine_cover_letter(request: CoverLetterRefineRequest) -> CoverLetterResponse:
    """Apply one chat instruction from the floating letter chat to the current
    draft. The updated letter replaces the session's stored draft, so follow-up
    instructions keep building on the latest version."""
    started_at = time.perf_counter()
    session_id = request.session_id or "default"
    context = SESSION_MEMORY.get(session_id)

    def _respond(status: str, message: str, letter: str = "") -> CoverLetterResponse:
        return CoverLetterResponse(
            session_id=session_id,
            cover_letter=letter,
            status=status,
            message=message,
            memory=_public_memory(context),
            trace=_trace("/cover-letter/refine", "COVER_LETTER_REFINE", status, started_at),
        )

    instruction = (request.instruction or "").strip()
    current_letter = (request.cover_letter or context.get("cover_letter") or "").strip()
    if not current_letter:
        return _respond("needs_input", "Generate a cover letter first, then ask me to change it.")
    if not instruction:
        return _respond(
            "needs_input", "Tell me what to change (e.g. 'make it shorter', 'mention my AWS work').",
            letter=current_letter,
        )

    job_facts = context.get("cover_letter_job") or {}
    selected_job = context.get("selected_job") or {}
    updated = await refine_cover_letter_with_langchain(
        current_letter,
        instruction,
        job_facts.get("job_title") or selected_job.get("title") or "",
        job_facts.get("company_name") or selected_job.get("company") or "",
        job_facts.get("job_description") or selected_job.get("summary") or "",
        privacy_service.mask_for_llm(context.get("resume_text") or ""),
    )
    if not updated:
        return _respond(
            "fallback",
            "I couldn't reach the language model, so the letter is unchanged. Try again in a moment.",
            letter=current_letter,
        )

    context["cover_letter"] = updated
    SESSION_MEMORY.persist(session_id)
    return _respond("success", "Updated the letter.", letter=updated)
