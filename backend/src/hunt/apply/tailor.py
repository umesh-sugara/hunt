from __future__ import annotations

from pydantic import BaseModel

from hunt.apply.models import TailoredResume
from hunt.llm.anthropic import extract_json
from hunt.persona.models import PersonaIn


class TailorOutput(BaseModel):
    resume: TailoredResume
    cover_letter: str


_SYSTEM = """You are a senior career coach helping a candidate land a specific job.

Given the candidate's full persona graph and the target job description, produce
a tailored resume and a tailored cover letter. The output must be VALID JSON with
exactly this schema:

{
  "resume": {
    "full_name": string,
    "headline": string,
    "contact_line": string|null,
    "summary": string,
    "blocks": [
      {"heading": string, "bullets": [string, ...], "body": string|null},
      ...
    ]
  },
  "cover_letter": string
}

Rules:
- Lead with experience + projects most relevant to THIS JD. Demote unrelated items.
- The summary is 2-3 sentences positioning the candidate for THIS specific role.
- Use plain text only. No markdown.
- Cover letter: 3 paragraphs. Specific to the company and role. No "I am writing to apply..." opener.
- Quantify impact wherever the persona supplies numbers.
- Never invent skills or experience. If the persona doesn't have it, omit it.
- No prose around the JSON. JSON only.
"""


def _persona_block(persona: PersonaIn) -> str:
    parts = []
    if persona.full_name: parts.append(f"Name: {persona.full_name}")
    if persona.headline: parts.append(f"Headline: {persona.headline}")
    if persona.location: parts.append(f"Location: {persona.location}")
    if persona.summary: parts.append(f"Summary: {persona.summary}")
    if persona.skills:
        parts.append("Skills: " + ", ".join(s.name for s in persona.skills))
    for e in persona.experiences:
        line = f"- {e.title} at {e.company}"
        if e.start_date or e.end_date:
            line += f" ({e.start_date or '?'} → {e.end_date or 'Present'})"
        if e.description:
            line += f" :: {e.description}"
        parts.append(line)
    for pr in persona.projects:
        line = f"- Project: {pr.name}"
        if pr.url: line += f" ({pr.url})"
        if pr.description: line += f" :: {pr.description}"
        if pr.primary_language: line += f" [{pr.primary_language}]"
        parts.append(line)
    for ed in persona.educations:
        parts.append(f"- {ed.degree} in {ed.field or '?'} at {ed.institution}")
    for c in persona.certifications:
        parts.append(f"- {c.name} ({c.issuer or '?'})")
    return "\n".join(parts)


async def tailor_for_job(
    *,
    persona: PersonaIn,
    jd_title: str,
    jd_company: str,
    jd_description: str,
    revision_notes: list[str] | None = None,
) -> TailorOutput:
    user_content_parts = [
        "=== CANDIDATE PERSONA ===",
        _persona_block(persona),
        "",
        "=== TARGET JOB ===",
        f"Title: {jd_title}",
        f"Company: {jd_company}",
        "Description:",
        jd_description[:8000],
    ]
    if revision_notes:
        user_content_parts.extend(["", "=== REVISION NOTES (address these) ===", *revision_notes])
    user_content = "\n".join(user_content_parts)

    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=6000)
    return TailorOutput(**data)
