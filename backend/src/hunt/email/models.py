from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class EmailAccount(Document):
    """Stores a user's Google OAuth tokens."""
    user_id: Annotated[str, Indexed(unique=True)]
    provider: str = "gmail"
    email: str
    access_token: str
    refresh_token: str
    token_expiry: datetime
    last_synced_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "email_accounts"


class EmailMessage(Document):
    """A processed inbox message — classification + linkage to Job."""
    user_id: Annotated[str, Indexed()]
    provider_message_id: Annotated[str, Indexed()]
    thread_id: str | None = None
    from_addr: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    classification: str  # application_receipt | interview_invite | rejection | offer | spam | unrelated
    classification_confidence: float
    matched_job_id: str | None = None
    processed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "email_messages"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("provider_message_id", pymongo.ASCENDING)],
            [("user_id", pymongo.ASCENDING), ("classification", pymongo.ASCENDING)],
        ]


class Interview(Document):
    """A scheduled interview detected from email."""
    user_id: Annotated[str, Indexed()]
    job_id: str | None = None
    company: str
    role: str | None = None
    scheduled_at: datetime | None = None
    format: str | None = None  # phone | video | onsite | unknown
    link: str | None = None
    raw_email_id: str
    notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "interviews"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("scheduled_at", pymongo.ASCENDING)],
        ]


class EmailAccountStatus(BaseModel):
    connected: bool
    email: str | None = None
    last_synced_at: datetime | None = None


class InterviewOut(BaseModel):
    id: str
    job_id: str | None
    company: str
    role: str | None
    scheduled_at: datetime | None
    format: str | None
    link: str | None
    notes: str | None
    created_at: datetime


class EmailMessageOut(BaseModel):
    id: str
    from_addr: str
    subject: str
    snippet: str
    classification: str
    classification_confidence: float
    matched_job_id: str | None
    received_at: datetime
