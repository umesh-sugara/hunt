from __future__ import annotations

from fastapi import APIRouter, Depends

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes
from hunt.reflect.digest import Digest, generate_digest
from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


router = APIRouter()


@router.get("/stats", response_model=OutcomeStats)
async def stats(user: User = Depends(get_current_user)) -> OutcomeStats:
    return await aggregate_outcomes(user_id=str(user.id))


@router.get("/thresholds", response_model=ThresholdSuggestion)
async def thresholds(user: User = Depends(get_current_user)) -> ThresholdSuggestion:
    from hunt.jobs.models import Job
    jobs = await Job.find(Job.user_id == str(user.id)).to_list()
    job_dicts = [
        {"match_score": j.match_score, "legitimacy_score": j.legitimacy_score, "status": j.status}
        for j in jobs
    ]
    return suggest_thresholds(jobs=job_dicts)


@router.get("/digest", response_model=Digest)
async def digest(user: User = Depends(get_current_user)) -> Digest:
    return await generate_digest(user_id=str(user.id))
