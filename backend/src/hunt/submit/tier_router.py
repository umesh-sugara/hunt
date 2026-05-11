"""Decide submission tier for a (job, critic_verdict) pair.

Routing is a strict ordered decision tree — first match wins.

Critic gates (any non-pass blocks submission):
  1. critic.verdict == "block"              → SKIP, "critic_block"
  2. critic.verdict == "revise"             → SKIP, "critic_revise"
  3. critic.score < SUBMIT_GATE_SCORE       → SKIP, "critic_score_below_submit_gate"

Blacklist gate:
  4. company is blacklisted                 → SKIP, "blacklisted_pending_t3"
     (will become T3_WARM_DM once SP-13 ships the warm-DM path)

Platform routing (by job.source):
  5. T1_PLATFORMS (auto-submit)             → T1_AUTO
  6. T2_PLATFORMS (form-fill, SP-13)        → SKIP, "t2_pending"
  7. no submitter for source                → SKIP, "no_submitter"
"""
from __future__ import annotations

from dataclasses import dataclass

from hunt.apply.models import CriticVerdict
from hunt.jobs.models import Job
from hunt.submit.models import SubmitTier
from hunt.submit.safety.blacklist import is_blacklisted

SUBMIT_GATE_SCORE = 0.80

T1_PLATFORMS: frozenset[str] = frozenset(
    {
        "naukri",
        "indeed",
        "wellfound",
        "foundit",
        "linkedin_easy_apply",
        "linkedin",  # alias for the SP-3 linkedin_public source
    }
)

T2_PLATFORMS: frozenset[str] = frozenset(
    {
        "workday",
        "greenhouse",
        "lever",
        "ashby",
        "yc_waas",
    }
)


@dataclass(frozen=True)
class TierDecision:
    tier: SubmitTier
    platform: str
    reason: str = ""


async def route(
    *,
    user_id: str,
    job: Job,
    critic_verdict: CriticVerdict,
) -> TierDecision:
    platform = (job.source or "").lower()

    # Critic gates
    if critic_verdict.verdict == "block":
        return TierDecision(SubmitTier.SKIP, platform, "critic_block")
    if critic_verdict.verdict == "revise":
        return TierDecision(SubmitTier.SKIP, platform, "critic_revise")
    if critic_verdict.score < SUBMIT_GATE_SCORE:
        return TierDecision(
            SubmitTier.SKIP, platform, "critic_score_below_submit_gate"
        )

    # Blacklist gate (becomes T3 once warm-DM ships in SP-13)
    if await is_blacklisted(user_id, job.company):
        return TierDecision(SubmitTier.SKIP, platform, "blacklisted_pending_t3")

    # Platform routing
    if platform in T1_PLATFORMS:
        return TierDecision(SubmitTier.T1_AUTO, platform)
    if platform in T2_PLATFORMS:
        return TierDecision(SubmitTier.SKIP, platform, "t2_pending")

    return TierDecision(SubmitTier.SKIP, platform, "no_submitter")
