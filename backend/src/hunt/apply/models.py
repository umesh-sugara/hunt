from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field, field_validator, model_validator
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


CRITIC_VERDICTS = ("pass", "revise", "block")
CRITIC_PASS_MIN_SCORE = 0.80  # matches hunt.submit.tier_router.SUBMIT_GATE_SCORE


class CriticVerdict(BaseModel):
    verdict: str  # "pass" | "revise" | "block"
    score: float
    issues: list[str] = Field(default_factory=list)       # writer-fixable; the only field fed back as revision notes
    flags_for_human: list[str] = Field(default_factory=list)  # level / seniority mismatch: for a person, never for the writer
    checks: dict[str, bool] = Field(default_factory=dict)  # the five critic booleans when the model returned them (score = 0.2 * true count)

    @field_validator("issues", "flags_for_human", mode="before")
    @classmethod
    def _as_str_list(cls, value):
        """LLM output is untrusted: None -> [], a bare string -> [string], non-string items -> str()."""
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, (list, tuple, set)):
            return [item if isinstance(item, str) else str(item) for item in value]
        return [str(value)]

    @model_validator(mode="after")
    def _normalise(self):
        """Clamp the score, coerce unknown verdicts to revise, and never keep a 'pass' under the gate score."""
        score = self.score
        self.score = 0.0 if score != score else min(1.0, max(0.0, score))
        verdict = (self.verdict or "").strip().lower()
        if verdict not in CRITIC_VERDICTS:
            verdict = "revise"
        if verdict == "pass" and self.score < CRITIC_PASS_MIN_SCORE:
            verdict = "revise"
        self.verdict = verdict
        return self


class JDProfile(BaseModel):
    """Deterministic read of a JD: what level it asks for and what it screens on."""
    years_required: int | None = None
    seniority: str | None = None   # junior|mid|senior|staff|principal|architect|scientist
    level: int | None = None       # "Applied Scientist 4" / "Level 4" -> 4
    role_family: str = "backend_ai"
    top_keywords: list[str] = Field(default_factory=list)


class TailoredArtifact(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    resume: TailoredResume
    cover_letter: str
    critic_verdict: CriticVerdict
    revision_count: int = 0
    pdf_path: str | None = None
    jd_profile: JDProfile | None = None
    keyword_coverage: float | None = None   # share of JD keywords the persona has that the resume shows
    missing_keywords: list[str] = Field(default_factory=list)
    validation_issues: list[str] = Field(default_factory=list)  # deterministic fabrication-gate failures left at the end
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
    jd_profile: JDProfile | None = None
    keyword_coverage: float | None = None
    missing_keywords: list[str] = Field(default_factory=list)
    validation_issues: list[str] = Field(default_factory=list)
