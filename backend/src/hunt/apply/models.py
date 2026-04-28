from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class ResumeBlock(BaseModel):
    """A single rendered section of the tailored resume."""
    heading: str
    bullets: list[str] = Field(default_factory=list)
    body: str | None = None  # used for prose sections (summary)


class TailoredResume(BaseModel):
    full_name: str
    headline: str
    contact_line: str | None = None
    summary: str
    blocks: list[ResumeBlock]


class CriticVerdict(BaseModel):
    verdict: str  # "pass" | "revise" | "block"
    score: float
    issues: list[str] = Field(default_factory=list)


class TailoredArtifact(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    resume: TailoredResume
    cover_letter: str
    critic_verdict: CriticVerdict
    revision_count: int = 0
    pdf_path: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "tailored_artifacts"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
        ]


class TailoredArtifactOut(BaseModel):
    id: str
    user_id: str
    job_id: str
    resume: TailoredResume
    cover_letter: str
    critic_verdict: CriticVerdict
    revision_count: int
    pdf_url: str | None
    created_at: datetime
