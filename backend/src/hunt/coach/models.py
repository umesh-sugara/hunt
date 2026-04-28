from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class Question(BaseModel):
    id: str
    category: str  # behavioral | technical | system_design | company_fit
    text: str
    rationale: str | None = None  # why this question for THIS persona/JD


class AnswerScore(BaseModel):
    overall: float  # 1-5
    star_coverage: float  # 1-5; behavioral only
    depth: float  # 1-5
    clarity: float  # 1-5
    conciseness: float  # 1-5
    suggestions: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)


class CoachTurn(BaseModel):
    question_id: str
    answer_text: str
    score: AnswerScore | None = None
    answered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CoachSession(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    questions: list[Question]
    turns: list[CoachTurn] = Field(default_factory=list)
    actual_questions_asked: list[str] = Field(default_factory=list)  # post-interview reflection
    user_rating: int | None = None  # 1-5; how did the real interview feel
    user_notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None

    class Settings:
        name = "coach_sessions"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
        ]


class CoachSessionOut(BaseModel):
    id: str
    job_id: str
    questions: list[Question]
    turns: list[CoachTurn]
    actual_questions_asked: list[str]
    user_rating: int | None
    user_notes: str | None
    created_at: datetime
    completed_at: datetime | None


class AnswerSubmission(BaseModel):
    question_id: str
    answer_text: str = Field(..., min_length=1, max_length=10000)


class ReflectionSubmission(BaseModel):
    actual_questions_asked: list[str] = Field(default_factory=list)
    user_rating: int = Field(..., ge=1, le=5)
    user_notes: str | None = Field(None, max_length=4000)
