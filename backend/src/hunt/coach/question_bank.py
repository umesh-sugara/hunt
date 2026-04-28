from __future__ import annotations

from uuid import uuid4

from hunt.coach.models import Question
from hunt.llm import extract_json
from hunt.persona.models import PersonaIn


_SYSTEM = """You are an expert interview coach generating a tailored question bank.

Given a candidate persona and a target job, produce exactly 30 high-quality interview
questions stratified across four categories:

- 8 BEHAVIORAL: STAR-format situational questions referencing the candidate's
  actual experience and projects, framed for THIS role.
- 8 TECHNICAL: questions probing the specific skills the JD requires, calibrated
  to the candidate's seniority. Mix of concept + practical.
- 7 SYSTEM_DESIGN: open-ended design questions matching the role's domain.
- 7 COMPANY_FIT: motivation, values, why-this-company questions.

Return ONLY this JSON:
{
  "questions": [
    {"category": "behavioral"|"technical"|"system_design"|"company_fit",
     "text": string,
     "rationale": string|null},
    ...
  ]
}

Rules:
- Reference real items from the persona (companies, projects, skills) where natural.
- Calibrate difficulty to the candidate's seniority — don't ask juniors L7-staff questions.
- "rationale" briefly explains why THIS question for THIS candidate/role.
- No prose around JSON. JSON only.
"""


def _persona_block(p: PersonaIn) -> str:
    parts = []
    if p.full_name: parts.append(f"Name: {p.full_name}")
    if p.headline: parts.append(f"Headline: {p.headline}")
    if p.skills: parts.append("Skills: " + ", ".join(s.name for s in p.skills))
    for e in p.experiences:
        parts.append(f"- {e.title} at {e.company} ({e.start_date or '?'} - {e.end_date or 'Present'})")
    for pr in p.projects:
        parts.append(f"- Project: {pr.name} ({pr.primary_language or '?'})")
    return "\n".join(parts)


async def generate_question_bank(
    *,
    persona: PersonaIn,
    jd_title: str,
    jd_company: str,
    jd_description: str,
) -> list[Question]:
    user_content = (
        "=== CANDIDATE ===\n"
        f"{_persona_block(persona)}\n\n"
        "=== TARGET ROLE ===\n"
        f"Title: {jd_title}\n"
        f"Company: {jd_company}\n"
        f"Description:\n{jd_description[:6000]}\n"
    )
    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=8000)
    qs = data.get("questions") or []
    return [
        Question(
            id=str(uuid4()),
            category=q.get("category", "behavioral"),
            text=q.get("text", ""),
            rationale=q.get("rationale"),
        )
        for q in qs
    ][:30]
