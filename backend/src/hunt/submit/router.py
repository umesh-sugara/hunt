from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from datetime import datetime, timezone

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.submit.models import (
    Application,
    DailyRun,
    ApplicationOut,
    CompanyBlacklist,
    CompanyBlacklistOut,
    KillSwitchFlag,
    KillSwitchOut,
    ConfidenceOut,
    RateLimitOut,
    ResumePacketReview,
    ResumePacketReviewOut,
)
from hunt.submit import review as review_queue
from hunt.submit.orchestrator import (
    attempt_single, run_daily_submits, _history_blocks, resolve_submit_platform,
    preresolve_submit_url_checked,
)
from hunt.submit.safety import rate_limiter
from hunt.submit.safety.blacklist import normalize
from hunt.submit.safety.kill_switch import set_user_kill

router = APIRouter()


class RunRequest(BaseModel):
    target_total_today: int = Field(100, ge=1, le=200)


class DailyScheduleRequest(BaseModel):
    daily_enabled: bool = False
    daily_hour_ist: int = Field(10, ge=0, le=23)
    daily_minute_ist: int = Field(0, ge=0, le=59)
    daily_query: str | None = Field(None, max_length=200)
    daily_sources: list[Literal["remotive", "linkedin"]] = Field(default_factory=lambda: ["remotive"], max_length=2)
    daily_prepare_limit: int = Field(3, ge=1, le=20)
    daily_email_sync: bool = False

    @model_validator(mode="after")
    def validate_schedule(self):
        self.daily_query = (self.daily_query or "").strip() or None
        if len(set(self.daily_sources)) != len(self.daily_sources):
            raise ValueError("duplicate discovery sources")
        if self.daily_enabled and not self.daily_sources:
            raise ValueError("enabled schedule requires a discovery source")
        return self


def _schedule_out(user, request):
    from hunt.config import get_settings
    fields = DailyScheduleRequest.model_fields
    configured = get_settings().daily_worker_enabled
    task = getattr(request.app.state, "daily_worker_task", None)
    liveness = "disabled" if not configured else "running" if task is not None and not task.done() else "stopped"
    return {**{name: getattr(user.settings, name) for name in fields},
        "daily_revision": user.settings.daily_revision,
        "worker_configured_enabled": configured,
        "worker_liveness": liveness, "worker_liveness_scope": "local_process"}


@router.get("/schedule")
async def get_daily_schedule(request: Request, user: User = Depends(get_current_user)):
    return _schedule_out(user, request)


@router.put("/schedule")
async def set_daily_schedule(req: DailyScheduleRequest, request: Request, user: User = Depends(get_current_user)):
    result = await User.get_motor_collection().update_one({"_id": user.id}, {
        "$set": {f"settings.{key}": value for key, value in req.model_dump().items()},
        "$inc": {"settings.daily_revision": 1},
    })
    if result.matched_count != 1:
        raise HTTPException(404, "user not found")
    current = await User.get(user.id)
    if current is None:
        raise HTTPException(404, "user not found")
    return _schedule_out(current, request)


@router.get("/daily-runs")
async def list_daily_runs(user: User = Depends(get_current_user), limit: int = Query(50, ge=1, le=100)):
    runs = await DailyRun.find({"user_id": str(user.id)}).sort(-DailyRun.created_at).limit(limit).to_list()
    now = datetime.now(timezone.utc)
    result = []
    for run in runs:
        expiry = run.lease_expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        result.append({"id": str(run.id), "date_ist": run.date_ist,
            "schedule_revision": run.schedule_revision, "phase": run.phase,
            "state": "interrupted" if run.active and expiry <= now else run.state,
            "stored_state": run.state, "active": run.active,
            "lease_expires_at": expiry, "created_at": run.created_at, "finished_at": run.finished_at,
            "summary": {key: value for key, value in run.summary.items()
                if key in {"discovered", "queued_for_review", "failed", "synced", "submitted", "prepared", "source_failures", "tracking_unavailable"}
                and isinstance(value, int) and not isinstance(value, bool)},
            "error": "Run encountered an error; inspect local logs" if run.error else None})
    return result


class KillSwitchRequest(BaseModel):
    enabled: bool
    reason: str = ""


class ReviewDecisionRequest(BaseModel):
    notes: str | None = None


class ReviewRejectRequest(BaseModel):
    notes: str | None = None
    serious: bool = False  # fabricated / wrong content: resets the platform's trust


class BlacklistAddRequest(BaseModel):
    company_name: str
    reason: str = "user blacklist"


def _app_to_out(doc: Application, retry_review=None, retry_reason: str | None = None, job=None) -> ApplicationOut:
    return ApplicationOut(
        id=str(doc.id),
        job_title=job.title if job else None, company=job.company if job else None,
        job_id=doc.job_id,
        tailored_artifact_id=doc.tailored_artifact_id,
        review_id=str(retry_review.id) if retry_review else doc.review_id,
        retry_of=doc.retry_of, submission_certainty=doc.submission_certainty,
        retry_eligible=retry_review is not None, retry_reason=retry_reason,
        tier=doc.tier,
        status=doc.status,
        platform=doc.platform,
        skip_reason=doc.skip_reason,
        attempted_at=doc.attempted_at,
        submitted_at=doc.submitted_at,
        error=doc.error,
        confirmation_url=doc.confirmation_url,
        confirmation_screenshot_path=doc.confirmation_screenshot_path,
    )


def _bl_to_out(doc: CompanyBlacklist) -> CompanyBlacklistOut:
    return CompanyBlacklistOut(
        id=str(doc.id),
        user_id=doc.user_id,
        company_name_display=doc.company_name_display,
        reason=doc.reason,
        added_at=doc.added_at,
        is_global=(doc.user_id is None),
    )


@router.post("/run")
async def trigger_run(
    req: RunRequest, user: User = Depends(get_current_user)
) -> dict:
    summary = await run_daily_submits(
        user_id=str(user.id), target_total_today=req.target_total_today
    )
    return summary.to_dict()


@router.get("/applications", response_model=list[ApplicationOut])
async def list_applications(
    user: User = Depends(get_current_user),
    limit: int = Query(100, ge=1, le=500),
    status_filter: str | None = Query(None, alias="status"),
) -> list[ApplicationOut]:
    q = Application.find(Application.user_id == str(user.id))
    if status_filter:
        q = q.find(Application.status == status_filter)
    items = await q.sort(-Application.attempted_at).limit(limit).to_list()
    from hunt.jobs.models import Job
    from hunt.apply.models import TailoredArtifact
    job_ids = {doc.job_id for doc in items}
    def valid_ids(values):
        result = []
        for value in values:
            try: result.append(PydanticObjectId(value))
            except Exception: pass
        return result
    history = await Application.find({"user_id": str(user.id), "job_id": {"$in": list(job_ids)}}).to_list() if items else []
    jobs = await Job.find({"user_id": str(user.id), "_id": {"$in": valid_ids(job_ids)}}).to_list() if items else []
    artifacts = await TailoredArtifact.find({"user_id": str(user.id), "_id": {"$in": valid_ids({doc.tailored_artifact_id for doc in items if doc.tailored_artifact_id})}}).to_list() if items else []
    approved = await ResumePacketReview.find({"user_id": str(user.id), "job_id": {"$in": list(job_ids)}, "status": "approved"}).to_list() if items else []
    snapshot = {"history": {}, "jobs": {str(job.id): job for job in jobs},
                "artifacts": {str(artifact.id): artifact for artifact in artifacts}, "reviews": approved}
    for old in history: snapshot["history"].setdefault(old.job_id, []).append(old)
    rows = []
    for doc in items:
        review, reason = await _retry_context(str(user.id), doc, snapshot, cached_only=True)
        rows.append(_app_to_out(doc, review, reason, snapshot["jobs"].get(doc.job_id)))
    return rows


async def _retry_context(user_id: str, doc: Application, snapshot: dict | None = None, *, cached_only: bool = False):
    """`cached_only` (the listing) never probes the network: an unverified destination reads as 'try again later'."""
    if doc.submission_certainty == "submitted":
        return None, "Already submitted"
    if doc.submission_certainty != "not_submitted" or doc.active_claim:
        return None, "Check the portal before retry"
    if doc.retry_started:
        return None, "This attempt has already been retried"
    if doc.status not in {"failed", "outside_hours", "rate_limited", "kill_switched", "blacklisted"}:
        return None, "This outcome requires a different action"
    history = snapshot["history"].get(doc.job_id, []) if snapshot is not None else await Application.find({"user_id": user_id, "job_id": doc.job_id}).to_list()
    if not history or str(max(history, key=lambda r: (r.attempted_at, str(r.id))).id) != str(doc.id):
        return None, "Retry the latest attempt only"
    if _history_blocks(history):
        return None, "An earlier attempt needs reconciliation"
    from hunt.jobs.models import Job
    job = snapshot["jobs"].get(doc.job_id) if snapshot is not None else await Job.get(PydanticObjectId(doc.job_id))
    if job is None or job.user_id != user_id or job.status != "shortlisted":
        return None, "Job is unavailable or already progressed"
    # Same resolved URL the daily run used (grnh.se / gh_jid -> hosted Greenhouse), so a retry of a
    # pre-resolved job does not read as a changed destination.
    submit_url, settled = await preresolve_submit_url_checked(job, cached_only=cached_only)
    platform = resolve_submit_platform(job.source, submit_url)
    if platform is None or doc.platform != platform:
        if not settled:
            return None, "Could not verify the destination right now; try again later"
        return None, "Submission destination changed or unsupported"
    from hunt.apply.models import TailoredArtifact
    from hunt.submit.tier_router import SUBMIT_GATE_SCORE
    try:
        artifact = snapshot["artifacts"].get(doc.tailored_artifact_id) if snapshot is not None else await TailoredArtifact.get(PydanticObjectId(doc.tailored_artifact_id))
    except Exception:
        artifact = None
    if (artifact is None or artifact.user_id != user_id or artifact.job_id != doc.job_id
            or artifact.critic_verdict.verdict != "pass"
            or not artifact.critic_verdict.score >= SUBMIT_GATE_SCORE):
        return None, "Exact resume packet failed identity or critic gate"
    reviews = [review for review in snapshot["reviews"] if review.job_id == doc.job_id
        and review.artifact_id == doc.tailored_artifact_id and review.platform == platform] if snapshot is not None else await ResumePacketReview.find({"user_id": user_id, "job_id": doc.job_id,
        "artifact_id": doc.tailored_artifact_id, "platform": platform, "status": "approved"}).to_list()
    if doc.review_id:
        reviews = [review for review in reviews if str(review.id) == doc.review_id]
    if not reviews:
        return None, "Exact resume packet needs approval"
    return reviews[-1], None


@router.post("/applications/{application_id}/retry", response_model=ApplicationOut)
async def retry_application(application_id: str, user: User = Depends(get_current_user)) -> ApplicationOut:
    try:
        doc = await Application.get(PydanticObjectId(application_id))
    except Exception:
        doc = None
    uid = str(user.id)
    if doc is None or doc.user_id != uid:
        raise HTTPException(404, "Application not found")
    review, reason = await _retry_context(uid, doc)
    if review is None:
        raise HTTPException(409, reason)
    claimed = await Application.get_motor_collection().update_one(
        {"_id": doc.id, "user_id": uid, "retry_started": {"$ne": True}, "submission_certainty": "not_submitted"},
        {"$set": {"retry_started": True}})
    if claimed.modified_count != 1:
        raise HTTPException(409, "Retry already started")
    result = await attempt_single(user_id=uid, job_id=doc.job_id,
        artifact_id=doc.tailored_artifact_id, review_id=str(review.id), retry_of=str(doc.id))
    if result is None:
        raise HTTPException(409, "Another attempt is active or needs reconciliation")
    await Application.get_motor_collection().update_one({"_id": doc.id, "user_id": uid},
        {"$set": {"retry_child_id": str(result.id)}})
    return _app_to_out(result)


@router.get("/rate-limits", response_model=list[RateLimitOut])
async def get_rate_limits(user: User = Depends(get_current_user)) -> list[RateLimitOut]:
    rows = await rate_limiter.current_state(str(user.id))
    return [RateLimitOut(**r) for r in rows]


@router.get("/kill-switch", response_model=KillSwitchOut)
async def get_kill_switch(user: User = Depends(get_current_user)) -> KillSwitchOut:
    flag = await KillSwitchFlag.find_one(KillSwitchFlag.user_id == str(user.id))
    if flag is None:
        return KillSwitchOut(enabled=False, reason="", set_at=None)
    return KillSwitchOut(enabled=flag.enabled, reason=flag.reason, set_at=flag.set_at)


@router.post("/kill-switch", response_model=KillSwitchOut)
async def set_kill_switch(
    req: KillSwitchRequest, user: User = Depends(get_current_user)
) -> KillSwitchOut:
    flag = await set_user_kill(str(user.id), req.enabled, req.reason)
    return KillSwitchOut(enabled=flag.enabled, reason=flag.reason, set_at=flag.set_at)


@router.get("/blacklist", response_model=list[CompanyBlacklistOut])
async def list_blacklist(
    user: User = Depends(get_current_user),
) -> list[CompanyBlacklistOut]:
    items = await CompanyBlacklist.find(
        {"$or": [{"user_id": None}, {"user_id": str(user.id)}]}
    ).to_list()
    return [_bl_to_out(d) for d in items]


@router.post(
    "/blacklist",
    response_model=CompanyBlacklistOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_blacklist(
    req: BlacklistAddRequest, user: User = Depends(get_current_user)
) -> CompanyBlacklistOut:
    norm = normalize(req.company_name)
    if not norm:
        raise HTTPException(400, "company_name must be non-empty")

    existing = await CompanyBlacklist.find_one(
        CompanyBlacklist.user_id == str(user.id),
        CompanyBlacklist.company_name_normalized == norm,
    )
    if existing is not None:
        return _bl_to_out(existing)

    doc = CompanyBlacklist(
        user_id=str(user.id),
        company_name_normalized=norm,
        company_name_display=req.company_name,
        reason=req.reason,
    )
    await doc.insert()
    return _bl_to_out(doc)


@router.delete(
    "/blacklist/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_blacklist(
    entry_id: str, user: User = Depends(get_current_user)
):
    doc = await CompanyBlacklist.get(PydanticObjectId(entry_id))
    if doc is None:
        raise HTTPException(404, "entry not found")
    if doc.user_id is None:
        raise HTTPException(403, "cannot delete global seed entries")
    if doc.user_id != str(user.id):
        raise HTTPException(403, "not your entry")
    await doc.delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- review queue (confidence ramp) -------------------------------------------


def _review_to_out(doc: ResumePacketReview) -> ResumePacketReviewOut:
    return ResumePacketReviewOut(
        id=str(doc.id),
        job_id=doc.job_id,
        artifact_id=doc.artifact_id,
        platform=doc.platform,
        company=doc.company,
        title=doc.title,
        url=doc.url,
        status=doc.status,
        serious=doc.serious,
        notes=doc.notes,
        critic_verdict=doc.critic_verdict,
        critic_score=doc.critic_score,
        critic_issues=doc.critic_issues,
        matched_keywords=doc.matched_keywords,
        missing_keywords=doc.missing_keywords,
        pdf_url=f"/apply/{doc.job_id}/resume.pdf?artifact_id={doc.artifact_id}",
        created_at=doc.created_at,
        reviewed_at=doc.reviewed_at,
        **{name: getattr(doc, name, None) for name in ("edit_state", "edit_started_at", "edit_error", "replacement_review_id", "replacement_artifact_id", "parent_review_id")},
    )


async def _decide(action, user: User, review_id: str, **kwargs) -> ResumePacketReview:
    try:
        return await action(str(user.id), review_id, **kwargs)
    except LookupError:
        raise HTTPException(404, "review not found")
    except review_queue.ReviewStateError as exc:
        raise HTTPException(409, str(exc))


@router.get("/reviews", response_model=list[ResumePacketReviewOut])
async def list_reviews(
    user: User = Depends(get_current_user),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    working: bool = False,
) -> list[ResumePacketReviewOut]:
    q = ResumePacketReview.find({"user_id": str(user.id)})
    if working:
        q = q.find({"status": {"$in": ["pending", "edit_requested"]}})
    elif status_filter:
        q = q.find(ResumePacketReview.status == status_filter)
    items = await q.sort(-ResumePacketReview.created_at).limit(limit).to_list()
    return [_review_to_out(d) for d in items]


@router.post("/reviews/{review_id}/approve", response_model=ResumePacketReviewOut)
async def approve_review(
    review_id: str,
    background: BackgroundTasks,
    req: ReviewDecisionRequest | None = None,
    user: User = Depends(get_current_user),
) -> ResumePacketReviewOut:
    doc = await _decide(review_queue.approve, user, review_id, notes=req.notes if req else None)
    # attempt_single re-walks every safety gate; in form_fill_only mode the human still clicks Submit
    background.add_task(
        attempt_single,
        user_id=str(user.id),
        job_id=doc.job_id,
        artifact_id=doc.artifact_id,
        review_id=str(doc.id),
    )
    return _review_to_out(doc)


@router.post("/reviews/{review_id}/reject", response_model=ResumePacketReviewOut)
async def reject_review(
    review_id: str,
    req: ReviewRejectRequest,
    user: User = Depends(get_current_user),
) -> ResumePacketReviewOut:
    doc = await _decide(review_queue.reject, user, review_id, notes=req.notes, serious=req.serious)
    return _review_to_out(doc)


@router.post("/reviews/{review_id}/request-edit", response_model=ResumePacketReviewOut)
async def request_edit_review(
    review_id: str,
    req: ReviewDecisionRequest,
    user: User = Depends(get_current_user),
) -> ResumePacketReviewOut:
    doc = await _decide(review_queue.request_edit, user, review_id, notes=req.notes)
    return _review_to_out(doc)


@router.post("/reviews/{review_id}/regenerate", response_model=ResumePacketReviewOut)
async def regenerate_review(review_id: str, user: User = Depends(get_current_user)) -> ResumePacketReviewOut:
    doc = await _decide(review_queue.regenerate_edit, user, review_id)
    return _review_to_out(doc)


@router.get("/confidence", response_model=list[ConfidenceOut])
async def get_confidence(user: User = Depends(get_current_user)) -> list[ConfidenceOut]:
    return await review_queue.confidence_summary(str(user.id))
