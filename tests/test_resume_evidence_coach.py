"""Focused contract tests for the first resume Evidence Coach iteration.

The suite stays offline and treats tailoring as a proposal-only operation:
grounded evidence can be selected, unsupported metrics are surfaced, and no
resume/application state changes until the user explicitly saves a version.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def force_evidence_coach_offline(monkeypatch):
    """Never contact an LLM or a job page from this contract suite."""
    from app.services import knowledge_service

    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(knowledge_service, "fetch_page_text", lambda _url: "")


FACTUAL_RESUME = """Anita Rao
Full-Stack JavaScript Engineer

PROFESSIONAL SUMMARY
Full-stack engineer with four years of experience building web products and APIs.

EXPERIENCE
Software Engineer | ProductWorks | August 2022 - Present
- Built TypeScript and React workflows used by 4,500 monthly users.
- Designed Node.js and PostgreSQL APIs handling 800,000 requests per day.
- Added automated tests that raised coverage from 62% to 88%.

SKILLS
TypeScript, JavaScript, React, Node.js, PostgreSQL, Docker, AWS, Testing

EDUCATION
Bachelor of Engineering in Information Technology | 2022
"""


PLACEHOLDER_RESUME = """Sample Candidate
sample.candidate@example.com | +91 90000 10002 | https://example.com/profile
JavaScript Developer

EXPERIENCE
Developer | Example Company | 2023 - Present
- Built sample dashboards used by 8,000 fictional users.

SKILLS
JavaScript, React, Node.js

Sample resume for application testing - replace fictional details before real-world use.
"""


TARGET_JOB = {
    "title": "Full-Stack Engineer",
    "company": "Acme Product Labs",
    "location": "Bengaluru",
    "summary": (
        "Build TypeScript and React products backed by Node.js, PostgreSQL, "
        "Docker, and Kubernetes."
    ),
    "requirements": [
        "TypeScript",
        "React",
        "Node.js",
        "PostgreSQL",
        "Docker",
        "Kubernetes",
    ],
    "link": "https://jobs.example.test/full-stack-engineer",
}


def _assert_readiness_shape(readiness: dict) -> None:
    assert set(readiness) == {"ready", "score", "blockers", "warnings", "checks"}
    assert isinstance(readiness["ready"], bool)
    assert isinstance(readiness["score"], int)
    assert 0 <= readiness["score"] <= 100
    assert isinstance(readiness["blockers"], list)
    assert isinstance(readiness["warnings"], list)
    assert isinstance(readiness["checks"], list)
    for check in readiness["checks"]:
        assert set(check) == {"key", "label", "passed", "blocking"}
        assert isinstance(check["key"], str)
        assert isinstance(check["label"], str)
        assert isinstance(check["passed"], bool)
        assert isinstance(check["blocking"], bool)


def _achievement(metric: str = "Reduced support escalations by 37%") -> dict:
    response = client.post(
        "/api/achievements",
        json={
            "title": "Reduced support escalations",
            "situation": "Customers needed faster resolution for recurring incidents.",
            "task": "Reduce repeat escalations without increasing support headcount.",
            "action": "Added product diagnostics and an operations dashboard.",
            "result": metric,
            "metrics": metric,
            "skills": ["TypeScript", "React", "Node.js"],
        },
    )
    assert response.status_code == 200
    return response.json()["achievement"]


def _mock_tailored_resume(monkeypatch, proposed_content: str) -> None:
    from app.services import resume_service

    async def fake_tailor(*_args, **_kwargs):
        return proposed_content

    monkeypatch.setattr(resume_service, "tailor_resume_with_langchain", fake_tailor)


def test_resume_list_reports_blocked_readiness_for_sample_placeholders(monkeypatch):
    put = client.put(
        "/api/resumes/master",
        json={"name": "Sample resume", "content": PLACEHOLDER_RESUME},
    )
    assert put.status_code == 200

    listing = client.get("/api/resumes")
    assert listing.status_code == 200
    readiness = listing.json()["readiness"]
    _assert_readiness_shape(readiness)
    assert readiness["ready"] is False
    assert readiness["blockers"]
    assert any(not check["passed"] and check["blocking"] for check in readiness["checks"])

    _mock_tailored_resume(monkeypatch, PLACEHOLDER_RESUME)
    proposal = client.post(
        "/api/resumes/tailor",
        json={"job": TARGET_JOB, "style": "ats"},
    )
    assert proposal.status_code == 200
    body = proposal.json()
    _assert_readiness_shape(body["readiness"])
    assert body["readiness"]["ready"] is False
    assert body["approval_blocked"] is True


def test_readiness_recognizes_quantified_impact():
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})

    readiness = client.get("/api/resumes").json()["readiness"]
    quantified = next(
        check for check in readiness["checks"] if check["key"] == "quantified_impact"
    )

    assert quantified["passed"] is True
    assert not any("measurable results" in warning.lower() for warning in readiness["warnings"])


def test_selected_achievement_metric_is_grounded_evidence(monkeypatch):
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    achievement = _achievement()
    proposed = FACTUAL_RESUME + "\n- Reduced support escalations by 37%.\n"
    _mock_tailored_resume(monkeypatch, proposed)

    response = client.post(
        "/api/resumes/tailor",
        json={
            "job": TARGET_JOB,
            "style": "ats",
            "achievement_ids": [achievement["id"]],
        },
    )
    assert response.status_code == 200
    body = response.json()

    for key in (
        "readiness",
        "before_match",
        "after_match",
        "unsupported_claims",
        "approval_blocked",
        "evidence_candidates",
        "used_evidence",
    ):
        assert key in body
    _assert_readiness_shape(body["readiness"])
    assert "37%" not in json.dumps(body["unsupported_claims"]).lower()
    assert "37%" in json.dumps(body["evidence_candidates"]).lower()
    assert "37%" in json.dumps(body["used_evidence"]).lower()
    assert body["approval_blocked"] is False


def test_unselected_achievement_metric_is_reported_as_unsupported(monkeypatch):
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    _achievement()
    proposed = FACTUAL_RESUME + "\n- Reduced support escalations by 37%.\n"
    _mock_tailored_resume(monkeypatch, proposed)

    response = client.post(
        "/api/resumes/tailor",
        json={"job": TARGET_JOB, "style": "human", "achievement_ids": []},
    )
    assert response.status_code == 200
    body = response.json()
    assert "37%" in json.dumps(body["unsupported_claims"]).lower()
    assert "37%" not in json.dumps(body["used_evidence"]).lower()
    assert body["approval_blocked"] is True


def test_invalid_tailoring_style_returns_400(monkeypatch):
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    _mock_tailored_resume(monkeypatch, FACTUAL_RESUME)

    response = client.post(
        "/api/resumes/tailor",
        json={"job": TARGET_JOB, "style": "executive"},
    )

    assert response.status_code == 400
    assert "style" in response.json()["detail"].lower()


def test_tailoring_proposal_does_not_write_resume_or_application(monkeypatch):
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    application = client.post("/api/applications", json={"job": TARGET_JOB}).json()[
        "application"
    ]
    before_versions = client.get("/api/resumes").json()["versions"]
    before_application = client.get(
        f"/api/applications/{application['id']}"
    ).json()["application"]
    _mock_tailored_resume(monkeypatch, FACTUAL_RESUME + "\nTailored wording only.\n")

    response = client.post(
        "/api/resumes/tailor",
        json={"application_id": application["id"], "style": "networking"},
    )
    assert response.status_code == 200

    after_versions = client.get("/api/resumes").json()["versions"]
    after_application = client.get(
        f"/api/applications/{application['id']}"
    ).json()["application"]
    assert after_versions == before_versions
    assert after_application["resume_version_id"] == before_application["resume_version_id"]
    assert after_application["match_score"] == before_application["match_score"]
    assert after_application["match_evidence"] == before_application["match_evidence"]


def test_approving_linked_version_refreshes_application_match():
    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    application = client.post("/api/applications", json={"job": TARGET_JOB}).json()[
        "application"
    ]
    before_kubernetes = next(
        row
        for row in application["match_evidence"]["rows"]
        if row["requirement"].lower() == "kubernetes"
    )
    assert before_kubernetes["strength"] == "gap"

    approved_content = (
        FACTUAL_RESUME
        + "\n- Implemented Kubernetes deployments for 24 production services.\n"
    )
    saved = client.post(
        "/api/resumes",
        json={
            "name": "Full-stack engineer - approved",
            "content": approved_content,
            "application_id": application["id"],
        },
    )
    assert saved.status_code == 200
    version = saved.json()["version"]

    refreshed = client.get(f"/api/applications/{application['id']}").json()[
        "application"
    ]
    after_kubernetes = next(
        row
        for row in refreshed["match_evidence"]["rows"]
        if row["requirement"].lower() == "kubernetes"
    )
    assert refreshed["resume_version_id"] == version["id"]
    assert after_kubernetes["strength"] == "strong"
    assert refreshed["match_score"] > application["match_score"]


def test_application_tailor_propagates_source_link_and_evidence_ids(monkeypatch):
    from app.services import resume_service

    client.put("/api/resumes/master", json={"content": FACTUAL_RESUME})
    achievement = _achievement()
    application = client.post("/api/applications", json={"job": TARGET_JOB}).json()[
        "application"
    ]
    captured: dict = {}

    async def fake_proposal(job, *args, **kwargs):
        captured["job"] = job
        captured["args"] = args
        captured["kwargs"] = kwargs
        return {"proposed_content": FACTUAL_RESUME}

    monkeypatch.setattr(resume_service, "propose_tailored_resume", fake_proposal)
    response = client.post(
        "/api/resumes/tailor",
        json={
            "application_id": application["id"],
            "style": "ats",
            "achievement_ids": [achievement["id"]],
        },
    )

    assert response.status_code == 200
    propagated_url = captured["job"].get("link") or captured["job"].get("source_url")
    assert propagated_url == TARGET_JOB["link"]
    assert captured["kwargs"]["style"] == "ats"
    assert captured["kwargs"]["achievement_ids"] == [achievement["id"]]


@pytest.mark.parametrize("failure_point", ["settings", "profile"])
def test_mask_for_llm_fails_closed_when_privacy_lookup_raises(monkeypatch, failure_point):
    from app.services import privacy_service

    if failure_point == "settings":
        def broken_settings():
            raise RuntimeError("privacy settings unavailable")

        monkeypatch.setattr(privacy_service, "get_settings", broken_settings)
    else:
        monkeypatch.setattr(privacy_service, "get_settings", lambda: {"mask_pii": True})

        def broken_session_scope():
            raise RuntimeError("profile unavailable")

        monkeypatch.setattr(privacy_service, "session_scope", broken_session_scope)

    original = (
        "Candidate candidate@example.com +91 98765 43210 "
        "https://portfolio.example.test/candidate built FastAPI services."
    )
    masked = privacy_service.mask_for_llm(original)

    assert "candidate@example.com" not in masked
    assert "98765" not in masked
    assert "portfolio.example.test" not in masked
    assert "FastAPI services" in masked
    assert "[email removed]" in masked
    assert "[phone removed]" in masked
    assert "[link removed]" in masked
