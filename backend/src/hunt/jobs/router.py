from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from beanie import PydanticObjectId
from bson.errors import InvalidId

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.jobs.models import Job, JobOut
from hunt.jobs.orchestrator import hunt
from hunt.jobs.sources.linkedin_public import LinkedinPublicSource
from hunt.jobs.sources.remotive import RemotiveSource
from hunt.jobs.sources.url_paste import UrlPasteSource


router = APIRouter()


class HuntRequest(BaseModel):
    query: str | None = None
    per_source_limit: int = Field(25, ge=1, le=100)
    use_remotive: bool = True
    use_linkedin: bool = True


class IngestUrlRequest(BaseModel):
    url: str


def _to_out(job: Job) -> JobOut:
    return JobOut(
        id=str(job.id),
        title=job.title,
        company=job.company,
        url=job.url,
        location=job.location,
        remote=job.remote,
        description=job.description,
        legitimacy_score=job.legitimacy_score,
        legitimacy_reasons=job.legitimacy_reasons,
        match_score=job.match_score,
        rank_score=job.rank_score,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        posted_at=job.posted_at,
        discovered_at=job.discovered_at,
        status=job.status,
        years_required=getattr(job, "years_required", None),
        seniority=getattr(job, "seniority", None),
        role_family=getattr(job, "role_family", None),
    )


@router.get("", response_model=list[JobOut])
async def list_jobs(
    user: User = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
    min_match: float = Query(0.0, ge=0.0, le=1.0),
    min_legitimacy: float = Query(0.0, ge=0.0, le=1.0),
) -> list[JobOut]:
    jobs = (
        await Job.find(
            Job.user_id == str(user.id),
            Job.match_score >= min_match,
            Job.legitimacy_score >= min_legitimacy,
        )
        .sort(-Job.rank_score)
        .limit(limit)
        .to_list()
    )
    return [_to_out(j) for j in jobs]


@router.post("/{job_id}/shortlist", response_model=JobOut)
async def shortlist_job(job_id: str, user: User = Depends(get_current_user)) -> JobOut:
    try:
        identity = PydanticObjectId(job_id)
    except (InvalidId, ValueError, TypeError):
        raise HTTPException(404, "job not found")
    owned = {"_id": identity, "user_id": str(user.id)}
    job = await Job.find_one(owned)
    if job is None:
        raise HTTPException(404, "job not found")
    if job.status == "shortlisted":
        return _to_out(job)
    if job.status != "discovered":
        raise HTTPException(409, "only discovered jobs can be shortlisted")
    await Job.get_motor_collection().update_one(
        {**owned, "status": "discovered"}, {"$set": {"status": "shortlisted"}},
    )
    current = await Job.find_one(owned)
    if current is None:
        raise HTTPException(404, "job not found")
    if current.status != "shortlisted":
        raise HTTPException(409, "job changed; refresh before shortlisting")
    return _to_out(current)


@router.post("/hunt", response_model=list[JobOut], status_code=status.HTTP_201_CREATED)
async def trigger_hunt(req: HuntRequest, user: User = Depends(get_current_user)) -> list[JobOut]:
    sources = []
    if req.use_remotive:
        sources.append(RemotiveSource())
    if req.use_linkedin:
        sources.append(LinkedinPublicSource())
    if not sources:
        raise HTTPException(400, "at least one source required")
    persisted = await hunt(
        user_id=str(user.id),
        sources=sources,
        query=req.query,
        per_source_limit=req.per_source_limit,
    )
    return [_to_out(j) for j in persisted]


@router.post("/ingest-url", response_model=JobOut, status_code=status.HTTP_201_CREATED)
async def ingest_url(req: IngestUrlRequest, user: User = Depends(get_current_user)) -> JobOut:
    persisted = await hunt(
        user_id=str(user.id),
        sources=[UrlPasteSource()],
        query=req.url,  # passed as `url=` kwarg via UrlPasteSource.fetch override
    )
    if not persisted:
        raise HTTPException(409, "already ingested or no extraction possible")
    return _to_out(persisted[0])
