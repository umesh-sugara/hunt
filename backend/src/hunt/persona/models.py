from datetime import datetime
from typing import Literal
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


Verified = Literal["verified", "claimed-unverified", "estimate"]


class CompanyIn(BaseModel):
    name: str
    tier: str | None = None


class RequirementIn(BaseModel):
    skill: str
    importance: str | None = None


class TargetRoleIn(BaseModel):
    id: str
    title: str
    company: str
    level: str | None = None
    location: str | None = None
    url: str | None = None
    ctc_min: float | None = None
    ctc_max: float | None = None
    base_min: float | None = None
    base_max: float | None = None
    comp_confidence: str | None = None
    fit: str | None = None
    priority: int | None = None
    notes: str | None = None
    requires: list[RequirementIn] = Field(default_factory=list)


class EvidenceIn(BaseModel):
    id: str
    kind: str
    subject: str
    verified: Verified
    locator: str | None = None
    date: str | None = None
    note: str | None = None
    skills: list[str] = Field(default_factory=list)


class GapIn(BaseModel):
    id: str
    name: str
    statement: str | None = None
    severity: str | None = None
    blocks: list[str] = Field(default_factory=list)


class PrepItemIn(BaseModel):
    id: str
    name: str
    kind: str | None = None
    status: str | None = None
    eta: str | None = None
    note: str | None = None
    closes: list[str] = Field(default_factory=list)


class CompFactIn(BaseModel):
    currency: str = "INR-LPA"
    current_ctc: float | None = None
    in_hand: float | None = None
    target_ctc_min: float | None = None
    note: str | None = None


class CareerIn(BaseModel):
    comp: CompFactIn | None = None
    companies: list[CompanyIn] = Field(default_factory=list)
    target_roles: list[TargetRoleIn] = Field(default_factory=list)
    evidence: list[EvidenceIn] = Field(default_factory=list)
    gaps: list[GapIn] = Field(default_factory=list)
    prep_items: list[PrepItemIn] = Field(default_factory=list)


PersonKind = Literal["ceo", "manager", "colleague", "recruiter", "referrer", "mentor", "other"]
CommitmentStatus = Literal["promised", "paid", "written", "verbal", "unclear"]


class InteractionIn(BaseModel):
    id: str
    date: str | None = None
    channel: str | None = None
    summary: str | None = None
    outcome: str | None = None
    source_ref: str | None = None  # e.g. an email message id


class CommitmentIn(BaseModel):
    id: str
    what: str
    amount: str | None = None
    due: str | None = None
    status: CommitmentStatus = "unclear"
    source_ref: str | None = None
    verified: str | None = None


class PersonClaimIn(BaseModel):
    id: str
    claim: str
    status: str | None = None
    ceoavatar_claim_id: str | None = None
    evidence_hash: str | None = None
    source_ref: str | None = None
    # None = "leave as stored" on upsert (a re-sync must not silently clear a stale flag).
    stale: bool | None = None


class PersonIn(BaseModel):
    id: str
    name: str
    external_key: str | None = None
    kind: PersonKind = "other"
    company: str | None = None
    role: str | None = None
    location: str | None = None
    source: str | None = None
    verified: str | None = None
    notes: str | None = None
    updated: str | None = None
    # KNOWS / REPORTS_TO / PERSON_AT edges
    relation: str | None = None
    strength: str | None = None
    since: str | None = None
    reports_to: bool = False
    company_name: str | None = None  # company node to link; defaults to `company`
    interactions: list[InteractionIn] = Field(default_factory=list)
    commitments: list[CommitmentIn] = Field(default_factory=list)
    claims: list[PersonClaimIn] = Field(default_factory=list)
    can_refer_role_ids: list[str] = Field(default_factory=list)


class PeopleIn(BaseModel):
    people: list[PersonIn] = Field(default_factory=list)


class PersonaOut(PersonaIn):
    user_id: str
    updated_at: datetime
