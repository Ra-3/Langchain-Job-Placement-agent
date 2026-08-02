"""Evidence-based job matching.

Instead of a bare percentage, every requirement is matched against the resume
and reported as a row: requirement -> resume evidence -> strong/partial/gap.
The overall score is derived from those rows, so the ranking is explainable
and the gaps double as a learning list. Fully deterministic: no LLM needed.
"""

from __future__ import annotations

import re
from typing import Any

# Requirement vocabulary scanned inside job descriptions. Broader than the
# resume KNOWN_SKILLS list on purpose: gaps are informative. Spans every
# industry the agent serves, not just tech.
REQUIREMENT_TERMS = [
    # Software & data
    "python", "java", "javascript", "typescript", "go", "rust", "c++", "c#", "sql",
    "fastapi", "django", "flask", "spring", "node", "react", "angular", "vue", "next.js",
    "html", "css", "rest api", "graphql", "grpc", "microservices",
    "postgresql", "mysql", "mongodb", "redis", "elasticsearch", "sqlite", "oracle",
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "ansible", "linux",
    "ci/cd", "jenkins", "github actions", "git",
    "pandas", "numpy", "spark", "kafka", "airflow", "etl", "tableau", "power bi", "excel",
    "machine learning", "deep learning", "nlp", "pytorch", "tensorflow", "scikit-learn",
    "langchain", "llm", "rag", "generative ai",
    "testing", "pytest", "selenium", "tdd", "agile", "scrum",
    # Business, operations & support
    "project management", "operations", "supply chain", "logistics", "procurement",
    "vendor management", "inventory", "ms office", "crm", "salesforce", "sap",
    "customer service", "customer support", "data entry",
    # Marketing & sales
    "digital marketing", "seo", "sem", "social media", "content writing", "copywriting",
    "google analytics", "google ads", "email marketing", "branding", "market research",
    "sales", "lead generation", "negotiation", "b2b", "b2c",
    # Finance, HR & legal
    "accounting", "bookkeeping", "tally", "taxation", "gst", "payroll",
    "financial analysis", "financial modeling", "auditing", "budgeting", "compliance",
    "recruitment", "talent acquisition", "onboarding", "hr operations",
    "contract drafting", "legal research", "litigation",
    # Design & creative
    "photoshop", "illustrator", "indesign", "figma", "canva", "ui design",
    "ux research", "wireframing", "video editing", "graphic design", "autocad",
    # Healthcare & education
    "patient care", "nursing", "clinical", "pharmacy", "phlebotomy", "first aid",
    "medical records", "medical coding", "curriculum", "lesson planning",
    "classroom management", "special education",
    # Universal professional skills
    "communication", "leadership", "teamwork", "problem solving", "time management",
    "presentation", "stakeholder management", "reporting", "documentation",
]

_ACTION_VERBS = re.compile(
    r"\b(built|designed|developed|implemented|led|created|deployed|migrated|optimized|"
    r"reduced|improved|automated|delivered|architected|maintained|scaled|launched|"
    r"managed|coordinated|trained|taught|treated|counseled|negotiated|sold|recruited|"
    r"organized|planned|supervised|resolved|audited|drafted|produced|published)\b",
    re.I,
)


def _normalize(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def _term_pattern(term: str) -> re.Pattern:
    # Word-ish boundaries that still work for terms like "c++" or "ci/cd".
    escaped = re.escape(term)
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9+])", re.I)


def extract_requirements(job: dict[str, Any]) -> list[str]:
    """Requirements from the posting's explicit list plus vocabulary terms
    detected in the description text, deduplicated and capped."""
    found: dict[str, str] = {}

    for requirement in job.get("requirements") or []:
        text = _normalize(str(requirement))
        for term in REQUIREMENT_TERMS:
            if _term_pattern(term).search(text):
                found.setdefault(term, term)
        # Keep short explicit requirements verbatim even if not in the vocabulary.
        if text and len(text) <= 30 and not any(_term_pattern(t).search(text) for t in REQUIREMENT_TERMS):
            found.setdefault(text, str(requirement).strip())

    description = " ".join(
        str(job.get(key) or "") for key in ("summary", "description", "job_description", "title")
    )
    for term in REQUIREMENT_TERMS:
        if _term_pattern(term).search(description):
            found.setdefault(term, term)

    return list(found.values())[:14]


def _evidence_for(term: str, resume_lines: list[str]) -> tuple[str, str | None]:
    """Return (strength, evidence line) for one requirement."""
    pattern = _term_pattern(term)
    matches = [line for line in resume_lines if pattern.search(line)]
    if not matches:
        return "gap", None

    # Prefer an achievement-style line: action verb or a number = real usage,
    # not just a skills-list mention.
    strong_line = next(
        (line for line in matches if _ACTION_VERBS.search(line) or re.search(r"\d", line)),
        None,
    )
    evidence = (strong_line or matches[0]).strip()
    if len(evidence) > 160:
        evidence = evidence[:157] + "..."
    if strong_line or len(matches) >= 2:
        return "strong", evidence
    return "partial", evidence


def format_proof_points(match: dict[str, Any]) -> str | None:
    """Render an evidence match as a grounding block for generation prompts:
    verified strengths the model should cite (with their real resume lines)
    and unproven requirements it must not overclaim."""
    strong_rows = [
        row for row in match.get("rows") or [] if row["strength"] == "strong" and row.get("evidence")
    ]
    gaps = match.get("gaps") or []
    if not strong_rows and not gaps:
        return None
    lines: list[str] = []
    if strong_rows:
        lines.append("Verified strengths - cite these, grounded in their real resume evidence:")
        lines.extend(f"- {row['requirement']}: {row['evidence']}" for row in strong_rows[:6])
    if gaps:
        lines.append(
            "Unproven requirements - never claim these outright; acknowledge adjacent "
            "experience honestly instead: " + ", ".join(gaps[:6])
        )
    return "\n".join(lines)


def evidence_match(resume_text: str | None, job: dict[str, Any]) -> dict[str, Any]:
    """Requirement-by-requirement comparison of a job against a resume."""
    requirements = extract_requirements(job)
    resume_lines = [line for line in (resume_text or "").splitlines() if line.strip()]

    rows = []
    strong = partial = 0
    for requirement in requirements:
        strength, evidence = _evidence_for(requirement, resume_lines)
        if strength == "strong":
            strong += 1
        elif strength == "partial":
            partial += 1
        rows.append({"requirement": requirement, "evidence": evidence, "strength": strength})

    total = len(rows)
    if total and resume_lines:
        # Honest coverage percentage: the share of requirements the resume
        # actually evidences (partial hits count half). No flattering floor -
        # zero evidence reads as a low single-digit score, not 35%.
        score = max(4, min(round(100 * (strong + 0.5 * partial) / total), 98))
    elif resume_lines:
        score = 50  # nothing to compare against; neutral
    else:
        score = None  # no resume yet: refuse to invent a fit number

    if not resume_lines:
        confidence = "none"
    elif total >= 6:
        confidence = "high"
    elif total >= 3:
        confidence = "medium"
    else:
        confidence = "low"

    gaps = [row["requirement"] for row in rows if row["strength"] == "gap"]
    if not resume_lines:
        explanation = "No resume on file yet - upload or paste one to get an evidence-based score."
    elif not total:
        explanation = "The posting lists no recognizable requirements, so the score is neutral."
    else:
        explanation = (
            f"{strong} of {total} requirements have strong resume evidence, "
            f"{partial} partial, {len(gaps)} missing"
            + (f" ({', '.join(gaps[:5])})" if gaps else "")
            + "."
        )

    return {
        "score": min(score, 98) if isinstance(score, int) else None,
        "confidence": confidence,
        "rows": rows,
        "gaps": gaps,
        "explanation": explanation,
    }
