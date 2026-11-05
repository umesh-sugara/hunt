from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class RawJob(BaseModel):
    """Source-agnostic raw job data passed through the pipeline."""
    source: str
    external_id: str
    title: str
    company: str
    url: str
    description: str
    location: str | None = None
    remote: bool = False
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    raw: dict = Field(default_factory=dict)


class Job(Document):
    user_id: Annotated[str, Indexed()]
    source: str
    external_id: Annotated[str, Indexed()]
    title: str
    company: str
    url: str
    description: str
    location: str | None = None
    remote: bool = False
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    legitimacy_score: float
    legitimacy_reasons: list[str] = Field(default_factory=list)
    match_score: float
    rank_score: float  # composite: weight match * legitimacy * remote_bonus * salary_bonus
    discovered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "shortlisted"  # shortlisted | applied | rejected | interview | offer | ghosted
    # JD read (apply.tailor.analyze_jd); optional so older jobs still load
    years_required: int | None = None
    seniority: str | None = None
    role_family: str | None = None

    class Settings:
        name = "jobs"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("rank_score", pymongo.DESCENDING)],
            [("user_id", pymongo.ASCENDING), ("source", pymongo.ASCENDING),
             ("external_id", pymongo.ASCENDING)],
        ]


class JobOut(BaseModel):
    id: str
    title: str
    company: str
    url: str
    location: str | None
    remote: bool
    description: str
    legitimacy_score: float
    legitimacy_reasons: list[str]
    match_score: float
    rank_score: float
    salary_min: float | None
    salary_max: float | None
    posted_at: datetime | None
    discovered_at: datetime
    status: str
    years_required: int | None = None
    seniority: str | None = None
    role_family: str | None = None
