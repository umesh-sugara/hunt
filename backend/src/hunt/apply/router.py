from __future__ import annotations

from pathlib import Path

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from hunt.apply.models import TailoredArtifact, TailoredArtifactOut
from hunt.apply.orchestrator import tailor_with_critic
from hunt.apply.pdf import render_resume_pdf
from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.config import get_settings


router = APIRouter()


def _resume_pdf_path(user_id: str, job_id: str) -> Path:
    settings = get_settings()
    return Path("data/resumes") / user_id / f"{job_id}.pdf"


def _to_out(doc: TailoredArtifact) -> TailoredArtifactOut:
    return TailoredArtifactOut(
        id=str(doc.id),
        user_id=doc.user_id,
        job_id=doc.job_id,
        resume=doc.resume,
        cover_letter=doc.cover_letter,
        critic_verdict=doc.critic_verdict,
        revision_count=doc.revision_count,
        pdf_url=f"/apply/{doc.job_id}/resume.pdf" if doc.pdf_path else None,
        created_at=doc.created_at,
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

    pdf_path = _resume_pdf_path(str(user.id), job_id)
    render_resume_pdf(doc.resume, pdf_path)
    doc.pdf_path = str(pdf_path)
    await doc.save()

    return _to_out(doc)


@router.get("/{job_id}", response_model=TailoredArtifactOut)
async def get_tailored(job_id: str, user: User = Depends(get_current_user)) -> TailoredArtifactOut:
    doc = await TailoredArtifact.find_one(
        TailoredArtifact.user_id == str(user.id),
        TailoredArtifact.job_id == job_id,
    )
    if doc is None:
        raise HTTPException(404, "no tailored artifact for this job")
    return _to_out(doc)


@router.get("/{job_id}/resume.pdf")
async def download_resume(job_id: str, user: User = Depends(get_current_user)) -> FileResponse:
    pdf_path = _resume_pdf_path(str(user.id), job_id)
    if not pdf_path.exists():
        raise HTTPException(404, "PDF not generated; run /tailor first")
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=f"{job_id}-resume.pdf",
    )
