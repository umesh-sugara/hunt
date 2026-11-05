"""Decide submission tier for a (job, critic_verdict) pair.

Routing is a strict ordered decision tree — first match wins.

Critic gates (any non-pass blocks submission):
  1. critic.verdict == "block"              → SKIP, "critic_block"
  2. critic.verdict == "revise"             → SKIP, "critic_revise"
  3. critic.score < SUBMIT_GATE_SCORE       → SKIP, "critic_score_below_submit_gate"

Blacklist gate:
  4. company is blacklisted                 → SKIP, "blacklisted_pending_t3"
     (will become T3_WARM_DM once SP-13 ships the warm-DM path)

Level gate (after destination check, before platform routing):
  5. (only with LEVEL_GATE_ENABLED) JD asks > 5 years, or title is staff/principal/architect/scientist/level 4+,
     or a pre-sales role asking 5+ years   → HUMAN_REVIEW, "level_mismatch: <why>"
     (a person decides; nothing is auto-skipped or auto-submitted at the wrong level)

Platform routing (by job.source):
  6. T1_PLATFORMS (auto-submit)             → T1_AUTO
  7. T2_PLATFORMS (form-fill, SP-13)        → SKIP, "t2_pending"
  8. no submitter for source                → SKIP, "no_submitter"
"""
from __future__ import annotations

from dataclasses import dataclass

from hunt.apply.models import CriticVerdict
from hunt.apply.tailor import analyze_jd
from hunt.config import get_settings
from hunt.jobs.models import Job
from hunt.submit.models import SubmitTier
from hunt.submit.safety.blacklist import is_blacklisted

SUBMIT_GATE_SCORE = 0.80

# Level gate: roles above the candidate's level go to a human instead of the auto path.
LEVEL_MAX_YEARS = 5
LEVEL_SENIORITIES: frozenset[str] = frozenset({"staff", "principal", "architect", "scientist"})
LEVEL_MIN_LEVEL = 4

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


def level_gate_enabled() -> bool:
    return get_settings().level_gate_enabled


def level_mismatch_reason(job, persona_years: float | None = None) -> str | None:
    """Why this JD is above the candidate's level, or None. Prefers the Job's stored JD read.
    Always None while LEVEL_GATE_ENABLED is off: level then only lowers the job's rank."""
    if not level_gate_enabled():
        return None
    profile = analyze_jd(getattr(job, "title", "") or "", getattr(job, "description", "") or "")
    years = getattr(job, "years_required", None)
    years = profile.years_required if years is None else years
    seniority = getattr(job, "seniority", None) or profile.seniority
    family = getattr(job, "role_family", None) or profile.role_family
    reasons: list[str] = []
    if years is not None and years > LEVEL_MAX_YEARS:
        reasons.append(f"JD asks {years}+ years")
    elif family == "solutions_fde" and years is not None and years >= LEVEL_MAX_YEARS:
        reasons.append(f"pre-sales role asks {years}+ years")
    if seniority in LEVEL_SENIORITIES:
        reasons.append(f"{seniority} level")
    if profile.level is not None and profile.level >= LEVEL_MIN_LEVEL:
        reasons.append(f"level {profile.level}")
    if not reasons:
        return None
    if persona_years is not None:
        reasons.append(f"candidate has ~{persona_years:.1f} years")
    return "level_mismatch: " + "; ".join(reasons)


async def route(
    *,
    user_id: str,
    job: Job,
    critic_verdict: CriticVerdict,
    persona_years: float | None = None,
) -> TierDecision:
    platform = (job.source or "").lower()
    from hunt.submit.platforms import hosted_ats_platform
    hosted = hosted_ats_platform(job.url)
    destination_mismatch = platform in ('greenhouse','lever','ashby','workday') and hosted != platform
    if hosted and not destination_mismatch:
        platform = hosted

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
    if destination_mismatch:
        return TierDecision(SubmitTier.SKIP, platform, "ats_destination_mismatch")
    # Level gate: above-level roles go to a person, with the reason, never to auto-submit.
    level_reason = level_mismatch_reason(job, persona_years)
    if level_reason:
        return TierDecision(SubmitTier.HUMAN_REVIEW, platform, level_reason)
    if platform in T1_PLATFORMS:
        return TierDecision(SubmitTier.T1_AUTO, platform)
    if platform in T2_PLATFORMS:
        if platform in ('greenhouse', 'lever', 'ashby', 'workday') and hosted_ats_platform(job.url) == platform:
            return TierDecision(SubmitTier.T2_FORM, platform)
        return TierDecision(SubmitTier.SKIP, platform, "t2_pending")

    return TierDecision(SubmitTier.SKIP, platform, "no_submitter")
