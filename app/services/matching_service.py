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
# resume KNOWN_SKILLS list on purpose: gaps are informative.
TECH_TERMS = [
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
]

_ACTION_VERBS = re.compile(
    r"\b(built|designed|developed|implemented|led|created|deployed|migrated|optimized|"
    r"reduced|improved|automated|delivered|architected|maintained|scaled|launched)\b",
    re.I,
)


def _normalize(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def _term_pattern(term: str) -> re.Pattern:
    # Word-ish boundaries that still work for terms like "c++" or "ci/cd".
    escaped = re.escape(term)
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9+])", re.I)


def extract_requirements(job: dict[str, Any]) -> list[str]:
    """Requirements from the posting's explicit list plus tech terms detected
    in the description text, deduplicated and capped."""
    found: dict[str, str] = {}

    for requirement in job.get("requirements") or []:
        text = _normalize(str(requirement))
        for term in TECH_TERMS:
            if _term_pattern(term).search(text):
                found.setdefault(term, term)
        # Keep short explicit requirements verbatim even if not in the vocabulary.
        if text and len(text) <= 30 and not any(_term_pattern(t).search(text) for t in TECH_TERMS):
            found.setdefault(text, str(requirement).strip())

    description = " ".join(
        str(job.get(key) or "") for key in ("summary", "description", "job_description", "title")
    )
    for term in TECH_TERMS:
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
        score = round(35 + 63 * (strong + 0.5 * partial) / total)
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
