from __future__ import annotations

from pathlib import Path

from beanie import PydanticObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from hunt.apply.models import TailoredArtifact, TailoredArtifactOut
from hunt.apply.orchestrator import tailor_with_critic
from hunt.apply.pdf import ensure_resume_pdf, resume_pdf_path
from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User


router = APIRouter()


def _resume_pdf_path(user_id: str, job_id: str) -> Path:
    return resume_pdf_path(user_id, job_id)


def _to_out(doc: TailoredArtifact) -> TailoredArtifactOut:
    return TailoredArtifactOut(
        id=str(doc.id),
        user_id=doc.user_id,
        job_id=doc.job_id,
        resume=doc.resume,
        cover_letter=doc.cover_letter,
        critic_verdict=doc.critic_verdict,
        revision_count=doc.revision_count,
        pdf_url=f"/apply/{doc.job_id}/resume.pdf?artifact_id={doc.id}" if doc.pdf_path else None,
        created_at=doc.created_at,
        jd_profile=doc.jd_profile,
        keyword_coverage=doc.keyword_coverage,
        missing_keywords=doc.missing_keywords,
        validation_issues=doc.validation_issues,
    )


@router.post("/{job_id}/tailor", response_model=TailoredArtifactOut, status_code=status.HTTP_201_CREATED)
async def tailor(job_id: str, user: User = Depends(get_current_user)) -> TailoredArtifactOut:
    try:
        doc = await tailor_with_critic(user_id=str(user.id), job_id=job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None

    if doc.critic_verdict.verdict == "block":
        # Don't render PDF for blocked applications
        return _to_out(doc)

    await ensure_resume_pdf(doc)

    return _to_out(doc)


@router.get("/{job_id}", response_model=TailoredArtifactOut)
async def get_tailored(job_id: str, user: User = Depends(get_current_user)) -> TailoredArtifactOut:
    docs = await TailoredArtifact.find({"user_id": str(user.id), "job_id": job_id}).sort("-created_at").limit(1).to_list()
    doc = docs[0] if docs else None
    if doc is None:
        raise HTTPException(404, "no tailored artifact for this job")
    return _to_out(doc)


@router.get("/{job_id}/resume.pdf")
async def download_resume(job_id: str, user: User = Depends(get_current_user), artifact_id: str | None = None) -> FileResponse:
    if artifact_id is not None:
        try:
            doc = await TailoredArtifact.get(PydanticObjectId(artifact_id))
        except (InvalidId, ValueError, TypeError):
            raise HTTPException(404, "artifact not found") from None
    else:
        docs = await TailoredArtifact.find({"user_id": str(user.id), "job_id": job_id}).sort("-created_at").limit(1).to_list()
        doc = docs[0] if docs else None
    if doc is None or doc.user_id != str(user.id) or doc.job_id != job_id:
        raise HTTPException(404, "artifact not found")
    if doc.critic_verdict.verdict == "block":
        raise HTTPException(404, "PDF unavailable for blocked artifact")
    pdf_path = await ensure_resume_pdf(doc)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=f"{job_id}-{doc.id}-resume.pdf")
