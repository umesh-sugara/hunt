from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, EmailStr, Field
from typing_extensions import Annotated
from typing import Literal


class UserSettings(BaseModel):
    threshold_overrides: dict[str, float] = Field(default_factory=dict)
    portal_blacklist: list[str] = Field(default_factory=list)
    daily_enabled: bool = False
    daily_hour_ist: int = Field(10, ge=0, le=23)
    daily_minute_ist: int = Field(0, ge=0, le=59)
    daily_query: str | None = None
    daily_sources: list[Literal["remotive", "linkedin", "greenhouse", "lever", "ashby"]] = Field(
        default_factory=lambda: ["greenhouse", "ashby", "lever", "remotive", "linkedin"])
    daily_prepare_limit: int = Field(3, ge=1, le=500)
    daily_email_sync: bool = False
    daily_revision: int = Field(0, ge=0)


class User(Document):
    email: Annotated[EmailStr, Indexed(unique=True)]
    password_hash: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login: datetime | None = None
    settings: UserSettings = Field(default_factory=UserSettings)
    subscription_status: str = "free"  # free | active | past_due | canceled
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None

    class Settings:
        name = "users"


class Session(Document):
    user_id: Annotated[str, Indexed()]
    token_hash: Annotated[str, Indexed(unique=True)]
    expires_at: Annotated[datetime, Indexed(expireAfterSeconds=0)]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    user_agent: str | None = None
    ip: str | None = None

    class Settings:
        name = "sessions"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("expires_at", pymongo.ASCENDING)],
        ]
