from datetime import datetime
from pydantic import BaseModel, Field


class SkillIn(BaseModel):
    name: str
    category: str | None = None
    years: float | None = None


class ExperienceIn(BaseModel):
    title: str
    company: str
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None
    skills: list[str] = Field(default_factory=list)


class ProjectIn(BaseModel):
    name: str
    url: str | None = None
    description: str | None = None
    impact: str | None = None
    stars: int | None = None
    primary_language: str | None = None
    skills: list[str] = Field(default_factory=list)


class EducationIn(BaseModel):
    degree: str
    institution: str
    field: str | None = None
    start_year: int | None = None
    end_year: int | None = None


class ExtracurricularIn(BaseModel):
    activity: str
    role: str | None = None
    start_year: int | None = None
    end_year: int | None = None


class CertificationIn(BaseModel):
    name: str
    issuer: str | None = None
    year: int | None = None


class PersonaIn(BaseModel):
    full_name: str | None = None
    headline: str | None = None
    location: str | None = None
    summary: str | None = None
    skills: list[SkillIn] = Field(default_factory=list)
    experiences: list[ExperienceIn] = Field(default_factory=list)
    projects: list[ProjectIn] = Field(default_factory=list)
    educations: list[EducationIn] = Field(default_factory=list)
    extracurriculars: list[ExtracurricularIn] = Field(default_factory=list)
    certifications: list[CertificationIn] = Field(default_factory=list)


class PersonaOut(PersonaIn):
    user_id: str
    updated_at: datetime
