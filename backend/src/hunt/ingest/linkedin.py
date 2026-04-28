from typing import Any

from hunt.persona.models import (
    CertificationIn,
    EducationIn,
    ExperienceIn,
    PersonaIn,
    SkillIn,
)


def _year(s: str | None) -> int | None:
    if not s:
        return None
    try:
        return int(s[:4])
    except (ValueError, TypeError):
        return None


def normalize(raw: dict[str, Any]) -> PersonaIn:
    """Convert a LinkedIn data-export-style dict into a PersonaIn.

    LinkedIn exports vary in shape — this normalizer handles the most common
    structure (top-level profile/positions/education/skills/certifications).
    Missing fields are left as None.
    """
    profile = raw.get("profile") or {}
    full_name = " ".join(filter(None, [profile.get("firstName"), profile.get("lastName")])).strip() or None

    experiences = [
        ExperienceIn(
            title=p.get("title", "Unknown"),
            company=p.get("companyName", "Unknown"),
            start_date=p.get("startDate"),
            end_date=p.get("endDate"),
            description=p.get("description"),
        )
        for p in raw.get("positions") or []
    ]
    educations = [
        EducationIn(
            degree=e.get("degreeName", "Unknown"),
            institution=e.get("schoolName", "Unknown"),
            field=e.get("fieldOfStudy"),
            start_year=_year(e.get("startDate")),
            end_year=_year(e.get("endDate")),
        )
        for e in raw.get("education") or []
    ]
    skills_raw = raw.get("skills") or []
    skills = [SkillIn(name=s if isinstance(s, str) else s.get("name", "")) for s in skills_raw if s]
    certifications = [
        CertificationIn(name=c.get("name", "Unknown"), issuer=c.get("authority"), year=_year(c.get("endDate")))
        for c in raw.get("certifications") or []
    ]
    return PersonaIn(
        full_name=full_name,
        headline=profile.get("headline"),
        location=profile.get("geoLocationName") or profile.get("locationName"),
        summary=profile.get("summary"),
        skills=skills,
        experiences=experiences,
        educations=educations,
        certifications=certifications,
    )
