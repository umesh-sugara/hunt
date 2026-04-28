from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from hunt.coach.models import CoachSession
from hunt.email.models import EmailMessage, Interview
from hunt.llm import extract_json
from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes
from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


_SYSTEM = """You are an analyst writing a weekly job-hunt reflection digest for the candidate.

Given outcome stats, surface 3-5 specific, actionable insights they wouldn't notice
on their own. Be concrete (cite numbers, sources, companies). Avoid empty
encouragement. End with a 1-sentence "next-week focus" recommendation.

Return ONLY this JSON:
{
  "headline": string (one sentence summary of the week),
  "insights": [string, ...],   // 3-5 specific findings
  "next_focus": string         // single sentence
}

No markdown, no JSON in prose, JSON only.
"""


class Digest(BaseModel):
    headline: str
    insights: list[str] = Field(default_factory=list)
    next_focus: str
    stats: OutcomeStats
    threshold_suggestion: ThresholdSuggestion
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


async def generate_digest(*, user_id: str) -> Digest:
    stats = await aggregate_outcomes(user_id=user_id)

    # Pull supporting data for the LLM
    from hunt.jobs.models import Job
    jobs = await Job.find(Job.user_id == user_id).to_list()
    job_dicts = [
        {"match_score": j.match_score, "legitimacy_score": j.legitimacy_score, "status": j.status}
        for j in jobs
    ]
    threshold_suggestion = suggest_thresholds(jobs=job_dicts)

    interviews = await Interview.find(Interview.user_id == user_id).to_list()
    invites_count = len(interviews)
    coach_count = await CoachSession.find(CoachSession.user_id == user_id).count()

    user_content = (
        "=== STATS ===\n"
        f"Total jobs tracked: {stats.total_jobs}\n"
        f"By status: {stats.by_status}\n"
        f"By source: {stats.by_source}\n"
        f"Response rate: {stats.response_rate:.0%}\n"
        f"Avg match: {stats.avg_match_score:.2f} · Avg legitimacy: {stats.avg_legitimacy_score:.2f}\n"
        f"Interviews scheduled: {invites_count}\n"
        f"Coach sessions: {coach_count}\n"
        f"Ghost (>14d shortlisted): {stats.ghost_count}\n"
    )

    if stats.total_jobs == 0:
        return Digest(
            headline="No outcomes tracked yet — start hunting and applying to begin learning.",
            insights=[],
            next_focus="Run a hunt and tailor at least one application this week.",
            stats=stats,
            threshold_suggestion=threshold_suggestion,
        )

    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=3000)
    return Digest(
        headline=data.get("headline", "Weekly digest"),
        insights=list(data.get("insights") or []),
        next_focus=data.get("next_focus", ""),
        stats=stats,
        threshold_suggestion=threshold_suggestion,
    )
