from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, EmailStr, Field
from typing_extensions import Annotated


class UserSettings(BaseModel):
    threshold_overrides: dict[str, float] = Field(default_factory=dict)
    portal_blacklist: list[str] = Field(default_factory=list)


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
