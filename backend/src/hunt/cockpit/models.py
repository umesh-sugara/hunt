from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class AgentEvent(Document):
    """A single observable action by any agent in the system."""
    user_id: Annotated[str, Indexed()]
    kind: Annotated[str, Indexed()]  # e.g. job_discovered, tailor_started, critic_verdict
    agent: str  # which agent emitted this (hunter, tailor, critic, email, coach, reflect)
    summary: str  # human-readable one-line summary
    severity: str = "info"  # info | warn | block
    payload: dict = Field(default_factory=dict)  # arbitrary structured data
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "agent_events"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("occurred_at", pymongo.DESCENDING)],
        ]


class AgentEventOut(BaseModel):
    id: str
    kind: str
    agent: str
    summary: str
    severity: str
    payload: dict
    occurred_at: datetime
