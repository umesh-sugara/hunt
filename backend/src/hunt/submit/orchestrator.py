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
  8. review gate: a review-first platform parks the packet for approval
     (submit/review.py); a trusted platform continues
  9. Playwright session + platform submitter (the slow part)
 10. persist Application + emit events
"""
from __future__ import annotations

import asyncio
from uuid import uuid4
from pymongo.errors import DuplicateKeyError

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from hunt.apply.orchestrator import tailor_with_critic
from hunt.apply.tailor import persona_total_years
from hunt.apply.pdf import ensure_resume_pdf
from hunt.cockpit.bus import event_bus
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.repo import PersonaRepo
from hunt.submit.models import Application, SubmitStatus, SubmitTier
from hunt.submit.platforms.foundit import FounditSubmitter
from hunt.submit.platforms.indeed import IndeedSubmitter
from hunt.submit.platforms.linkedin import LinkedInEasyApplySubmitter
from hunt.submit.platforms.naukri import NaukriSubmitter
from hunt.submit.platforms.wellfound import WellfoundSubmitter
from hunt.submit.platforms import GreenhouseSubmitter, LeverSubmitter, AshbySubmitter, WorkdaySubmitter, hosted_ats_platform
from hunt.submit.playwright_session import PlaywrightSession, human_delay
from hunt.submit.review import (
    TRUSTED_AUTO,
    already_reviewed,
    get_owned,
    platform_phase,
    record_packet,
)
from hunt.submit.safety import rate_limiter
from hunt.submit.safety.blacklist import applied_in_ledger, is_blacklisted
from hunt.submit.safety.kill_switch import is_killed
from hunt.submit.safety.scheduler import is_active
from hunt.submit.tier_router import SUBMIT_GATE_SCORE, level_mismatch_reason

if TYPE_CHECKING:
    from hunt.submit.platforms.base import PlatformSubmitter


# Platform registry. Each name maps to a submitter class.
SUBMITTER_REGISTRY: dict[str, type["PlatformSubmitter"]] = {
    "workday": WorkdaySubmitter,
    "greenhouse": GreenhouseSubmitter,
    "lever": LeverSubmitter,
    "ashby": AshbySubmitter,
    "naukri": NaukriSubmitter,
    "indeed": IndeedSubmitter,
    "wellfound": WellfoundSubmitter,
    "foundit": FounditSubmitter,
    "linkedin": LinkedInEasyApplySubmitter,  # alias from job sources
    "linkedin_easy_apply": LinkedInEasyApplySubmitter,
}


def _persona_years(user_id: str) -> float | None:
    """Persona total years for the level-gate reason text; never blocks the run if the persona is unavailable."""
    try:
        return persona_total_years(PersonaRepo(user_id).fetch())
    except Exception:  # noqa: BLE001 — the gate itself does not depend on this number
        return None


def resolve_submit_platform(source: str, url: str) -> str | None:
    """Resolve submission destination while retaining discovery provenance."""
    from urllib.parse import urlsplit

    if not isinstance(url, str) or any(ord(c) < 32 or ord(c) == 127 for c in url):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        _ = parsed.port  # validate malformed ports too
        if parsed.scheme not in ("http", "https") or not host or parsed.username is not None or parsed.password is not None:
            return None
    except ValueError:
        return None
    platform = (source or "").strip().lower()
    hosted = hosted_ats_platform(url)
    if hosted:
        return hosted if platform not in ('greenhouse', 'lever', 'ashby', 'workday') or platform == hosted else None
    if platform in ('greenhouse', 'lever', 'ashby', 'workday'):
        return None
    if platform in SUBMITTER_REGISTRY:
        return "linkedin_easy_apply" if platform == "linkedin" else platform
    domains = {
        "linkedin.com": "linkedin_easy_apply", "naukri.com": "naukri",
        "indeed.com": "indeed", "wellfound.com": "wellfound", "foundit.in": "foundit",
    }
    host = host.lower()
    for domain, destination in domains.items():
        if host == domain or host.endswith("." + domain):
            return destination
    return None


@dataclass
class RunSummary:
    user_id: str
    target_total_today: int
    mode: str = "form_fill_only"
    candidates_considered: int = 0
    submitted: int = 0  # AUTO_SUBMIT mode: actually submitted
    prepared: int = 0  # FORM_FILL_ONLY mode: form filled, awaiting human click
    skipped_blacklist: int = 0
    skipped_duplicate: int = 0  # already applied outside HUNT (outreach ledger)
    skipped_kill_switch: int = 0
    skipped_active_hours: int = 0
    skipped_rate_limit: int = 0
    skipped_critic: int = 0
    provider_limited: bool = False
    skipped_no_submitter: int = 0
    queued_for_review: int = 0  # review-first platform: packet parked for approval
    skipped_in_review: int = 0  # job already has a pending/rejected packet
    skipped_level: int = 0  # level_mismatch: routed to a human, not tailored or submitted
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
            "skipped_duplicate": self.skipped_duplicate,
            "skipped_kill_switch": self.skipped_kill_switch,
            "skipped_active_hours": self.skipped_active_hours,
            "skipped_rate_limit": self.skipped_rate_limit,
            "skipped_critic": self.skipped_critic,
            "skipped_no_submitter": self.skipped_no_submitter,
            "queued_for_review": self.queued_for_review,
            "skipped_in_review": self.skipped_in_review,
            "skipped_level": self.skipped_level,
            "failed": self.failed,
            "captcha_paused": sorted(self.captcha_paused or set()),
        }

    @property
    def total_completed(self) -> int:
        """Mode-agnostic count: prepared (form-fill) OR submitted (auto)."""
        return self.submitted + self.prepared


async def _flagged_job_ids(user_id: str) -> list:
    """Job ids that already have a NEEDS_HUMAN_REVIEW application: a person owns the decision, so the daily
    loop must not spend candidate-window slots on them."""
    from beanie import PydanticObjectId
    rows = await Application.find(
        Application.user_id == user_id,
        Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
    ).to_list()
    ids = []
    for row in rows:
        try:
            ids.append(PydanticObjectId(row.job_id))
        except Exception:
            continue
    return ids


# LLM provider errors that say "later", never "this job is bad".
_PROVIDER_LIMIT_ERRORS = {"ResourceExhausted", "ServiceUnavailable", "TooManyRequests", "DeadlineExceeded",
                          "RateLimitError", "InternalServerError", "OverloadedError", "APIConnectionError",
                          "LLMBridgeTimeout"}

# Outcomes a continuous cycle must not retry on its own: they need a person or are final.
_SETTLED_STATUSES = ["blacklisted", "duplicate", "failed", "blocked_by_critic", "captcha", "needs_human_review",
                     "awaiting_review", "ready_for_submit"]


REQUEUED_STATUS = "requeued"  # a blocked_by_critic row released for another attempt; kept for history


async def requeue_blocked_by_critic(user_id: str, since: "datetime") -> int:
    """Make jobs the critic blocked at/after `since` eligible for the next cycle again.

    blocked_by_critic stays settled so a bad job is not retried in a loop; this is the explicit,
    operator-triggered release. The Application row is relabelled (not deleted) so history stays,
    and only rows that provably never submitted anything are touched. Returns the rows changed.
    """
    from datetime import timezone

    since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    result = await Application.get_motor_collection().update_many(
        {"user_id": user_id, "status": SubmitStatus.BLOCKED_BY_CRITIC.value,
         "submission_certainty": "not_submitted", "active_claim": {"$ne": True},
         "attempted_at": {"$gte": since}},
        [{"$set": {"status": REQUEUED_STATUS,
                   "skip_reason": {"$concat": ["requeued:", {"$ifNull": ["$skip_reason", "critic"]}]}}}],
    )
    return result.modified_count


def _human_flag_reason(verdict) -> str | None:
    """Skip reason when the critic flagged a pass for a person (level/seniority mismatch), else None.
    Same rule as apply/orchestrator.py: anything flagged for a person is never auto-submitted."""
    flags = [f for f in (getattr(verdict, "flags_for_human", None) or []) if str(f).strip()]
    return f"critic_flags_for_human:{flags[0]}" if flags else None


def _in_outreach_ledger(job: Job) -> bool:
    from pathlib import Path

    from hunt.config import get_settings

    configured = get_settings().outreach_ledger_path
    return applied_in_ledger(getattr(job, "company", "") or "", getattr(job, "title", "") or "",
                             path=Path(configured) if configured else None)


async def _attempted_job_ids(user_id: str) -> list:
    """Jobs whose history already blocks a new attempt (held claim, possibly submitted, or a settled
    outcome). Excluding them up front keeps them from eating the candidate window every cycle."""
    from beanie import PydanticObjectId
    raw = await Application.get_motor_collection().distinct("job_id", {
        "user_id": user_id,
        "$or": [{"active_claim": True}, {"submission_certainty": {"$ne": "not_submitted"}},
                {"status": {"$in": _SETTLED_STATUSES}}],
    })
    ids = []
    for value in raw:
        try:
            ids.append(PydanticObjectId(value))
        except Exception:
            continue
    return ids


async def run_daily_submits(
    *,
    user_id: str,
    target_total_today: int = 100,
    prepare_only: bool = False,
    admitted_job_ids: list[str] | None = None,
    guard=None,
) -> RunSummary:
    from beanie import PydanticObjectId
    if prepare_only and admitted_job_ids is None:
        raise ValueError("scheduled preparation requires explicit shortlisted job IDs")
    admitted_ids = None if admitted_job_ids is None else [PydanticObjectId(value) for value in admitted_job_ids]
    from hunt.submit.platforms._shared import current_submit_mode

    mode = current_submit_mode()
    summary = RunSummary(
        user_id=user_id,
        target_total_today=target_total_today,
        mode=mode.value,
    )
    summary.captcha_paused = set()
    persona_years = _persona_years(user_id)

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
    query = Job.find(
            Job.user_id == user_id,
            Job.status == "shortlisted",
        )
    if admitted_ids is not None:
        query = query.find({"_id": {"$in": admitted_ids}})
    flagged_ids = await _flagged_job_ids(user_id)
    if not prepare_only:
        flagged_ids = flagged_ids + await _attempted_job_ids(user_id)
    if flagged_ids:
        query = query.find({"_id": {"$nin": flagged_ids}})
    candidates = (
        await query.sort(-Job.rank_score)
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
        if guard: await guard()
        # Queued packets count toward the target so review-first mode doesn't
        # tailor 3x the day's target in LLM calls.
        if summary.total_completed + summary.queued_for_review >= target_total_today:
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

        platform = resolve_submit_platform(job.source, job.url)

        # Submitter must exist
        submitter_cls = SUBMITTER_REGISTRY.get(platform)
        if submitter_cls is None:
            summary.skipped_no_submitter += 1
            continue
        submit_platform = getattr(submitter_cls, "platform_name", platform)

        # Skip platforms paused by captcha this run
        if submit_platform in summary.captcha_paused:
            continue

        # Active hours
        ok, reason = is_active(submit_platform)
        if not ok:
            summary.skipped_active_hours += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_outside_hours",
                agent="submitter",
                summary=f"{submit_platform}: outside active hours",
                payload={"job_id": str(job.id), "platform": submit_platform, "reason": reason},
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

        # Already applied outside HUNT (outreach ledger): never apply to the same role twice
        if _in_outreach_ledger(job):
            summary.skipped_duplicate += 1
            already = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.DUPLICATE.value,
            )
            if already is not None:
                continue
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=SubmitStatus.DUPLICATE,
                skip_reason="already_applied_ledger",
            )
            continue

        # Level gate (cheap, pre-tailor): above-level roles go to a person, never to the auto path
        level_reason = level_mismatch_reason(job, persona_years)
        if level_reason:
            summary.skipped_level += 1
            already_flagged = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
            )
            if already_flagged is None:
                await _persist_skip(
                    user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                    status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=level_reason,
                )
                await event_bus.emit(
                    user_id=user_id, kind="submit_level_mismatch", agent="submitter", severity="warn",
                    summary=f"Needs your decision: {job.title} @ {job.company} ({level_reason})",
                    payload={"job_id": str(job.id), "reason": level_reason},
                )
            continue

        # Already in the review queue (pending, rejected or sent back for edits)
        if await already_reviewed(user_id, str(job.id)):
            summary.skipped_in_review += 1
            continue

        # Rate-limit reservation (atomic; pre-tailor to avoid wasted LLM cost)
        reservation = await rate_limiter.check_and_reserve(user_id, submit_platform)
        if not reservation.allowed:
            summary.skipped_rate_limit += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_rate_limited",
                agent="submitter",
                severity="warn",
                summary=f"{submit_platform}: {reservation.reason} ({reservation.count_after}/{reservation.cap})",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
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
            summary=f"Preparing {submit_platform} submit for {job.company}",
            payload={"job_id": str(job.id), "platform": submit_platform},
        )

        try:
            artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
            if guard: await guard()
        except asyncio.CancelledError:
            await rate_limiter.release(reservation)
            raise
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
                # Quota or outage, not this job's fault: leave the job queued and stop this cycle's
                # tailoring; the next cycle tries again.
                log.warning("submit_paused_provider_limit", user_id=user_id, error=type(exc).__name__)
                summary.provider_limited = True
                break
            if not prepare_only:  # record it, or the next cycle tailors the same job again
                await _persist_skip(user_id=user_id, job=job, tier=SubmitTier.SKIP, status=SubmitStatus.FAILED,
                                    skip_reason=f"tailor_failed:{type(exc).__name__}")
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
        if verdict.verdict != "pass" or not verdict.score >= SUBMIT_GATE_SCORE:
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

        # Review gate: until this platform has earned trust, park the packet
        if prepare_only or await platform_phase(user_id, submit_platform) != TRUSTED_AUTO:
            await rate_limiter.release(reservation)
            if prepare_only:
                if guard: await guard()
                current_job = await Job.get(job.id)
                if (artifact.user_id != user_id or artifact.job_id != str(job.id)
                    or current_job is None or current_job.user_id != user_id
                    or current_job.status != "shortlisted"
                    or (current_job.source, current_job.url, current_job.title, current_job.company, current_job.description)
                       != (job.source, job.url, job.title, job.company, job.description)):
                    summary.failed += 1
                    await event_bus.emit(user_id=user_id, kind="submit_failed", agent="submitter",
                        severity="warn", summary="Selected job or packet changed during preparation",
                        payload={"job_id": str(job.id), "error": "packet_context_changed"})
                    continue
                if guard:
                    history = await Application.find({"user_id": user_id, "job_id": str(job.id)}).to_list()
                    if _history_blocks(history):
                        summary.skipped_in_review += 1
                        continue
                try:
                    await ensure_resume_pdf(artifact)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    summary.failed += 1
                    await event_bus.emit(user_id=user_id, kind="submit_failed", agent="submitter",
                        severity="warn", summary=f"Packet PDF failed for {job.company}",
                        payload={"job_id": str(job.id), "error": type(exc).__name__})
                    continue
            if guard: await guard()
            review = await record_packet(
                user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, status="pending",
            )
            summary.queued_for_review += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_review_queued",
                agent="submitter",
                summary=f"Resume packet for {job.company} ({submit_platform}) waiting for your review",
                payload={"job_id": str(job.id), "platform": submit_platform, "review_id": str(review.id)},
            )
            continue

        # Human-flag gate: a pass the critic flagged for a person is never auto-submitted
        flag_reason = _human_flag_reason(verdict)
        if flag_reason:
            summary.skipped_level += 1
            await rate_limiter.release(reservation)
            await _persist_skip(
                user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=flag_reason,
                tailored_artifact_id=str(artifact.id),
            )
            await event_bus.emit(
                user_id=user_id, kind="submit_level_mismatch", agent="submitter", severity="warn",
                summary=f"Needs your decision: {job.title} @ {job.company} ({flag_reason})",
                payload={"job_id": str(job.id), "reason": flag_reason},
            )
            continue

        # Live submit
        try:
            result = await _execute_packet(user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, submitter_cls=submitter_cls)
            if result is None:
                await rate_limiter.release(reservation)
                summary.skipped_in_review += 1
                continue
        except asyncio.CancelledError:
            await rate_limiter.release(reservation)
            raise
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit error on {submit_platform}: {exc}",
                payload={"job_id": str(job.id), "platform": submit_platform, "error": str(exc)},
            )
            continue

        if result.status in (SubmitStatus.SUBMITTED, SubmitStatus.READY_FOR_SUBMIT):
            # Audit trail for packets that went out without a human look
            await record_packet(
                user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, status="auto",
            )

        if result.status == SubmitStatus.SUBMITTED:
            summary.submitted += 1
            job.status = "applied"
            await Job.get_motor_collection().update_one({"_id": job.id, "user_id": user_id}, {"$set": {"status": "applied"}})
            await event_bus.emit(
                user_id=user_id,
                kind="submit_success",
                agent="submitter",
                summary=f"Applied to {job.company} via {platform}",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "confirmation_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.READY_FOR_SUBMIT:
            if result.error == "handoff_timeout":
                await rate_limiter.release(reservation)
            summary.prepared += 1
            # Job stays in 'shortlisted'; user marks 'applied' via UI after they
            # actually click submit in the visible browser
            await event_bus.emit(
                user_id=user_id,
                kind="submit_ready",
                agent="submitter",
                summary=(f"Form prepared for {job.company}; handoff expired without confirmation"
                         if result.error == "handoff_timeout" else
                         f"Form prepared for {job.company} via {platform}; no submission confirmed"),
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "form_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.CAPTCHA:
            summary.captcha_paused.add(submit_platform)
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_captcha",
                agent="submitter",
                severity="warn",
                summary=f"Captcha on {submit_platform}: pausing this platform for run",
                payload={"job_id": str(job.id), "platform": submit_platform},
            )
        else:
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit failed on {submit_platform}: {result.error}",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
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
    review_id: str | None = None,
    retry_of: str | None = None,
) -> Application:
    doc = Application(
        user_id=user_id,
        job_id=str(job.id),
        tailored_artifact_id=tailored_artifact_id,
        review_id=review_id, retry_of=retry_of, submission_certainty="not_submitted",
        tier=tier.value,
        status=status.value,
        platform=resolve_submit_platform(job.source, job.url) or (job.source or "").lower(),
        skip_reason=skip_reason,
    )
    await doc.insert()
    return doc


def _history_blocks(history, retry_of: str | None = None) -> bool:
    """All history matters: a newer safe skip cannot hide an uncertain attempt."""
    return any(
        row.active_claim or row.submission_certainty != "not_submitted"
        or (row.retry_started and not row.retry_child_id
            and not any(getattr(child, "retry_of", None) == str(row.id) for child in history)
            and str(row.id) != retry_of)
        for row in history
    )


async def _persist_result(*, claim: Application, result) -> Application:
    certainty = "submitted" if result.status == SubmitStatus.SUBMITTED else "unknown"
    updates = {
        "status": result.status.value, "error": result.error,
        "screening_answers": result.screening_answers or None,
        "confirmation_url": result.confirmation_url,
        "confirmation_screenshot_path": result.confirmation_screenshot_path,
        "submission_certainty": certainty, "active_claim": True,
    }
    from datetime import datetime, timezone
    if certainty == "submitted": updates["submitted_at"] = datetime.now(timezone.utc)
    result_update = await Application.get_motor_collection().update_one(
        {"_id": claim.id, "attempt_token": claim.attempt_token, "active_claim": True},
        {"$set": updates},
    )
    if result_update.modified_count != 1:
        raise RuntimeError("Attempt claim no longer owned")
    for key, value in updates.items(): setattr(claim, key, value)
    return claim


async def _execute_packet(*, user_id: str, job, artifact, platform: str, submitter_cls,
                          review_id: str | None = None, retry_of: str | None = None) -> Application | None:
    """One durable admission shared by daily, approval and explicit retry paths."""
    current_job = await Job.get(job.id)
    if (current_job is None or current_job.user_id != user_id or current_job.status != "shortlisted"
            or any(getattr(current_job, field, None) != getattr(job, field, None)
                   for field in ("source", "url", "title", "company"))):
        return None
    history = await Application.find({"user_id": user_id, "job_id": str(job.id)}).to_list()
    if _history_blocks(history, retry_of): return None
    claim = Application(user_id=user_id, job_id=str(job.id), tailored_artifact_id=str(artifact.id),
        review_id=review_id, retry_of=retry_of, attempt_token=uuid4().hex, active_claim=True,
        submission_certainty="unknown", tier=(SubmitTier.T2_FORM.value if platform in ('greenhouse', 'lever', 'ashby', 'workday') else SubmitTier.T1_AUTO.value),
        status=SubmitStatus.PENDING.value, platform=platform)
    try:
        await claim.insert()
    except DuplicateKeyError:
        return None
    entered = False
    async def mark_failure(error: str):
        updates = {"status": SubmitStatus.FAILED.value, "error": error,
                   "submission_certainty": "unknown" if entered else "not_submitted",
                   "active_claim": entered}
        written = await Application.get_motor_collection().update_one(
            {"_id": claim.id, "attempt_token": claim.attempt_token, "status": "pending"},
            {"$set": updates})
        if written.modified_count != 1:
            authoritative = await Application.get(claim.id)
            if authoritative is None:
                raise RuntimeError("Attempt claim missing")
            for key in (*updates, "submitted_at"):
                setattr(claim, key, getattr(authoritative, key))
            return
        for key, value in updates.items(): setattr(claim, key, value)
    try:
        await ensure_resume_pdf(artifact)
        async with PlaywrightSession(user_id, platform) as page:
            entered = True
            result = await submitter_cls().submit(user_id=user_id, job=job, artifact=artifact, page=page)
        return await _persist_result(claim=claim, result=result)
    except asyncio.CancelledError:
        # Claim remains held even if the bounded cleanup cannot reach Mongo.
        try:
            await asyncio.shield(asyncio.wait_for(mark_failure("Attempt cancelled"), timeout=3))
        except Exception:
            pass
        raise
    except Exception as exc:
        if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
            # An LLM quota or bridge timeout while filling the form (screening answers) comes before
            # Submit is pressed, so nothing was sent: drop the claim and leave the job queued.
            await Application.get_motor_collection().delete_one(
                {"_id": claim.id, "attempt_token": claim.attempt_token, "status": "pending"})
            log.warning("submit_paused_provider_limit", job_id=str(job.id), error=type(exc).__name__)
            return None
        await mark_failure(f"Attempt failed ({type(exc).__name__})")
        return claim


async def attempt_single(
    *,
    user_id: str,
    job_id: str,
    artifact_id: str | None = None,
    review_id: str | None = None,
    retry_of: str | None = None,
) -> Application | None:
    """Single-job submit hook for the `tailor → critic → submit` chain from
    apply/orchestrator.py (when `submit_after_pass=True`), and for packets the
    user approved in the review queue (`review_id`).

    Returns the persisted Application or None if rejected pre-submit.
    """
    from beanie import PydanticObjectId

    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        return None

    platform = resolve_submit_platform(job.source, job.url)
    submitter_cls = SUBMITTER_REGISTRY.get(platform)
    if submitter_cls is None:
        return await _persist_skip(
            user_id=user_id,
            job=job,
            tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED,
            skip_reason="no_submitter",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    submit_platform = getattr(submitter_cls, "platform_name", platform)

    # Walk the same gates as the daily loop
    killed, _ = await is_killed(user_id)
    if killed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.KILL_SWITCHED, skip_reason="kill_switch",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    ok, _ = is_active(submit_platform)
    if not ok:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.OUTSIDE_HOURS, skip_reason="outside_active_hours",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    if await is_blacklisted(user_id, job.company):
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.BLACKLISTED, skip_reason="blacklisted_pending_t3",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Already applied outside HUNT (outreach ledger): no approval or retry exempts it.
    if _in_outreach_ledger(job):
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.DUPLICATE, skip_reason="already_applied_ledger",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Level gate: above-level roles stop here for a person to decide (before any reservation or
    # tailoring). A packet a person already approved in the review queue (review_id) is exempt.
    if review_id is None:
        level_reason = level_mismatch_reason(job, _persona_years(user_id))
        if level_reason:
            existing = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
            )
            if existing is not None:
                return existing   # already waiting on a person: never write a second row
            return await _persist_skip(
                user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=level_reason,
                tailored_artifact_id=artifact_id, retry_of=retry_of,
            )

    reservation = await rate_limiter.check_and_reserve(user_id, submit_platform)
    if not reservation.allowed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.RATE_LIMITED, skip_reason=reservation.reason,
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Resolve and validate the exact packet before review or browser work.
    try:
        if artifact_id is None:
            artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
            artifact_id = str(artifact.id)
        else:
            from hunt.apply.models import TailoredArtifact
            artifact = await TailoredArtifact.get(PydanticObjectId(artifact_id))
    except Exception:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="artifact_resolution_failed",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    if artifact is None or artifact.user_id != user_id or artifact.job_id != str(job.id):
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="artifact_identity_mismatch",
        )
    verdict = artifact.critic_verdict
    if verdict.verdict != "pass" or not verdict.score >= SUBMIT_GATE_SCORE:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.BLOCKED_BY_CRITIC, skip_reason="critic_submit_gate",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Review gate. A named review must be the user's approval of this exact job;
    # without one, only a trusted platform may proceed.
    try:
        if review_id is not None:
            review = await get_owned(user_id, review_id)
            cleared = (
                review is not None and review.status == "approved"
                and review.job_id == str(job.id) and review.artifact_id == str(artifact.id)
                and review.platform == submit_platform
            )
        else:
            cleared = await platform_phase(user_id, submit_platform) == TRUSTED_AUTO
            if not cleared and not await already_reviewed(user_id, str(job.id)):
                await record_packet(
                    user_id=user_id, job=job, artifact=artifact,
                    platform=submit_platform, status="pending",
                )
    except Exception:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="review_resolution_failed",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    if not cleared:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.AWAITING_REVIEW, skip_reason="awaiting_review",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Human-flag gate: a pass flagged for a person is never auto-submitted. A packet a person
    # already approved in the review queue (review_id) is exempt, like the level gate.
    flag_reason = None if review_id is not None else _human_flag_reason(verdict)
    if flag_reason:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
            status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=flag_reason,
            tailored_artifact_id=artifact_id, retry_of=retry_of,
        )

    try:
        result = await _execute_packet(user_id=user_id, job=job, artifact=artifact,
            platform=submit_platform, submitter_cls=submitter_cls, review_id=review_id, retry_of=retry_of)
    except asyncio.CancelledError:
        await rate_limiter.release(reservation)
        raise
    except Exception:
        await rate_limiter.release(reservation)
        raise
    if result is None:
        await rate_limiter.release(reservation)
        return None
    if result.status not in (SubmitStatus.SUBMITTED, SubmitStatus.READY_FOR_SUBMIT) or result.error == "handoff_timeout":
        await rate_limiter.release(reservation)
    if result.status == SubmitStatus.SUBMITTED:
        job.status = "applied"
        await Job.get_motor_collection().update_one({"_id": job.id, "user_id": user_id}, {"$set": {"status": "applied"}})
    return result


async def _requeue_cli(user_id: str, since_iso: str) -> int:
    from hunt.db import close_db, init_db

    await init_db([Application])
    try:
        return await requeue_blocked_by_critic(user_id, datetime.fromisoformat(since_iso))
    finally:
        await close_db()


if __name__ == "__main__":
    # Operator entry (not run by the worker):
    #   python -m hunt.submit.orchestrator requeue-blocked-by-critic <user_id> <since ISO-8601>
    import sys

    if len(sys.argv) != 4 or sys.argv[1] != "requeue-blocked-by-critic":
        raise SystemExit("usage: python -m hunt.submit.orchestrator requeue-blocked-by-critic <user_id> <since ISO-8601>")
    print(asyncio.run(_requeue_cli(sys.argv[2], sys.argv[3])))
