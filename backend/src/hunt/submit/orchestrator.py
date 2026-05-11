"""Daily submission orchestrator.

Runs once per day (or on-demand via /submit/run). Pulls top-ranked shortlisted
jobs, gates each through safety rails, tailors via SP-3 flow, then routes the
artifact to the appropriate platform submitter.

Order of operations is tuned to minimize wasted work:
  1. kill_switch check (cheapest, sync I/O)
  2. active_hours check (no I/O)
  3. platform supported (no I/O)
  4. blacklist check (Mongo read)
  5. rate-limit reservation (Mongo atomic increment — pre-tailor so we don't
     waste an LLM call when at cap)
  6. tailor_with_critic (expensive — Anthropic calls)
  7. tier_router gates on critic verdict (≥0.80 required)
  8. Playwright session + platform submitter (the slow part)
  9. persist Application + emit events
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from hunt.apply.orchestrator import tailor_with_critic
from hunt.cockpit.bus import event_bus
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.submit.models import Application, SubmitStatus, SubmitTier
from hunt.submit.platforms.foundit import FounditSubmitter
from hunt.submit.platforms.indeed import IndeedSubmitter
from hunt.submit.platforms.linkedin import LinkedInEasyApplySubmitter
from hunt.submit.platforms.naukri import NaukriSubmitter
from hunt.submit.platforms.wellfound import WellfoundSubmitter
from hunt.submit.playwright_session import PlaywrightSession, human_delay
from hunt.submit.safety import rate_limiter
from hunt.submit.safety.blacklist import is_blacklisted
from hunt.submit.safety.kill_switch import is_killed
from hunt.submit.safety.scheduler import is_active
from hunt.submit.tier_router import SUBMIT_GATE_SCORE

if TYPE_CHECKING:
    from hunt.submit.platforms.base import PlatformSubmitter


# Platform registry. Each name maps to a submitter class.
SUBMITTER_REGISTRY: dict[str, type["PlatformSubmitter"]] = {
    "naukri": NaukriSubmitter,
    "indeed": IndeedSubmitter,
    "wellfound": WellfoundSubmitter,
    "foundit": FounditSubmitter,
    "linkedin": LinkedInEasyApplySubmitter,  # alias from job sources
    "linkedin_easy_apply": LinkedInEasyApplySubmitter,
}


@dataclass
class RunSummary:
    user_id: str
    target_total_today: int
    mode: str = "form_fill_only"
    candidates_considered: int = 0
    submitted: int = 0  # AUTO_SUBMIT mode: actually submitted
    prepared: int = 0  # FORM_FILL_ONLY mode: form filled, awaiting human click
    skipped_blacklist: int = 0
    skipped_kill_switch: int = 0
    skipped_active_hours: int = 0
    skipped_rate_limit: int = 0
    skipped_critic: int = 0
    skipped_no_submitter: int = 0
    failed: int = 0
    captcha_paused: set[str] | None = None

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "target_total_today": self.target_total_today,
            "mode": self.mode,
            "candidates_considered": self.candidates_considered,
            "submitted": self.submitted,
            "prepared": self.prepared,
            "skipped_blacklist": self.skipped_blacklist,
            "skipped_kill_switch": self.skipped_kill_switch,
            "skipped_active_hours": self.skipped_active_hours,
            "skipped_rate_limit": self.skipped_rate_limit,
            "skipped_critic": self.skipped_critic,
            "skipped_no_submitter": self.skipped_no_submitter,
            "failed": self.failed,
            "captcha_paused": sorted(self.captcha_paused or set()),
        }

    @property
    def total_completed(self) -> int:
        """Mode-agnostic count: prepared (form-fill) OR submitted (auto)."""
        return self.submitted + self.prepared


async def run_daily_submits(
    *,
    user_id: str,
    target_total_today: int = 100,
) -> RunSummary:
    from hunt.submit.platforms._shared import current_submit_mode

    mode = current_submit_mode()
    summary = RunSummary(
        user_id=user_id,
        target_total_today=target_total_today,
        mode=mode.value,
    )
    summary.captcha_paused = set()

    # Gate 0: global kill switch (rechecked per-job too, but early exit if set)
    killed, reason = await is_killed(user_id)
    if killed:
        await event_bus.emit(
            user_id=user_id,
            kind="submit_killed",
            agent="submitter",
            severity="block",
            summary=f"Daily submit halted: {reason}",
            payload={"reason": reason},
        )
        return summary

    # Over-fetch to allow filtering
    candidates = (
        await Job.find(
            Job.user_id == user_id,
            Job.status == "shortlisted",
        )
        .sort(-Job.rank_score)
        .limit(target_total_today * 3)
        .to_list()
    )
    summary.candidates_considered = len(candidates)

    if not candidates:
        await event_bus.emit(
            user_id=user_id,
            kind="submit_run_empty",
            agent="submitter",
            summary="No shortlisted jobs to submit",
            payload={},
        )
        return summary

    for job in candidates:
        if summary.total_completed >= target_total_today:
            break

        # Recheck kill switch on every iteration (user can flip mid-run)
        killed, reason = await is_killed(user_id)
        if killed:
            summary.skipped_kill_switch += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_killed",
                agent="submitter",
                severity="block",
                summary=f"Halt mid-run: {reason}",
                payload={"reason": reason},
            )
            break

        platform = (job.source or "").lower()

        # Skip platforms paused by captcha this run
        if platform in summary.captcha_paused:
            continue

        # Submitter must exist
        submitter_cls = SUBMITTER_REGISTRY.get(platform)
        if submitter_cls is None:
            summary.skipped_no_submitter += 1
            continue

        # Active hours
        ok, reason = is_active(platform)
        if not ok:
            summary.skipped_active_hours += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_outside_hours",
                agent="submitter",
                summary=f"{platform}: outside active hours",
                payload={"job_id": str(job.id), "platform": platform, "reason": reason},
            )
            continue

        # Blacklist (cheap, pre-tailor)
        if await is_blacklisted(user_id, job.company):
            summary.skipped_blacklist += 1
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=SubmitStatus.BLACKLISTED,
                skip_reason="blacklisted_pending_t3",
            )
            await event_bus.emit(
                user_id=user_id,
                kind="submit_blacklisted",
                agent="submitter",
                summary=f"Blacklist hit: {job.company}",
                payload={"job_id": str(job.id), "company": job.company},
            )
            continue

        # Rate-limit reservation (atomic; pre-tailor to avoid wasted LLM cost)
        reservation = await rate_limiter.check_and_reserve(user_id, platform)
        if not reservation.allowed:
            summary.skipped_rate_limit += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_rate_limited",
                agent="submitter",
                severity="warn",
                summary=f"{platform}: {reservation.reason} ({reservation.count_after}/{reservation.cap})",
                payload={
                    "job_id": str(job.id),
                    "platform": platform,
                    "used": reservation.count_after,
                    "cap": reservation.cap,
                },
            )
            continue

        # Expensive step: tailor + critic
        await event_bus.emit(
            user_id=user_id,
            kind="submit_attempt",
            agent="submitter",
            summary=f"Preparing {platform} submit for {job.company}",
            payload={"job_id": str(job.id), "platform": platform},
        )

        try:
            artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Tailor failed for {job.company}: {exc}",
                payload={"job_id": str(job.id), "error": str(exc)},
            )
            continue

        # Critic submit-gate
        verdict = artifact.critic_verdict
        if verdict.verdict != "pass" or verdict.score < SUBMIT_GATE_SCORE:
            summary.skipped_critic += 1
            await rate_limiter.release(reservation)
            status = (
                SubmitStatus.BLOCKED_BY_CRITIC
                if verdict.verdict == "block"
                else SubmitStatus.BLOCKED_BY_CRITIC
            )
            skip_reason = (
                "critic_block"
                if verdict.verdict == "block"
                else (
                    "critic_revise"
                    if verdict.verdict == "revise"
                    else "critic_score_below_submit_gate"
                )
            )
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=status,
                skip_reason=skip_reason,
                tailored_artifact_id=str(artifact.id),
            )
            await event_bus.emit(
                user_id=user_id,
                kind="submit_blocked_by_critic",
                agent="submitter",
                severity="warn",
                summary=f"Critic {verdict.verdict} ({verdict.score:.2f}) on {job.company}",
                payload={
                    "job_id": str(job.id),
                    "verdict": verdict.verdict,
                    "score": verdict.score,
                },
            )
            continue

        # Live submit
        submitter = submitter_cls()
        try:
            async with PlaywrightSession(user_id, platform) as page:
                result = await submitter.submit(
                    user_id=user_id, job=job, artifact=artifact, page=page
                )
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit error on {platform}: {exc}",
                payload={"job_id": str(job.id), "platform": platform, "error": str(exc)},
            )
            continue

        await _persist_result(
            user_id=user_id,
            job=job,
            artifact_id=str(artifact.id),
            result=result,
        )

        if result.status == SubmitStatus.SUBMITTED:
            summary.submitted += 1
            job.status = "applied"
            await job.save()
            await event_bus.emit(
                user_id=user_id,
                kind="submit_success",
                agent="submitter",
                summary=f"Applied to {job.company} via {platform}",
                payload={
                    "job_id": str(job.id),
                    "platform": platform,
                    "confirmation_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.READY_FOR_SUBMIT:
            summary.prepared += 1
            # Job stays in 'shortlisted'; user marks 'applied' via UI after they
            # actually click submit in the visible browser
            await event_bus.emit(
                user_id=user_id,
                kind="submit_ready",
                agent="submitter",
                summary=f"Form filled for {job.company} via {platform}; awaiting your click",
                payload={
                    "job_id": str(job.id),
                    "platform": platform,
                    "form_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.CAPTCHA:
            summary.captcha_paused.add(platform)
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_captcha",
                agent="submitter",
                severity="warn",
                summary=f"Captcha on {platform}: pausing this platform for run",
                payload={"job_id": str(job.id), "platform": platform},
            )
        else:
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit failed on {platform}: {result.error}",
                payload={
                    "job_id": str(job.id),
                    "platform": platform,
                    "error": result.error,
                },
            )

        # Humanlike pause between submits
        await human_delay()

    log.info("submit_run_complete", **summary.to_dict())
    return summary


async def _persist_skip(
    *,
    user_id: str,
    job: Job,
    tier: SubmitTier,
    status: SubmitStatus,
    skip_reason: str,
    tailored_artifact_id: str | None = None,
) -> Application:
    doc = Application(
        user_id=user_id,
        job_id=str(job.id),
        tailored_artifact_id=tailored_artifact_id,
        tier=tier.value,
        status=status.value,
        platform=(job.source or "").lower(),
        skip_reason=skip_reason,
    )
    await doc.insert()
    return doc


async def _persist_result(
    *,
    user_id: str,
    job: Job,
    artifact_id: str,
    result,
) -> Application:
    from datetime import datetime, timezone

    doc = Application(
        user_id=user_id,
        job_id=str(job.id),
        tailored_artifact_id=artifact_id,
        tier=SubmitTier.T1_AUTO.value,
        status=result.status.value,
        platform=result.platform,
        error=result.error,
        screening_answers=result.screening_answers or None,
        confirmation_url=result.confirmation_url,
        confirmation_screenshot_path=result.confirmation_screenshot_path,
        submitted_at=datetime.now(timezone.utc)
        if result.status == SubmitStatus.SUBMITTED
        else None,
    )
    await doc.insert()
    return doc


async def attempt_single(
    *,
    user_id: str,
    job_id: str,
    artifact_id: str | None = None,
) -> Application | None:
    """Single-job submit hook for the `tailor → critic → submit` chain from
    apply/orchestrator.py (when `submit_after_pass=True`).

    Returns the persisted Application or None if rejected pre-submit.
    """
    from beanie import PydanticObjectId

    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        return None

    platform = (job.source or "").lower()
    submitter_cls = SUBMITTER_REGISTRY.get(platform)
    if submitter_cls is None:
        return await _persist_skip(
            user_id=user_id,
            job=job,
            tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED,
            skip_reason="no_submitter",
            tailored_artifact_id=artifact_id,
        )

    # Walk the same gates as the daily loop
    killed, _ = await is_killed(user_id)
    if killed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.KILL_SWITCHED, skip_reason="kill_switch",
            tailored_artifact_id=artifact_id,
        )

    ok, _ = is_active(platform)
    if not ok:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.OUTSIDE_HOURS, skip_reason="outside_active_hours",
            tailored_artifact_id=artifact_id,
        )

    if await is_blacklisted(user_id, job.company):
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.BLACKLISTED, skip_reason="blacklisted_pending_t3",
            tailored_artifact_id=artifact_id,
        )

    reservation = await rate_limiter.check_and_reserve(user_id, platform)
    if not reservation.allowed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.RATE_LIMITED, skip_reason=reservation.reason,
            tailored_artifact_id=artifact_id,
        )

    # If artifact_id is None, tailor now
    if artifact_id is None:
        artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
        artifact_id = str(artifact.id)
    else:
        from hunt.apply.models import TailoredArtifact
        artifact = await TailoredArtifact.get(PydanticObjectId(artifact_id))
        if artifact is None:
            await rate_limiter.release(reservation)
            return None

    submitter = submitter_cls()
    try:
        async with PlaywrightSession(user_id, platform) as page:
            result = await submitter.submit(
                user_id=user_id, job=job, artifact=artifact, page=page
            )
    except Exception as exc:  # noqa: BLE001
        await rate_limiter.release(reservation)
        from datetime import datetime, timezone

        doc = Application(
            user_id=user_id,
            job_id=str(job.id),
            tailored_artifact_id=artifact_id,
            tier=SubmitTier.T1_AUTO.value,
            status=SubmitStatus.FAILED.value,
            platform=platform,
            error=f"{type(exc).__name__}: {exc}",
            attempted_at=datetime.now(timezone.utc),
        )
        await doc.insert()
        return doc

    return await _persist_result(
        user_id=user_id, job=job, artifact_id=artifact_id, result=result
    )
