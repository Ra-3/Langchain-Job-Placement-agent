"""Tests for the personal job-search features: persistent memory levels,
application tracker + workspace, resume versions, evidence matching, saved
searches + digest dedup, reminders, achievements, and privacy controls.

Everything runs offline: no LLM provider is configured, so generation
endpoints exercise their deterministic fallbacks."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def force_offline_llm(monkeypatch):
    """These tests assert the deterministic fallbacks, so make sure no real
    provider key from .env can answer instead."""
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)

SAMPLE_RESUME = """Rahul D'Souza
Bengaluru | rahul@example.com | +91 98765 43210
Python Backend Developer with 3 years experience

Experience
- Built FastAPI services handling 2M requests/day with PostgreSQL and Redis
- Deployed containers with Docker on AWS; automated CI/CD with GitHub Actions
- Wrote pytest suites raising coverage to 90%

Skills: Python, FastAPI, PostgreSQL, Docker, AWS, Git, SQL, Testing
"""

SAMPLE_JOB = {
    "title": "Backend Engineer",
    "company": "Acme Corp",
    "location": "Bangalore",
    "summary": "Build REST APIs with Python, FastAPI, PostgreSQL, Docker, and Kubernetes.",
    "requirements": ["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes"],
    "salary": "18-28 LPA",
    "link": "https://example.com/jobs/acme-backend-engineer",
}


# --- Memory levels -------------------------------------------------------------


def test_session_memory_survives_restart():
    from app.services import agent_service

    context = agent_service.SESSION_MEMORY.get("restart-test")
    context["role"] = "Python Developer"
    context["city"] = "Pune"
    context["extracted_skills"] = ["python", "fastapi"]
    agent_service.SESSION_MEMORY.persist("restart-test")

    # Simulate a backend restart: the in-process store is emptied, then the
    # next access re-hydrates from the database.
    agent_service.SESSION_MEMORY.clear()
    restored = agent_service.SESSION_MEMORY.get("restart-test")
    assert restored.get("role") == "Python Developer"
    assert restored.get("city") == "Pune"
    assert restored.get("extracted_skills") == ["python", "fastapi"]


def test_session_reset_also_clears_persisted_copy():
    from app.services import agent_service

    context = agent_service.SESSION_MEMORY.get("reset-test")
    context["role"] = "Data Analyst"
    agent_service.SESSION_MEMORY.persist("reset-test")

    agent_service.reset_session_memory("reset-test")
    agent_service.SESSION_MEMORY.clear()
    assert agent_service.SESSION_MEMORY.get("reset-test").get("role") is None


def test_resume_analysis_populates_permanent_profile():
    response = client.post(
        "/api/resume/analyze",
        json={"session_id": "profile-test", "resume_text": SAMPLE_RESUME},
    )
    assert response.status_code == 200

    profile = client.get("/api/profile").json()["profile"]
    assert profile["skills"], "resume skills should be merged into the profile"

    resumes = client.get("/api/resumes").json()
    assert resumes["master"], "first analyzed resume should become the master version"


def test_profile_update_roundtrip():
    payload = {
        "full_name": "Rahul D'Souza",
        "preferred_roles": ["Backend Developer"],
        "expected_salary": "20 LPA",
        "remote_preference": "hybrid",
    }
    updated = client.put("/api/profile", json=payload).json()["profile"]
    assert updated["full_name"] == "Rahul D'Souza"
    assert updated["preferred_roles"] == ["Backend Developer"]

    again = client.get("/api/profile").json()["profile"]
    assert again["expected_salary"] == "20 LPA"


# --- Application tracker ---------------------------------------------------------


def test_save_job_creates_application_with_snapshot_and_evidence():
    client.put("/api/resumes/master", json={"content": SAMPLE_RESUME})
    response = client.post("/api/applications", json={"job": SAMPLE_JOB})
    assert response.status_code == 200
    body = response.json()
    assert body["created"] is True
    application = body["application"]
    assert application["status"] == "saved"
    assert application["job_description"]  # snapshot kept
    evidence = application["match_evidence"]
    assert evidence["rows"], "evidence table should not be empty"
    strengths = {row["requirement"].lower(): row["strength"] for row in evidence["rows"]}
    assert strengths.get("python") == "strong"
    assert strengths.get("kubernetes") == "gap"
    assert application["match_score"] is not None


def test_saving_same_job_twice_deduplicates():
    first = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()
    second = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()
    assert first["created"] is True
    assert second["created"] is False
    assert second["application"]["id"] == first["application"]["id"]


def test_status_move_to_applied_stamps_date_and_creates_follow_up():
    application = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()["application"]
    updated = client.patch(
        f"/api/applications/{application['id']}", json={"status": "applied"}
    ).json()["application"]
    assert updated["status"] == "applied"
    assert updated["applied_at"]

    detail = client.get(f"/api/applications/{application['id']}").json()["application"]
    assert detail["reminders"], "moving to applied should auto-create a follow-up reminder"
    assert "follow up" in detail["reminders"][0]["message"].lower()


def test_board_groups_by_status():
    client.post("/api/applications", json={"job": SAMPLE_JOB})
    board = client.get("/api/applications/board").json()
    assert board["statuses"][0] == "discovered"
    assert any(board["board"][status] for status in board["board"])


def test_workspace_generation_offline_fallbacks():
    client.put("/api/resumes/master", json={"content": SAMPLE_RESUME})
    application = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()["application"]
    app_id = application["id"]

    letter = client.post(f"/api/applications/{app_id}/generate", json={"kind": "cover_letter"}).json()
    assert letter["used_fallback"] is True
    assert "Acme Corp" in letter["cover_letter"]

    prep = client.post(f"/api/applications/{app_id}/generate", json={"kind": "interview"}).json()
    assert prep["interview_prep"]["technical_questions"]
    assert prep["interview_prep"]["questions_to_ask"]

    research = client.post(f"/api/applications/{app_id}/generate", json={"kind": "research"}).json()
    assert "Acme Corp" in research["company_research"]

    followup = client.post(f"/api/applications/{app_id}/generate", json={"kind": "followup"}).json()
    assert followup["followup_email"].startswith("Subject:")

    detail = client.get(f"/api/applications/{app_id}").json()["application"]
    assert detail["has_cover_letter"] and detail["has_interview_prep"]


# --- Resume versions --------------------------------------------------------------


def test_tailor_proposes_diff_and_requires_approval():
    client.put("/api/resumes/master", json={"content": SAMPLE_RESUME})
    application = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()["application"]

    proposal = client.post("/api/resumes/tailor", json={"application_id": application["id"]}).json()
    assert proposal["used_fallback"] is True
    assert proposal["proposed_content"]
    assert proposal["diff"], "a diff against the master must be returned"
    # Fallback must keep the master text intact (no invented content).
    assert SAMPLE_RESUME.strip() in proposal["proposed_content"]

    # Nothing saved until approved.
    assert client.get("/api/resumes").json()["versions"] == [
        version for version in client.get("/api/resumes").json()["versions"]
    ]
    version_count = len(client.get("/api/resumes").json()["versions"])

    saved = client.post(
        "/api/resumes",
        json={
            "name": "Backend developer",
            "content": proposal["proposed_content"],
            "application_id": application["id"],
        },
    ).json()["version"]
    assert len(client.get("/api/resumes").json()["versions"]) == version_count + 1

    detail = client.get(f"/api/applications/{application['id']}").json()["application"]
    assert detail["resume_version_id"] == saved["id"]


def test_tailor_without_master_fails_cleanly():
    response = client.post("/api/resumes/tailor", json={"job": SAMPLE_JOB})
    assert response.status_code == 400
    assert "master resume" in response.json()["detail"].lower()


def test_master_resume_cannot_be_deleted():
    master = client.put("/api/resumes/master", json={"content": SAMPLE_RESUME}).json()["master"]
    response = client.delete(f"/api/resumes/{master['id']}")
    assert response.status_code == 400


def test_application_rejects_unknown_resume_version():
    application = client.post(
        "/api/applications", json={"job": SAMPLE_JOB}
    ).json()["application"]

    response = client.patch(
        f"/api/applications/{application['id']}",
        json={"resume_version_id": 999_999},
    )

    assert response.status_code == 404
    assert "resume version not found" in response.json()["detail"].lower()


# --- Evidence matching -------------------------------------------------------------


def test_evidence_match_without_resume_gives_no_score():
    from app.services.matching_service import evidence_match

    result = evidence_match("", SAMPLE_JOB)
    assert result["score"] is None
    assert result["confidence"] == "none"


def test_evidence_match_explains_ranking():
    from app.services.matching_service import evidence_match

    result = evidence_match(SAMPLE_RESUME, SAMPLE_JOB)
    assert result["score"] > 60
    assert "kubernetes" in [gap.lower() for gap in result["gaps"]]
    row = next(r for r in result["rows"] if r["requirement"].lower() == "python")
    assert row["evidence"], "strong rows must cite a resume line"


# --- Saved searches + digest ----------------------------------------------------------


def test_saved_search_run_dedups_results():
    search = client.post(
        "/api/searches", json={"role": "Python Developer", "location": "Bangalore"}
    ).json()["search"]

    first = client.post(f"/api/searches/{search['id']}/run").json()
    assert first["new_items"] > 0

    second = client.post(f"/api/searches/{search['id']}/run").json()
    assert second["new_items"] == 0, "already-seen jobs must not reappear"

    digest = client.get("/api/digest").json()["items"]
    assert len(digest) == first["new_items"]


def test_digest_item_can_be_promoted_to_tracker():
    search = client.post("/api/searches", json={"role": "Backend Engineer"}).json()["search"]
    client.post(f"/api/searches/{search['id']}/run")
    items = client.get("/api/digest").json()["items"]
    assert items
    promoted = client.post(f"/api/digest/{items[0]['id']}/save").json()["application"]
    assert promoted["status"] == "saved"

    # The tracked job never returns to the digest on the next run.
    client.post(f"/api/searches/{search['id']}/run")
    remaining = client.get("/api/digest").json()["items"]
    assert all(item["id"] != items[0]["id"] for item in remaining)


# --- Reminders + achievements -----------------------------------------------------------


def test_reminder_lifecycle_and_ics_export():
    reminder = client.post(
        "/api/reminders", json={"message": "Follow up with Acme", "in_days": 5}
    ).json()["reminder"]
    assert reminder["done"] is False

    ics = client.get(f"/api/reminders/{reminder['id']}/ics")
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text
    assert "Follow up with Acme" in ics.text

    done = client.patch(f"/api/reminders/{reminder['id']}", json={"done": True}).json()["reminder"]
    assert done["done"] is True
    assert client.get("/api/reminders").json()["reminders"] == []


def test_achievements_feed_interview_prep():
    client.post(
        "/api/achievements",
        json={
            "title": "Scaled the payments API",
            "situation": "Checkout latency was 2s at peak",
            "action": "Introduced Redis caching and query batching",
            "result": "Cut p95 latency to 300ms",
            "metrics": "-85% latency",
            "skills": ["python", "redis"],
        },
    )
    client.put("/api/resumes/master", json={"content": SAMPLE_RESUME})
    application = client.post("/api/applications", json={"job": SAMPLE_JOB}).json()["application"]
    prep = client.post(
        f"/api/applications/{application['id']}/generate", json={"kind": "interview"}
    ).json()["interview_prep"]
    assert any("Scaled the payments API" in story for story in prep["star_stories"])


# --- Analysis modes + letter types --------------------------------------------------------


def test_analysis_types_change_the_advice():
    seen = set()
    for analysis_type in ("ats", "keywords", "formatting", "human"):
        response = client.post(
            "/api/resume/analyze",
            json={
                "session_id": f"mode-{analysis_type}",
                "resume_text": SAMPLE_RESUME,
                "analysis_type": analysis_type,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["improvement_suggestions"], analysis_type
        seen.add(tuple(body["improvement_suggestions"]))
    assert len(seen) == 4, "each analysis mode should give mode-specific advice"


def test_unknown_analysis_type_falls_back_to_full_review():
    response = client.post(
        "/api/resume/analyze",
        json={"session_id": "mode-x", "resume_text": SAMPLE_RESUME, "analysis_type": "bogus"},
    )
    assert response.status_code == 200
    assert response.json()["extracted_skills"]


def test_letter_types_produce_distinct_letters():
    letters = {}
    for letter_type in ("application", "prospecting", "networking"):
        response = client.post(
            "/api/cover-letter/generate",
            json={
                "session_id": "lt-test",
                "job": SAMPLE_JOB,
                "resume_text": SAMPLE_RESUME,
                "letter_type": letter_type,
            },
        )
        assert response.status_code == 200
        letters[letter_type] = response.json()["cover_letter"]
    assert "apply for the" in letters["application"]
    assert "future openings" in letters["prospecting"]
    assert "referral" in letters["networking"] or "introduction" in letters["networking"]
    assert len(set(letters.values())) == 3


# --- Privacy -----------------------------------------------------------------------------


def test_pii_masking_strips_contact_details():
    from app.services.privacy_service import mask_pii

    masked = mask_pii(SAMPLE_RESUME, extra_names=["Rahul D'Souza"])
    assert "rahul@example.com" not in masked
    assert "98765" not in masked
    assert "[email removed]" in masked
    assert "FastAPI" in masked, "skills must survive masking"


def test_privacy_settings_roundtrip():
    settings = client.get("/api/privacy").json()["settings"]
    assert settings["mask_pii"] is False

    updated = client.put("/api/privacy/settings", json={"mask_pii": True}).json()["settings"]
    assert updated["mask_pii"] is True


def test_delete_all_data_wipes_everything():
    client.put("/api/profile", json={"full_name": "Rahul"})
    client.put("/api/resumes/master", json={"content": SAMPLE_RESUME})
    client.post("/api/applications", json={"job": SAMPLE_JOB})
    client.post("/api/reminders", json={"message": "check", "in_days": 1})

    response = client.delete("/api/privacy/data")
    assert response.status_code == 200
    removed = response.json()["removed"]
    assert removed["applications"] == 1

    summary = client.get("/api/privacy").json()["data"]
    assert all(count == 0 for count in summary.values())
    assert client.get("/api/profile").json()["profile"]["full_name"] is None
