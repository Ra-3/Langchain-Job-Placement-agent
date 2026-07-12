"""Resume versions: one master resume plus named, approved variants.

Tailoring never writes directly: ``propose_tailored_resume`` returns the
proposed text and a unified diff against the master, and only an explicit
save call (user approval in the UI) creates a version. The LLM prompt forbids
inventing experience; the deterministic fallback goes further and only
prepends an emphasis note, leaving the master text untouched.
"""

from __future__ import annotations

import difflib
from typing import Any

from app.clients.langchain_client import tailor_resume_with_langchain
from app.services import privacy_service
from app.services.matching_service import evidence_match
from app.db.database import session_scope
from app.db.models import Application, ResumeVersion, now


class ResumeServiceError(ValueError):
    pass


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
            if application is not None:
                application.resume_version_id = version.id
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


async def propose_tailored_resume(
    job: dict[str, Any], base_version_id: int | None = None
) -> dict[str, Any]:
    """Return a proposed tailored resume + diff for approval. Nothing is saved."""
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

    proposed = await tailor_resume_with_langchain(
        job.get("title") or "the role",
        job.get("company") or "the company",
        job.get("job_description") or job.get("summary") or "",
        privacy_service.mask_for_llm(base_content),
    )
    used_fallback = not bool(proposed)
    if used_fallback:
        proposed = _fallback_tailored(base_content, job)

    return {
        "base_version_id": base_id,
        "base_name": base_name,
        "proposed_content": proposed,
        "diff": unified_diff(base_content, proposed),
        "used_fallback": used_fallback,
        "note": (
            "Offline fallback: emphasis notes were prepended; the resume text is unchanged."
            if used_fallback
            else "Review the diff - only reworded/reordered content from the master is allowed. "
            "Save it as a version to approve."
        ),
    }
