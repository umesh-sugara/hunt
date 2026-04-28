from hunt.persona.models import PersonaIn
from hunt.persona.repo import PersonaRepo


def merge_personas(*personas: PersonaIn) -> PersonaIn:
    """Combine multiple PersonaIn into one, deduplicating skills by name (case-insensitive)."""
    if not personas:
        return PersonaIn()
    base = personas[0].model_copy(deep=True)
    for p in personas[1:]:
        base.full_name = base.full_name or p.full_name
        base.headline = base.headline or p.headline
        base.location = base.location or p.location
        base.summary = base.summary or p.summary
        seen_skill = {s.name.lower() for s in base.skills}
        for s in p.skills:
            if s.name.lower() not in seen_skill:
                base.skills.append(s)
                seen_skill.add(s.name.lower())
        base.experiences.extend(p.experiences)
        base.projects.extend(p.projects)
        base.educations.extend(p.educations)
        base.extracurriculars.extend(p.extracurriculars)
        base.certifications.extend(p.certifications)
    return base


def commit_persona(user_id: str, persona: PersonaIn) -> None:
    PersonaRepo(user_id).upsert(persona)
