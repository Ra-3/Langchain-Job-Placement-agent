"""Resume versions: one master resume plus named, approved variants.

Tailoring never writes directly: ``propose_tailored_resume`` returns the
proposed text and a unified diff against the master, and only an explicit
save call (user approval in the UI) creates a version. The LLM prompt forbids
inventing experience; the deterministic fallback goes further and only
prepends an emphasis note, leaving the master text untouched.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from app.clients.langchain_client import tailor_resume_with_langchain
from app.services import privacy_service
from app.services.matching_service import evidence_match, format_proof_points
from app.db.database import session_scope
from app.db.models import Achievement, Application, ResumeVersion, now


class ResumeServiceError(ValueError):
    pass


_READINESS_MIN_CHARS = 800
_SECTION_PATTERNS = {
    "Summary": re.compile(
        r"(?im)^\s*(?:(?:professional|career)\s+)?(?:summary|profile|objective|about me)\s*:?\s*$"
    ),
    "Experience": re.compile(
        r"(?im)^\s*(?:(?:professional|work|relevant)\s+)?(?:experience|employment|work history)\s*:?\s*$"
    ),
    "Skills": re.compile(
        r"(?im)^\s*(?:(?:core|technical|key)\s+)?(?:skills|competencies)(?:\s*&\s*tools)?\s*:?(?:\s+.+)?$"
    ),
    "Education": re.compile(
        r"(?im)^\s*(?:education|academic background|qualifications?)\s*:?\s*$"
    ),
}
_SAMPLE_MARKERS = {
    "sample resume": re.compile(r"\bsample\s+resume\b", re.I),
    "sample identity": re.compile(
        r"(?im)^\s*(?:sample\s+(?:candidate|person|user)|(?:sample|example)\s+company)\b"
    ),
    "fictional content": re.compile(r"\bfictional\b", re.I),
    "placeholder content": re.compile(r"\bplaceholder\b|\blorem\s+ipsum\b", re.I),
    "replace-me instruction": re.compile(
        r"\breplace\s+(?:this|these|me|with|the\s+sample|fictional|placeholder)\b",
        re.I,
    ),
    "generic identity placeholder": re.compile(
        r"(?im)^\s*[<\[{]*(?:your|candidate)\s+(?:full\s+)?(?:name|email|phone)"
        r"[>\]}]*\s*$"
    ),
}
_EXAMPLE_CONTACT_RE = re.compile(
    r"[\w.+-]+@(?:[\w-]+\.)*example\.com\b|"
    r"(?:https?://|www\.)(?:[\w-]+\.)*example\.com(?:/\S*)?",
    re.I,
)
_IMPACT_METRIC_RE = re.compile(
    r"(?:[$\u20b9\u20ac\u00a3]\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:k|m|b|million|billion|crore|cr|lakh|lpa))?"
    r"|(?<![a-z0-9])\d[\d,]*(?:\.\d+)?\s*(?:%|percent|x|k\+?|m\+?|b\+?|million|billion|crore|cr|lakh|lpa|"
    r"users?|customers?|clients?|requests?|transactions?|projects?|teams?|employees?|hours?|days?|weeks?|months?|\+)"
    r"(?![a-z0-9]))",
    re.I,
)
_NUMERIC_TOKEN_RE = re.compile(
    r"(?<![\w@])(?:[$\u20b9\u20ac\u00a3]\s*)?\d[\d,]*(?:\.\d+)?"
    r"(?:\s*(?:%|percent|percentage|k|m|b|million|billion|crore|cr|lakh|lpa|"
    r"years?|yrs?|months?|days?|hours?|ms|x|\+))?(?![\w@])",
    re.I,
)
_CERTIFICATION_RE = re.compile(
    r"\b(?:certification|certifications|certified|certificate|credential|licen[cs]e[ds]?)\b",
    re.I,
)
_CERTIFICATION_HEADINGS = {
    "certification",
    "certifications",
    "licenses",
    "licences",
    "licenses certifications",
    "licenses and certifications",
    "licences certifications",
    "licences and certifications",
}
_NON_CERTIFICATION_SECTIONS = {
    "summary",
    "professional summary",
    "profile",
    "objective",
    "experience",
    "professional experience",
    "work experience",
    "employment",
    "education",
    "skills",
    "technical skills",
    "core skills",
    "projects",
    "publications",
    "awards",
    "volunteering",
    "languages",
    "interests",
    "references",
}
_CERTIFICATION_STOPWORDS = {
    "a",
    "an",
    "and",
    "by",
    "certificate",
    "certification",
    "certifications",
    "certified",
    "credential",
    "in",
    "license",
    "licensed",
    "licence",
    "of",
    "the",
}
_TAILOR_STYLES = {"ats", "human", "networking"}


def audit_resume_readiness(content: str | None) -> dict[str, Any]:
    """Deterministically flag a master resume that is unsafe to use.

    Blockers identify content that must not be submitted (missing resume,
    sample/placeholder copy, or example.com contact details). Warnings are
    quality improvements: they lower the score but do not make an otherwise
    real resume unusable.
    """

    resume = (content or "").strip()
    characters = len(resume)
    blockers: list[str] = []
    warnings: list[str] = []

    marker_hits = [label for label, pattern in _SAMPLE_MARKERS.items() if pattern.search(resume)]
    example_addresses = sorted(set(_EXAMPLE_CONTACT_RE.findall(resume)), key=str.lower)
    found_sections = [
        section for section, pattern in _SECTION_PATTERNS.items() if pattern.search(resume)
    ]
    missing_sections = [section for section in _SECTION_PATTERNS if section not in found_sections]
    metric_count = len(_IMPACT_METRIC_RE.findall(resume))

    if not resume:
        blockers.append("Add a master resume before tailoring or applying.")
    if marker_hits:
        blockers.append(
            "Replace sample, fictional, or placeholder content with your real information."
        )
    if example_addresses:
        blockers.append("Replace example.com contact details with your real email address.")

    if resume and missing_sections:
        warnings.append("Add standard resume sections: " + ", ".join(missing_sections) + ".")
    if resume and metric_count == 0:
        warnings.append(
            "Add measurable results (numbers, percentages, currency, or scale) to show impact."
        )
    if resume and characters < _READINESS_MIN_CHARS:
        warnings.append(
            "Expand the resume with enough specific experience and evidence; it is currently too short."
        )

    if not resume:
        score = 0
    else:
        score = 100
        if marker_hits:
            score -= 45
        if example_addresses:
            score -= 30
        score -= min(20, 5 * len(missing_sections))
        if metric_count == 0:
            score -= 15
        if characters < _READINESS_MIN_CHARS:
            score -= 15
        score = max(0, min(score, 100))

    return {
        "ready": not blockers,
        "score": score,
        "blockers": blockers,
        "warnings": warnings,
        "checks": [
            {
                "key": "master_present",
                "label": "Master resume added",
                "passed": bool(resume),
                "blocking": True,
            },
            {
                "key": "authentic_content",
                "label": "No sample or placeholder content",
                "passed": not marker_hits,
                "blocking": True,
            },
            {
                "key": "real_contact_details",
                "label": "Real contact details",
                "passed": not example_addresses,
                "blocking": True,
            },
            {
                "key": "standard_sections",
                "label": "Standard resume sections",
                "passed": not missing_sections,
                "blocking": False,
            },
            {
                "key": "quantified_impact",
                "label": "Measurable impact included",
                "passed": metric_count > 0,
                "blocking": False,
            },
            {
                "key": "substantive_length",
                "label": "Enough specific experience",
                "passed": characters >= _READINESS_MIN_CHARS,
                "blocking": False,
            },
        ],
    }


def _merge_proposal_readiness(
    base: dict[str, Any], proposed: dict[str, Any]
) -> dict[str, Any]:
    """Keep every hard failure from the source resume in the proposal audit.

    An LLM removing a sample disclaimer or example email must not make a
    fictional source look submission-ready. Proposal checks still describe
    improvements to non-blocking quality signals.
    """

    base_checks = {check["key"]: check for check in base["checks"]}
    checks = []
    for check in proposed["checks"]:
        source_check = base_checks.get(check["key"])
        if check["blocking"] and source_check and not source_check["passed"]:
            check = {**check, "passed": False}
        checks.append(check)
    blockers = list(dict.fromkeys([*base["blockers"], *proposed["blockers"]]))
    return {
        "ready": not blockers,
        "score": proposed["score"],
        "blockers": blockers,
        "warnings": proposed["warnings"],
        "checks": checks,
    }


def list_versions() -> list[dict[str, Any]]:
    with session_scope() as db:
        versions = (
            db.query(ResumeVersion)
            .order_by(ResumeVersion.is_master.desc(), ResumeVersion.updated_at.desc())
            .all()
        )
        return [version.to_dict(include_content=False) for version in versions]


def get_version(version_id: int) -> dict[str, Any]:
    with session_scope() as db:
        version = db.get(ResumeVersion, version_id)
        if version is None:
            raise ResumeServiceError("Resume version not found.")
        return version.to_dict()


def get_master() -> dict[str, Any] | None:
    with session_scope() as db:
        master = db.query(ResumeVersion).filter(ResumeVersion.is_master.is_(True)).first()
        return master.to_dict() if master else None


def set_master(content: str, name: str = "Master resume") -> dict[str, Any]:
    if len((content or "").strip()) < 40:
        raise ResumeServiceError("That does not look like a full resume yet.")
    with session_scope() as db:
        master = db.query(ResumeVersion).filter(ResumeVersion.is_master.is_(True)).first()
        if master is None:
            master = ResumeVersion(name=name, content=content, is_master=True)
            db.add(master)
        else:
            master.content = content
            master.name = name or master.name
            master.updated_at = now()
        db.flush()
        return master.to_dict()


def create_version(
    name: str,
    content: str,
    notes: str | None = None,
    application_id: int | None = None,
) -> dict[str, Any]:
    """Save an approved variant; optionally link it to an application so the
    tracker records exactly which resume was submitted."""
    if not (name or "").strip():
        raise ResumeServiceError("Give the resume version a name.")
    if len((content or "").strip()) < 40:
        raise ResumeServiceError("That does not look like a full resume yet.")
    with session_scope() as db:
        version = ResumeVersion(name=name.strip(), content=content, notes=notes, is_master=False)
        db.add(version)
        db.flush()
        if application_id is not None:
            application = db.get(Application, application_id)
            if application is None:
                raise ResumeServiceError("Application not found.")
            application.resume_version_id = version.id
            match = evidence_match(
                content,
                {
                    "title": application.title,
                    "job_description": application.job_description or "",
                    "requirements": application.requirements or [],
                },
            )
            application.match_evidence = match
            application.match_score = match.get("score")
            application.updated_at = now()
        return version.to_dict()


def update_version(version_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as db:
        version = db.get(ResumeVersion, version_id)
        if version is None:
            raise ResumeServiceError("Resume version not found.")
        if "name" in patch and (patch["name"] or "").strip():
            version.name = patch["name"].strip()
        if "content" in patch and len((patch["content"] or "").strip()) >= 40:
            version.content = patch["content"]
        if "notes" in patch:
            version.notes = patch["notes"]
        version.updated_at = now()
        db.flush()
        return version.to_dict()


def delete_version(version_id: int) -> None:
    with session_scope() as db:
        version = db.get(ResumeVersion, version_id)
        if version is None:
            return
        if version.is_master:
            raise ResumeServiceError("The master resume cannot be deleted - replace it instead.")
        # Unlink applications that referenced this version.
        db.query(Application).filter(Application.resume_version_id == version_id).update(
            {Application.resume_version_id: None}
        )
        db.delete(version)


def unified_diff(before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="master-resume",
            tofile="tailored-resume",
        )
    )


def _fallback_tailored(master: str, job: dict[str, Any]) -> str:
    """No LLM available: never rewrite content blindly. Prepend an emphasis
    plan derived from the evidence match and keep the master text intact."""
    match = evidence_match(master, job)
    strong = [row["requirement"] for row in match["rows"] if row["strength"] == "strong"]
    gaps = match.get("gaps") or []
    lines = [
        f"TAILORING NOTES for {job.get('title') or 'the role'}"
        + (f" at {job.get('company')}" if job.get("company") else ""),
        "(Generated offline - review and fold these into the resume manually.)",
        "",
    ]
    if strong:
        lines.append("Lead with these proven skills: " + ", ".join(strong[:8]) + ".")
    if gaps:
        lines.append(
            "Do NOT add these unproven requirements - consider learning them instead: "
            + ", ".join(gaps[:8]) + "."
        )
    lines += ["", "-" * 40, "", master]
    return "\n".join(lines)


def _achievement_content(achievement: dict[str, Any]) -> str:
    lines = [f"[achievement:{achievement['id']}] {achievement['title']}"]
    for label in ("situation", "task", "action", "result", "metrics"):
        value = achievement.get(label)
        if value:
            lines.append(f"{label.capitalize()}: {value}")
    skills = [str(skill).strip() for skill in achievement.get("skills") or [] if str(skill).strip()]
    if skills:
        lines.append("Skills: " + ", ".join(skills))
    return "\n".join(lines)


def _load_achievement_evidence(achievement_ids: list[int] | None) -> list[dict[str, Any]]:
    ordered_ids = list(dict.fromkeys(int(value) for value in (achievement_ids or [])))
    if not ordered_ids:
        return []
    with session_scope() as db:
        rows = db.query(Achievement).filter(Achievement.id.in_(ordered_ids)).all()
        by_id = {row.id: row.to_dict() for row in rows}
    missing = [achievement_id for achievement_id in ordered_ids if achievement_id not in by_id]
    if missing:
        label = ", ".join(str(value) for value in missing)
        raise ResumeServiceError(f"Achievement not found: {label}.")

    candidates = []
    for achievement_id in ordered_ids:
        achievement = by_id[achievement_id]
        candidates.append(
            {
                "id": achievement_id,
                "source_id": achievement_id,
                "source_type": "achievement",
                "title": achievement["title"],
                "label": f"Achievement: {achievement['title']}",
                "content": _achievement_content(achievement),
                "skills": achievement.get("skills") or [],
                "selected": True,
            }
        )
    return candidates


def _normalized_numeric_token(token: str) -> str:
    return re.sub(r"[\s,]", "", token).lower()


def _line_for_value(text: str, value: str) -> str:
    normalized = value.lower()
    for line in text.splitlines():
        if normalized in line.lower():
            return line.strip()[:240]
    return value[:240]


def _unsupported_claims(
    proposed: str,
    allowed_source: str,
    target_company: str | None,
) -> list[dict[str, str]]:
    """Conservative factual guard for the highest-risk resume inventions.

    It intentionally focuses on claims that are both consequential and
    deterministic to compare: numbers/dates/currency, the target employer,
    and certifications. The allowed source is the base resume plus only the
    achievements the user explicitly selected.
    """

    claims: list[dict[str, str]] = []
    allowed_numbers = {
        _normalized_numeric_token(match.group(0))
        for match in _NUMERIC_TOKEN_RE.finditer(allowed_source)
    }
    seen_numbers: set[str] = set()
    for match in _NUMERIC_TOKEN_RE.finditer(proposed):
        raw = match.group(0).strip()
        normalized = _normalized_numeric_token(raw)
        if normalized in allowed_numbers or normalized in seen_numbers:
            continue
        seen_numbers.add(normalized)
        claims.append(
            {
                "type": "numeric",
                "value": raw,
                "context": _line_for_value(proposed, raw),
            }
        )

    company = (target_company or "").strip()
    if (
        len(company) >= 3
        and company.lower() not in allowed_source.lower()
        and company.lower() in proposed.lower()
    ):
        claims.append(
            {
                "type": "target_company",
                "value": company,
                "context": _line_for_value(proposed, company),
            }
        )

    normalized_allowed = re.sub(r"[^a-z0-9]+", " ", allowed_source.lower())
    allowed_words = set(re.findall(r"[a-z0-9+#.-]+", allowed_source.lower()))
    seen_certifications: set[str] = set()
    in_certification_section = False
    for line in proposed.splitlines():
        normalized_line = re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()
        if normalized_line in _CERTIFICATION_HEADINGS:
            in_certification_section = True
            continue
        if normalized_line in _NON_CERTIFICATION_SECTIONS:
            in_certification_section = False
            continue
        if not normalized_line:
            continue
        if not in_certification_section and not _CERTIFICATION_RE.search(line):
            continue
        if normalized_line in normalized_allowed:
            continue
        meaningful = {
            word
            for word in re.findall(r"[a-z0-9+#.-]+", line.lower())
            if word not in _CERTIFICATION_STOPWORDS
        }
        if meaningful and meaningful.issubset(allowed_words):
            continue
        if normalized_line in seen_certifications:
            continue
        seen_certifications.add(normalized_line)
        claims.append(
            {
                "type": "certification",
                "value": line.strip()[:240],
                "context": line.strip()[:240],
            }
        )
    return claims


async def propose_tailored_resume(
    job: dict[str, Any],
    base_version_id: int | None = None,
    resume_text: str | None = None,
    style: str | None = None,
    achievement_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Return a proposed tailored resume + diff for approval. Nothing is saved.

    `resume_text` tailors that text directly (the chat session's uploaded
    resume) without requiring a saved master; otherwise the master/base
    version is loaded. `style` picks the audience: ats | human | networking.
    """
    if style is not None and style not in _TAILOR_STYLES:
        choices = ", ".join(sorted(_TAILOR_STYLES))
        raise ResumeServiceError(f"Unknown tailoring style '{style}'. Choose: {choices}.")

    if resume_text and resume_text.strip():
        base_content = resume_text
        base_id = None
        base_name = "Session resume"
    else:
        with session_scope() as db:
            if base_version_id is not None:
                base = db.get(ResumeVersion, base_version_id)
            else:
                base = db.query(ResumeVersion).filter(ResumeVersion.is_master.is_(True)).first()
            if base is None:
                raise ResumeServiceError(
                    "No master resume yet. Upload or paste a resume first (Profile tab)."
                )
            base_content = base.content
            base_id = base.id
            base_name = base.name

    evidence_candidates = _load_achievement_evidence(achievement_ids)
    approved_evidence = "\n\n".join(
        candidate["content"] for candidate in evidence_candidates
    )
    allowed_source = base_content + ("\n\n" + approved_evidence if approved_evidence else "")

    # Ground the rewrite in the real posting: fetch the full JD from the
    # posting page when only a short job-board snippet is available.
    job_description = job.get("job_description") or job.get("summary") or ""
    link = job.get("link") or job.get("url") or ""
    if len(job_description) < 600 and link and "google.com/" not in link:
        import asyncio

        from app.services import knowledge_service

        full_text = await asyncio.to_thread(knowledge_service.fetch_page_text, link)
        if len(full_text) >= max(600, len(job_description)):
            job_description = full_text[:7000]

    # Pre-computed alignment so the rewrite emphasizes verified strengths and
    # never fabricates unproven requirements.
    match_job = dict(job, job_description=job_description)
    before_match = evidence_match(base_content, match_job)
    proof_points = format_proof_points(evidence_match(allowed_source, match_job))

    proposed = await tailor_resume_with_langchain(
        job.get("title") or "the role",
        job.get("company") or "the company",
        job_description,
        privacy_service.mask_for_llm(base_content),
        style=style,
        proof_points=proof_points,
        approved_evidence=privacy_service.mask_for_llm(approved_evidence),
    )
    used_fallback = not bool(proposed)
    if used_fallback:
        proposed = _fallback_tailored(base_content, job)

    unsupported_claims = (
        []
        if used_fallback
        else _unsupported_claims(proposed, allowed_source, job.get("company"))
    )
    after_match = before_match if used_fallback else evidence_match(proposed, match_job)
    base_readiness = audit_resume_readiness(base_content)
    readiness = (
        base_readiness
        if used_fallback
        else _merge_proposal_readiness(base_readiness, audit_resume_readiness(proposed))
    )

    return {
        "base_version_id": base_id,
        "base_name": base_name,
        "proposed_content": proposed,
        "diff": unified_diff(base_content, proposed),
        "used_fallback": used_fallback,
        "evidence_candidates": evidence_candidates,
        "used_evidence": evidence_candidates,
        "style": style or "balanced",
        "before_match": before_match,
        "after_match": after_match,
        "unsupported_claims": unsupported_claims,
        "approval_blocked": bool(unsupported_claims or readiness["blockers"]),
        "readiness": readiness,
        "note": (
            "Offline fallback: emphasis notes were prepended; the resume text is unchanged."
            if used_fallback
            else "Review the diff - every claim must come from the base resume or your "
            "selected achievements. Save it as a version to approve."
        ),
    }
