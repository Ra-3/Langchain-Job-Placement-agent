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
from app.services import (
    company_service,
    job_providers,
    knowledge_service,
    memory_service,
    privacy_service,
    profile_service,
)
from app.services.matching_service import evidence_match, format_proof_points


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
    {
        "title": "Digital Marketing Specialist",
        "company": "BrandCraft Media",
        "location": "Mumbai",
        "summary": "Run SEO, social media, and email campaigns end to end. Comfortable with Google Analytics and content writing.",
        "requirements": ["SEO", "Social Media", "Google Analytics", "Content Writing", "Email Marketing"],
        "salary": "6-11 LPA",
        "link": "https://example.com/jobs/brandcraft-digital-marketing-specialist",
    },
    {
        "title": "HR Recruiter",
        "company": "PeopleFirst Consulting",
        "location": "Pune",
        "summary": "Own end-to-end hiring: sourcing, screening, and onboarding. Strong communication and CRM discipline expected.",
        "requirements": ["Recruitment", "Onboarding", "Communication", "CRM"],
        "salary": "4-8 LPA",
        "link": "https://example.com/jobs/peoplefirst-hr-recruiter",
    },
    {
        "title": "Accountant",
        "company": "LedgerWise",
        "location": "Delhi",
        "summary": "Handle bookkeeping, GST filings, and monthly reporting. Tally and Excel fluency required; audit exposure a plus.",
        "requirements": ["Tally", "GST", "Bookkeeping", "Excel", "Auditing"],
        "salary": "5-9 LPA",
        "link": "https://example.com/jobs/ledgerwise-accountant",
    },
    {
        "title": "Registered Nurse",
        "company": "CarePoint Hospitals",
        "location": "Chennai",
        "summary": "Provide patient care in a busy multi-speciality ward. Clinical documentation and first-aid certification required.",
        "requirements": ["Patient Care", "Clinical", "Medical Records", "First Aid"],
        "salary": "4-7 LPA",
        "link": "https://example.com/jobs/carepoint-registered-nurse",
    },
    {
        "title": "Graphic Designer",
        "company": "PixelForge Studio",
        "location": "Remote",
        "summary": "Design brand assets and social creatives. Strong Photoshop, Illustrator, and Figma portfolio expected.",
        "requirements": ["Photoshop", "Illustrator", "Figma", "Graphic Design"],
        "salary": "5-10 LPA",
        "link": "https://example.com/jobs/pixelforge-graphic-designer",
    },
    {
        "title": "Sales Executive",
        "company": "GrowthOrbit",
        "location": "Hyderabad",
        "summary": "Drive B2B lead generation and close deals in a fast-moving SaaS market. CRM hygiene and negotiation skills matter.",
        "requirements": ["Sales", "Lead Generation", "Negotiation", "CRM"],
        "salary": "5-9 LPA",
        "link": "https://example.com/jobs/growthorbit-sales-executive",
    },
]

# Fallback skill vocabulary for when no LLM is reachable. Spans industries -
# the agent serves every profession, not just tech.
KNOWN_SKILLS = [
    # Software & data
    "python", "java", "javascript", "fastapi", "flask", "django", "react",
    "sql", "mysql", "postgresql", "aws", "docker", "langchain", "rest api",
    "git", "redis", "testing", "pandas", "excel", "tableau", "power bi",
    # Business & operations
    "project management", "operations", "supply chain", "logistics",
    "procurement", "vendor management", "ms office", "crm", "salesforce", "sap",
    # Marketing & sales
    "digital marketing", "seo", "social media", "content writing", "copywriting",
    "google analytics", "email marketing", "sales", "lead generation",
    "negotiation", "market research", "branding",
    # Finance & HR
    "accounting", "bookkeeping", "tally", "taxation", "gst", "payroll",
    "financial analysis", "auditing", "budgeting", "recruitment", "onboarding",
    "hr operations",
    # Design & creative
    "photoshop", "illustrator", "figma", "canva", "ui design", "ux research",
    "video editing", "graphic design",
    # Healthcare & education
    "patient care", "nursing", "clinical", "pharmacy", "first aid",
    "medical records", "curriculum", "lesson planning", "classroom management",
    # Universal professional skills
    "communication", "leadership", "teamwork", "problem solving",
    "time management", "customer service", "presentation", "data entry",
]

ROLE_GAP_HINTS = {
    "backend": ["fastapi", "docker", "aws", "testing"],
    "data": ["sql", "excel", "tableau", "pandas"],
    "python": ["fastapi", "docker", "aws", "testing"],
    "market": ["seo", "google analytics", "content writing", "social media"],
    "sales": ["crm", "lead generation", "negotiation", "communication"],
    "account": ["tally", "gst", "taxation", "excel"],
    "financ": ["financial analysis", "excel", "budgeting", "presentation"],
    "hr": ["recruitment", "payroll", "onboarding", "communication"],
    "recruit": ["recruitment", "onboarding", "communication", "crm"],
    "design": ["figma", "photoshop", "ui design", "ux research"],
    "nurse": ["patient care", "clinical", "medical records", "first aid"],
    "teach": ["curriculum", "lesson planning", "classroom management", "communication"],
    "operations": ["project management", "supply chain", "ms office", "crm"],
    "support": ["customer service", "crm", "communication", "problem solving"],
    "content": ["content writing", "seo", "copywriting", "social media"],
}

# Role-agnostic gap fallback when neither the role nor the viewed jobs
# suggest anything specific.
GENERIC_GAP_SKILLS = ["communication", "problem solving", "time management", "presentation"]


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
    if not link:
        # Google Jobs results carry portal links in apply_options
        # (e.g. a direct LinkedIn or Naukri apply URL).
        for option in job.get("apply_options") or []:
            if isinstance(option, dict) and option.get("link"):
                link = option["link"]
                break

    # Which portal the posting came from: our providers set "source";
    # Google Jobs results carry "via" (e.g. "via LinkedIn").
    source = job.get("source") or job.get("via")
    if isinstance(source, str):
        source = re.sub(r"^via\s+", "", source.strip(), flags=re.I) or None
    else:
        source = None

    requirements = job.get("requirements") or job.get("detected_extensions") or []
    if isinstance(requirements, dict):
        # detected_extensions mixes text values with boolean flags such as
        # work_from_home: true - render flags as their prettified key. Skip
        # pure metadata (posting age, schedule) so it never reads as a skill
        # requirement or pollutes the gap analysis.
        requirements = [
            key.replace("_", " ").capitalize() if value is True else str(value)
            for key, value in requirements.items()
            if value and key not in ("posted_at", "schedule_type", "salary")
        ]
    if isinstance(requirements, str):
        requirements = [requirements]

    description = (
        job.get("description")
        or job.get("job_description")
        or job.get("summary")
        or job.get("snippet")
    )
    summary = job.get("summary") or job.get("snippet") or description
    if isinstance(summary, str) and len(summary) > 400:
        summary = summary[:397].rstrip() + "..."

    posting = JobPosting(
        id=job.get("id") or f"job-{uuid.uuid5(uuid.NAMESPACE_URL, str(job) + str(index)).hex[:8]}",
        title=job.get("title") or job.get("job_title") or "Untitled role",
        company=job.get("company") or job.get("company_name") or job.get("employer_name"),
        location=job.get("location"),
        summary=summary,
        description=description,
        requirements=requirements[:6],
        match=job.get("match"),
        salary=job.get("salary"),
        link=link,
        url=link,
        source=source,
    )
    return posting


def _contains_term(term: str, text: str) -> bool:
    """Word-boundary containment ('java' must not hit 'javascript')."""
    if not term or not text:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9+])", text))


def _match_score(
    job: JobPosting,
    role: str | None,
    location: str | None,
    user_skills: list[str],
) -> int | None:
    """Deterministic fit score built from three weighted components:
    role fit in the title/description (up to 55), overlap with the user's
    skills (up to 35), and location fit (up to 10). Word-boundary matching
    throughout, and no invented floor - an irrelevant job scores low instead
    of a flattering 35%. Returns None when there is nothing to compare on."""

    haystack = _normalize_text(
        " ".join(
            [
                job.title or "",
                job.description or job.summary or "",
                " ".join(job.requirements or []),
            ]
        )
    )
    title = _normalize_text(job.title or "")

    role_tokens = [token for token in _normalize_text(role).split() if len(token) > 2]
    skills = [_normalize_text(skill) for skill in user_skills if isinstance(skill, str) and skill.strip()]
    if not role_tokens and not skills:
        return None  # nothing to compare on; don't invent a number

    score = 0.0
    weight = 0.0

    if role_tokens:
        title_hits = sum(_contains_term(token, title) for token in role_tokens) / len(role_tokens)
        text_hits = sum(_contains_term(token, haystack) for token in role_tokens) / len(role_tokens)
        # Title matches dominate: a "nurse" query matching a Nurse title is
        # worth far more than the word appearing somewhere in the description.
        score += 55 * (0.8 * title_hits + 0.2 * text_hits)
        weight += 55
    if skills:
        considered = min(len(skills), 8)
        hits = sum(1 for skill in skills if _contains_term(skill, haystack))
        score += 35 * min(hits, considered) / considered
        weight += 35

    job_location = _normalize_text(job.location or "")
    if location:
        wanted = _normalize_text(location)
        if _contains_term(wanted, job_location) or "remote" in job_location or "anywhere" in job_location:
            score += 10
        weight += 10

    # Scale to the components we could actually evaluate so a missing resume
    # doesn't depress every score.
    return max(3, min(round(100 * score / weight), 98)) if weight else None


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
    """Find a likely target role near the top of a resume. The noun list spans
    industries - the agent serves every profession, not just tech."""
    role_pattern = re.compile(
        r"\b(developer|engineer|analyst|scientist|architect|consultant|manager|"
        r"designer|accountant|auditor|nurse|doctor|physician|pharmacist|therapist|"
        r"teacher|professor|tutor|trainer|lawyer|advocate|attorney|paralegal|"
        r"marketer|recruiter|writer|editor|journalist|translator|"
        r"administrator|coordinator|supervisor|executive|officer|specialist|"
        r"associate|assistant|representative|technician|electrician|plumber|"
        r"chef|driver|salesperson|receptionist|librarian|counselor|planner|"
        r"director|producer|photographer|videographer)\b",
        flags=re.I,
    )
    for line in text.splitlines()[:15]:
        candidate = line.strip().strip("|-,:;")
        # Header lines often pack role + city ("Registered Nurse - Chennai");
        # keep only the segment that names the role.
        for segment in re.split(r"\s+[|•–—-]\s+", candidate):
            segment = segment.strip()
            if role_pattern.search(segment) and 3 <= len(segment) <= 60 and " with " not in segment.lower():
                return segment.title()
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
        # Prefix match at a word start so short keys like "hr" don't fire
        # inside unrelated words.
        if re.search(rf"\b{re.escape(key)}", normalized_role):
            required.update(values)

    for job in jobs:
        for requirement in job.requirements:
            requirement_text = _normalize_text(requirement)
            for skill in KNOWN_SKILLS:
                if skill in requirement_text:
                    required.add(skill)

    if not required:
        required.update(GENERIC_GAP_SKILLS)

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


_FULL_JD_MIN_CHARS = 600
_FULL_JD_MAX_CHARS = 7000


async def _full_job_description(
    context: dict[str, Any], current_description: str | None, link: str | None
) -> str:
    """Ground generation in the real posting, not the job-board snippet.

    When the stored description is short and we have the posting URL, fetch
    the page and use its full text (cached per session). Falls back to the
    snippet when the page can't be fetched or yields less than it."""
    description = (current_description or "").strip()
    if len(description) >= _FULL_JD_MIN_CHARS or not link:
        return description
    # Google Jobs share links render via JS; fetching returns consent chrome.
    if "google.com/" in link:
        return description

    pages = context.setdefault("job_pages", {})
    if link in pages:
        full = pages[link]
    else:
        full = await asyncio.to_thread(knowledge_service.fetch_page_text, link)
        pages[link] = full

    if len(full) >= max(_FULL_JD_MIN_CHARS, len(description)):
        return full[:_FULL_JD_MAX_CHARS]
    return description


def _letter_optimization_tips(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    requirements: list[str] | None = None,
    intel: dict[str, Any] | None = None,
) -> list[str]:
    """Evidence-grounded ways to strengthen the letter for this specific
    posting, shown next to the draft. Deterministic: built from the
    requirement-vs-resume evidence match plus any live company intel."""
    tips: list[str] = []

    match = evidence_match(
        resume_text,
        {"title": job_title, "summary": job_description, "requirements": requirements or []},
    )
    covered = [row["requirement"] for row in match["rows"] if row["strength"] == "strong"]
    gaps = match["gaps"]

    if covered:
        tips.append(
            f"Lead with your proven strengths: {', '.join(covered[:3])} - the posting asks "
            "for these and your resume has real evidence, so put them in the first paragraph."
        )
    if gaps:
        tips.append(
            f"The posting also wants {', '.join(gaps[:3])} - name your closest adjacent "
            "experience honestly rather than skipping it; unaddressed gaps read as misses."
        )

    # Company-specific angle from live research, when available.
    for tip in (intel or {}).get("tailoring_tips") or []:
        if isinstance(tip, str) and tip.strip() and len(tips) < 4:
            tips.append(f"{company_name}: {tip.strip()}")
            break

    tips.append(
        "Mirror the posting's exact wording for skills you genuinely have - both "
        "recruiters and ATS software look for literal matches."
    )
    if company_name:
        tips.append(
            f"Show you know {company_name} specifically: reference what the team does in "
            "one line so the letter can't be mistaken for a mass mailing."
        )
    return tips[:5]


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
                    # Pin the interface language so requirements/snippets come
                    # back in English instead of the datacenter's locale.
                    "hl": "en",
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
        "role": "Sure, I can help you find a job! What role or job title are you looking for? Any profession works - e.g. Data Analyst, Nurse, Accountant, Marketing Manager.",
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
        "- Build one concrete proof of your core skill - a project, portfolio piece, or certification\n"
        "- Practice interview answers out loud - especially 'walk me through your best work'\n"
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
            if intel.get("role_rationale"):
                reply += f"\n\nWhy they're likely hiring: {intel['role_rationale']}"
            if intel.get("tailoring_tips"):
                reply += f"\n\nTip for {target_company}: {intel['tailoring_tips'][0]}"
            sources = [url for url in intel.get("sources") or [] if isinstance(url, str)]
            if sources:
                hosts = []
                for url in sources[:3]:
                    host = url.split("/")[2].removeprefix("www.") if url.count("/") >= 2 else url
                    if host not in hosts:
                        hosts.append(host)
                reply += f"\n\nResearched from: {', '.join(hosts)}"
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
    letter_meta = None
    if cover_response.cover_letter:
        letter_meta = {
            "job_title": cover_response.job_title,
            "company_name": cover_response.company_name,
            "job_link": cover_response.job_link,
            "optimization_tips": cover_response.optimization_tips,
        }
    return ChatResponse(
        session_id=session_id,
        reply=cover_response.message or "Here is your tailored cover letter.",
        status=cover_response.status,
        route="COVER_LETTER",
        letter=cover_response.cover_letter,
        letter_meta=letter_meta,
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

        # Optional extra portals (JSearch aggregating LinkedIn/Indeed/
        # Glassdoor, Adzuna's public API). Merged after Google Jobs and
        # deduped so the same posting listed on two portals shows once.
        if job_providers.extra_providers_configured():
            extra = await asyncio.to_thread(
                job_providers.extra_provider_jobs, request.role, request.location
            )
            seen = {
                (_normalize_text(job.title), _normalize_text(job.company or ""))
                for job in filtered_jobs
            }
            for index, raw in enumerate(extra):
                posting = _job_to_posting(raw, index + 100)
                key = (_normalize_text(posting.title), _normalize_text(posting.company or ""))
                if key not in seen:
                    seen.add(key)
                    filtered_jobs.append(posting)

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
            if (
                job.match is not None
                and normalized_company
                and normalized_company in _normalize_text(job.company or "")
            ):
                job.match = min(98, job.match + 10)

    # Relevance guard: live job boards pad results with loosely related
    # postings. Drop jobs whose title/summary never mention the role - but
    # only when at least 3 on-topic results remain, so a thin result set is
    # never emptied.
    role_tokens = [token for token in normalized_role.split() if len(token) > 2]
    if role_tokens and len(filtered_jobs) > 3:
        relevant = [
            job
            for job in filtered_jobs
            if any(
                _contains_term(
                    token,
                    _normalize_text(
                        f"{job.title or ''} {job.description or job.summary or ''}"
                    ),
                )
                for token in role_tokens
            )
        ]
        if len(relevant) >= 3:
            filtered_jobs = relevant

    # Best matches first for every search, not just company-targeted ones.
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

    # Pull the searchable facts out of the resume immediately so "find me
    # jobs" works right after an upload without re-asking for the role.
    # Deterministic extraction only - and never overwrite what the user
    # already said in chat.
    detected: list[str] = []
    resume_role = _extract_resume_role(resume_text)
    if resume_role and not context.get("role"):
        context["role"] = resume_role
        detected.append(f"role: {resume_role}")
    resume_location = _extract_resume_location(resume_text)
    if resume_location and not (context.get("city") or context.get("location")):
        context["city"] = resume_location
        context["location"] = resume_location
        detected.append(f"location: {resume_location}")
    resume_experience = _extract_experience(resume_text)
    if resume_experience and not context.get("experience"):
        context["experience"] = resume_experience
        detected.append(f"experience: {resume_experience}")
    resume_skills = _extract_skills(resume_text)
    if resume_skills and not context.get("extracted_skills"):
        context["extracted_skills"] = resume_skills
        detected.append(f"{len(resume_skills)} skills")

    SESSION_MEMORY.persist(session_id)
    memory_message = "Session memory cleared. " if extension == ".pdf" and clear_memory else ""
    detected_message = (
        f" I picked up {', '.join(detected)} - say 'find me jobs' and I'll search with them."
        if detected
        else ""
    )
    return _respond(
        "success",
        f"{memory_message}Extracted {len(resume_text)} characters from {filename}."
        f"{detected_message} Ready for analysis.",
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

    # Job-targeted mode: benchmark against ONE specific posting and return a
    # requirement-by-requirement evidence match alongside the LLM insights.
    target_job = request.job
    evidence: dict[str, Any] | None = None
    job_context: str | None = None
    if target_job is not None:
        job_dict = _model_to_dict(target_job)
        # Benchmark against the full posting text when only a snippet is stored.
        enriched_summary = await _full_job_description(
            context,
            target_job.description or target_job.summary,
            target_job.link or target_job.url,
        )
        if enriched_summary:
            job_dict["summary"] = enriched_summary
        evidence = evidence_match(resume_text, job_dict)
        job_context = "\n".join(
            part
            for part in (
                target_job.title + (f" at {target_job.company}" if target_job.company else ""),
                f"Requirements: {', '.join(target_job.requirements)}" if target_job.requirements else None,
                enriched_summary or target_job.description or target_job.summary,
            )
            if part
        )

    jobs = (
        [target_job]
        if target_job is not None
        else request.jobs or [JobPosting(**job) for job in context.get("jobs_viewed", [])]
    )
    inferred_role = (
        request.target_role
        or (target_job.title if target_job else None)
        or context.get("role")
        or _extract_resume_role(resume_text)
    )
    inferred_location = context.get("city") or context.get("location") or _extract_resume_location(resume_text)
    inferred_experience = context.get("experience") or _extract_experience(resume_text)
    analysis_type = request.analysis_type if request.analysis_type in ANALYSIS_TYPE_LABELS else None
    # Respect the privacy setting: contact details can be stripped before the
    # resume leaves the machine for an external LLM provider.
    llm_result = await generate_resume_insights_with_langchain(
        privacy_service.mask_for_llm(resume_text), inferred_role, analysis_type, job_context
    )
    if not llm_result:
        llm_result = _fallback_resume_insights(resume_text, inferred_role, jobs, analysis_type)
        if evidence and evidence.get("gaps"):
            # Targeted fallback: the posting's own unmet requirements beat
            # generic role hints.
            llm_result["skill_gaps"] = evidence["gaps"]

    extracted_skills = llm_result.get("extracted_skills", [])
    skill_gaps = llm_result.get("skill_gaps", [])
    improvement_suggestions = llm_result.get("improvement_suggestions", [])
    extracted_skills = extracted_skills if isinstance(extracted_skills, list) else []
    skill_gaps = skill_gaps if isinstance(skill_gaps, list) else []
    improvement_suggestions = improvement_suggestions if isinstance(improvement_suggestions, list) else []

    context["resume_text"] = resume_text
    context["extracted_skills"] = extracted_skills
    # A one-off fit check against a specific posting must not overwrite the
    # role the user is actually searching for.
    if inferred_role and (target_job is None or not context.get("role")):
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
    if target_job is not None and evidence is not None:
        company_phrase = f" at {target_job.company}" if target_job.company else ""
        score_phrase = f"{evidence['score']}% fit. " if evidence.get("score") is not None else ""
        message = (
            f"I compared your resume against {target_job.title}{company_phrase}: "
            f"{score_phrase}{evidence.get('explanation', '')}"
        ).strip()
    elif analysis_type:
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
        match=evidence,
        job_title=target_job.title if target_job else None,
        company_name=target_job.company if target_job else None,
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
    job_description = request.job_description or (
        (job.description or job.summary) if job else None
    )
    job_link = (job.link or job.url) if job else None
    job_requirements = list(job.requirements or []) if job else []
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

    # Ground the letter in the real posting: fetch the full job description
    # from the posting page when we only have a job-board snippet.
    job_description = await _full_job_description(context, job_description, job_link)

    # Studio customization: tailor with live company research (cached per
    # session) unless the user turned it off for this letter.
    company_intel = None
    if request.use_company_intel and company_name:
        company_intel = await company_service.get_company_intel(context, company_name, job_title)

    # Pre-computed alignment: verified strengths + unproven requirements, so
    # the model writes from checked facts instead of re-deriving them.
    letter_evidence = evidence_match(
        resume_text,
        {"title": job_title, "summary": job_description, "requirements": job_requirements},
    )
    proof_points = format_proof_points(letter_evidence)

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
        proof_points=proof_points,
    )
    if not cover_letter:
        cover_letter = _fallback_cover_letter(
            job_title, company_name, job_description, resume_text, request.tone, letter_type
        )

    optimization_tips = _letter_optimization_tips(
        job_title, company_name, job_description, resume_text, job_requirements, company_intel
    )

    context["selected_job"] = _posting_to_memory(job) if job else context.get("selected_job")
    # Remember the draft and its target so the floating letter chat can refine
    # it without the frontend re-sending the job context every time.
    context["cover_letter"] = cover_letter
    context["cover_letter_job"] = {
        "job_title": job_title,
        "company_name": company_name,
        "job_description": job_description,
        "job_link": job_link,
        "optimization_tips": optimization_tips,
    }
    SESSION_MEMORY.persist(session_id)

    status = "success"
    message = f"Drafted a tailored cover letter for {company_name}."
    if job_link:
        message += " The job posting link and optimization tips are included below."
    return CoverLetterResponse(
        session_id=session_id,
        cover_letter=cover_letter,
        status=status,
        message=message,
        job_title=job_title,
        company_name=company_name,
        job_link=job_link,
        optimization_tips=optimization_tips,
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
        stored = context.get("cover_letter_job") or {}
        return CoverLetterResponse(
            session_id=session_id,
            cover_letter=letter,
            status=status,
            message=message,
            job_title=stored.get("job_title"),
            company_name=stored.get("company_name"),
            job_link=stored.get("job_link"),
            optimization_tips=list(stored.get("optimization_tips") or []),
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
