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


class SubmitMode(str, Enum):
    """How far the submitter goes.

    FORM_FILL_ONLY (default, safe) — fills the form fields and resume upload,
    highlights the platform's Submit button visually, then STOPS. The browser
    stays open so the user can review and click Submit themselves. No ToS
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
            [("user_id", pymongo.ASCENDING), ("status", pymongo.ASCENDING)],
            [
                ("user_id", pymongo.ASCENDING),
                ("job_id", pymongo.ASCENDING),
            ],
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


class ApplicationOut(BaseModel):
    id: str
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
