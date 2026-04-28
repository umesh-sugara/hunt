from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from hunt.jobs.models import Job


class OutcomeStats(BaseModel):
    user_id: str
    total_jobs: int
    by_status: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)
    response_rate: float  # interviews + offers / applied
    avg_match_score: float
    avg_legitimacy_score: float
    avg_rank_score: float
    interview_count: int
    offer_count: int
    rejection_count: int
    ghost_count: int  # status == shortlisted but >14 days old


async def aggregate_outcomes(*, user_id: str) -> OutcomeStats:
    jobs = await Job.find(Job.user_id == user_id).to_list()

    by_status = Counter(j.status for j in jobs)
    by_source = Counter(j.source for j in jobs)

    interview = by_status.get("interview", 0)
    offer = by_status.get("offer", 0)
    rejection = by_status.get("rejected", 0)
    applied = interview + offer + rejection
    response_rate = (interview + offer) / applied if applied > 0 else 0.0

    now = datetime.now(timezone.utc)

    def _aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    ghost = sum(
        1 for j in jobs
        if j.status == "shortlisted" and (now - _aware(j.discovered_at)).days > 14
    )

    return OutcomeStats(
        user_id=user_id,
        total_jobs=len(jobs),
        by_status=dict(by_status),
        by_source=dict(by_source),
        response_rate=response_rate,
        avg_match_score=sum(j.match_score for j in jobs) / len(jobs) if jobs else 0.0,
        avg_legitimacy_score=sum(j.legitimacy_score for j in jobs) / len(jobs) if jobs else 0.0,
        avg_rank_score=sum(j.rank_score for j in jobs) / len(jobs) if jobs else 0.0,
        interview_count=interview,
        offer_count=offer,
        rejection_count=rejection,
        ghost_count=ghost,
    )
