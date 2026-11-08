from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class SubmitTier(str, Enum):
    T1_AUTO = "T1_AUTO"
    T2_FORM = "T2_FORM"
    T3_WARM_DM = "T3_WARM_DM"
    HUMAN_REVIEW = "HUMAN_REVIEW"  # level_mismatch: a person decides, never auto-skipped
    SKIP = "SKIP"


class SubmitStatus(str, Enum):
    PENDING = "pending"
    READY_FOR_SUBMIT = "ready_for_submit"  # form filled, awaiting human click
    SUBMITTED = "submitted"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"
    BLOCKED_BY_CRITIC = "blocked_by_critic"
    BLACKLISTED = "blacklisted"
    KILL_SWITCHED = "kill_switched"
    OUTSIDE_HOURS = "outside_hours"
    CAPTCHA = "captcha"
    AWAITING_REVIEW = "awaiting_review"  # review-first platform: packet queued for approval
    NEEDS_HUMAN_REVIEW = "needs_human_review"  # level_mismatch: above the candidate's level, a person decides
    DUPLICATE = "duplicate"  # already applied outside HUNT (data/outreach/ledger.csv)


class SubmitMode(str, Enum):
    """How far the submitter goes.

    FORM_FILL_ONLY (default, safe) — fills the form fields and resume upload,
    highlights the platform's Submit button visually, then STOPS. The browser
    stays open for a bounded handoff (default 300 seconds) so the user can
    review and click Submit themselves; timeout remains unsubmitted. No ToS
    violation: the human submits.

    AUTO_SUBMIT (opt-in, risky) — also clicks the Submit button. Violates the
    explicit ToS of LinkedIn / Naukri / Indeed / Wellfound / Foundit and risks
    account suspension on detection. Only enable if you've accepted that risk
    and have a fallback account.
    """

    FORM_FILL_ONLY = "form_fill_only"
    AUTO_SUBMIT = "auto_submit"


class Application(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    tailored_artifact_id: str | None = None
    review_id: str | None = None
    retry_of: str | None = None
    retry_started: bool = False
    retry_child_id: str | None = None
    attempt_token: str | None = None
    active_claim: bool = False
    submission_certainty: str = "unknown"
    tier: str  # SubmitTier value
    status: str  # SubmitStatus value
    platform: str
    skip_reason: str | None = None
    attempted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    submitted_at: datetime | None = None
    error: str | None = None
    screening_answers: dict | None = None
    confirmation_url: str | None = None
    confirmation_screenshot_path: str | None = None

    class Settings:
        name = "applications"
        indexes = [
            pymongo.IndexModel([("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
                name="unique_active_application", unique=True,
                partialFilterExpression={"active_claim": True}),
            [("user_id", pymongo.ASCENDING), ("status", pymongo.ASCENDING)],
            [
                ("user_id", pymongo.ASCENDING),
                ("job_id", pymongo.ASCENDING),
                ("attempted_at", pymongo.DESCENDING),
            ],
        ]


class DailyRun(Document):
    user_id: str
    date_ist: str
    schedule_revision: int
    token: str
    active: bool = True
    lease_expires_at: datetime
    state: str = "running"
    phase: str = "claimed"
    summary: dict = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None

    class Settings:
        name = "daily_runs"
        indexes = [
            pymongo.IndexModel([("user_id", 1), ("date_ist", 1)], unique=True, name="unique_daily_run"),
            pymongo.IndexModel([("user_id", 1)], unique=True, name="unique_active_daily_run",
                partialFilterExpression={"active": True}),
        ]


class CompanyBlacklist(Document):
    # user_id is None for global seed entries
    user_id: Annotated[str | None, Indexed()] = None
    company_name_normalized: Annotated[str, Indexed()]
    company_name_display: str
    reason: str
    added_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "company_blacklist"
        indexes = [
            [
                ("user_id", pymongo.ASCENDING),
                ("company_name_normalized", pymongo.ASCENDING),
            ],
        ]


class RateLimitState(Document):
    user_id: Annotated[str, Indexed()]
    platform: str
    date_iso: str  # e.g. "2026-05-11" (UTC)
    used: int = 0  # renamed from `count` to avoid Beanie .count() shadow

    class Settings:
        name = "rate_limit_state"
        indexes = [
            [
                ("user_id", pymongo.ASCENDING),
                ("platform", pymongo.ASCENDING),
                ("date_iso", pymongo.ASCENDING),
            ],
        ]


class KillSwitchFlag(Document):
    user_id: Annotated[str, Indexed(unique=True)]
    enabled: bool = False
    reason: str = ""
    set_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "kill_switch_flags"


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EDIT_REQUESTED = "edit_requested"
    AUTO = "auto"  # trusted platform: submitted without a human look, logged for audit


class ResumePacketReview(Document):
    """One tailored resume packet awaiting (or past) the user's approval.

    Kept apart from `Application` so submit records stay about submission outcomes
    (confidence-ramp spec 2026-05-31). Trust is earned per platform.
    """

    user_id: Annotated[str, Indexed()]
    job_id: str
    artifact_id: str
    platform: str
    company: str
    title: str
    url: str | None = None
    status: str = ReviewStatus.PENDING.value
    serious: bool = False  # a rejection for fabricated/wrong content resets platform trust
    notes: str | None = None
    critic_verdict: str | None = None
    critic_score: float | None = None
    critic_issues: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reviewed_at: datetime | None = None
    edit_state: str | None = None
    edit_started_at: datetime | None = None
    edit_token: str | None = None
    edit_error: str | None = None
    replacement_review_id: str | None = None
    replacement_artifact_id: str | None = None
    parent_review_id: str | None = None

    class Settings:
        name = "resume_packet_reviews"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("platform", pymongo.ASCENDING), ("status", pymongo.ASCENDING)],
            [("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
        ]


class ResumePacketReviewOut(BaseModel):
    id: str
    job_id: str
    artifact_id: str
    platform: str
    company: str
    title: str
    url: str | None
    status: str
    serious: bool
    notes: str | None
    critic_verdict: str | None
    critic_score: float | None
    critic_issues: list[str]
    matched_keywords: list[str]
    missing_keywords: list[str]
    pdf_url: str | None
    created_at: datetime
    reviewed_at: datetime | None
    edit_state: str | None = None
    edit_started_at: datetime | None = None
    edit_error: str | None = None
    replacement_review_id: str | None = None
    replacement_artifact_id: str | None = None
    parent_review_id: str | None = None


class ConfidenceOut(BaseModel):
    platform: str
    phase: str  # "review_first" | "trusted_auto"
    approved: int  # approvals counted toward trust (since the last serious reject)
    threshold: int
    pending: int
    rejected: int
    auto: int


class ApplicationOut(BaseModel):
    id: str
    job_title: str | None = None
    company: str | None = None
    tailored_artifact_id: str | None = None
    review_id: str | None = None
    retry_of: str | None = None
    submission_certainty: str = "unknown"
    retry_eligible: bool = False
    retry_reason: str | None = None
    job_id: str
    tier: str
    status: str
    platform: str
    skip_reason: str | None
    attempted_at: datetime
    submitted_at: datetime | None
    error: str | None
    confirmation_url: str | None
    confirmation_screenshot_path: str | None


class CompanyBlacklistOut(BaseModel):
    id: str
    user_id: str | None
    company_name_display: str
    reason: str
    added_at: datetime
    is_global: bool


class RateLimitOut(BaseModel):
    platform: str
    date_iso: str
    used: int
    cap: int


class KillSwitchOut(BaseModel):
    enabled: bool
    reason: str
    set_at: datetime | None
