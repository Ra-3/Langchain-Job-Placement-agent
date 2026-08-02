"""Accuracy harness for the resume pipeline.

Runs the five cross-industry PDFs from tools/generate_test_resumes.py through
the REAL production code paths (no LLM required - everything measured here is
deterministic):

  1. PDF text extraction        (_extract_pdf_text)
  2. Role detection             (_extract_resume_role)
  3. Location detection         (_extract_resume_location)
  4. Skill extraction recall    (_extract_skills vs expected skills)
  5. Evidence-match ranking     (evidence_match: is the intended sample job
                                 the top-scoring one across the whole catalog?)
  6. Score separation           (top-right-job score minus best wrong-job score)
  7. Search ranking             (_match_score: does the intended job rank #1?)

Run:  python tools/test_resume_accuracy.py
Exits non-zero if any check fails, so it can gate CI.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.agent_service import (  # noqa: E402
    SAMPLE_JOBS,
    _extract_pdf_text,
    _extract_resume_location,
    _extract_resume_role,
    _extract_skills,
    _job_to_posting,
    _match_score,
)
from app.services.matching_service import evidence_match  # noqa: E402


CASES = [
    {
        "pdf": "output/pdf/sample_registered_nurse_resume.pdf",
        "role_keyword": "nurse",
        "location": "Chennai",
        "skills": ["patient care", "clinical", "medical records", "first aid", "nursing"],
        "job_title": "Registered Nurse",
    },
    {
        "pdf": "output/pdf/sample_digital_marketing_resume.pdf",
        "role_keyword": "marketing",
        "location": "Mumbai",
        "skills": ["seo", "social media", "google analytics", "content writing", "email marketing"],
        "job_title": "Digital Marketing Specialist",
    },
    {
        "pdf": "output/pdf/sample_accountant_resume.pdf",
        "role_keyword": "accountant",
        "location": "Delhi",
        "skills": ["tally", "gst", "bookkeeping", "excel", "auditing"],
        "job_title": "Accountant",
    },
    {
        "pdf": "output/pdf/sample_graphic_designer_resume.pdf",
        "role_keyword": "designer",
        "location": "Bengaluru",
        "skills": ["photoshop", "illustrator", "figma", "graphic design", "video editing"],
        "job_title": "Graphic Designer",
    },
    {
        "pdf": "output/pdf/sample_sales_executive_resume.pdf",
        "role_keyword": "sales",
        "location": "Hyderabad",
        "skills": ["sales", "lead generation", "negotiation", "crm"],
        "job_title": "Sales Executive",
    },
]


def check(label: str, ok: bool, detail: str) -> bool:
    print(f"    {'PASS' if ok else 'FAIL'}  {label}: {detail}")
    return ok


def run_case(case: dict) -> tuple[int, int]:
    passed = total = 0
    pdf_path = Path(case["pdf"])
    print(f"\n== {pdf_path.name} ==")

    text = _extract_pdf_text(pdf_path.read_bytes())

    # 1. extraction
    total += 1
    passed += check("pdf extraction", len(text) > 500, f"{len(text)} chars")

    # 2. role
    role = _extract_resume_role(text)
    total += 1
    passed += check(
        "role detection",
        bool(role) and case["role_keyword"] in role.lower(),
        f"detected {role!r} (expected ~'{case['role_keyword']}')",
    )

    # 3. location
    location = _extract_resume_location(text)
    total += 1
    passed += check(
        "location detection",
        bool(location) and location.lower() == case["location"].lower(),
        f"detected {location!r} (expected {case['location']!r})",
    )

    # 4. skill recall
    found = set(_extract_skills(text))
    expected = set(case["skills"])
    hit = expected & found
    total += 1
    passed += check(
        "skill recall",
        len(hit) == len(expected),
        f"{len(hit)}/{len(expected)} expected skills found"
        + (f" (missing: {sorted(expected - hit)})" if expected - hit else ""),
    )

    # 5-6. evidence-match ranking across the whole sample catalog
    scored = sorted(
        ((job["title"], evidence_match(text, job)["score"] or 0) for job in SAMPLE_JOBS),
        key=lambda item: item[1],
        reverse=True,
    )
    top_title, top_score = scored[0]
    best_wrong = next(score for title, score in scored if title != case["job_title"])
    total += 1
    passed += check(
        "evidence top match",
        top_title == case["job_title"],
        f"{top_title!r} at {top_score}% (expected {case['job_title']!r})",
    )
    total += 1
    passed += check(
        "score separation",
        top_title == case["job_title"] and top_score - best_wrong >= 20,
        f"right job {top_score}% vs best wrong job {best_wrong}% (gap {top_score - best_wrong})",
    )

    # 7. search ranking via _match_score with the detected role + skills
    postings = [_job_to_posting(job, index) for index, job in enumerate(SAMPLE_JOBS)]
    ranked = sorted(
        postings,
        key=lambda posting: _match_score(posting, role, location, sorted(found)) or 0,
        reverse=True,
    )
    total += 1
    passed += check(
        "search ranking",
        ranked[0].title == case["job_title"],
        f"#1 result {ranked[0].title!r} (expected {case['job_title']!r})",
    )

    return passed, total


def main() -> int:
    grand_passed = grand_total = 0
    for case in CASES:
        passed, total = run_case(case)
        grand_passed += passed
        grand_total += total

    pct = round(100 * grand_passed / grand_total)
    print(f"\n{'=' * 46}\nOverall accuracy: {grand_passed}/{grand_total} checks passed ({pct}%)")
    return 0 if grand_passed == grand_total else 1


if __name__ == "__main__":
    raise SystemExit(main())
