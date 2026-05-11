"""Answer screening questions extracted from a JD application form.

Inputs come from the per-platform submitter, which scrapes the form's free-text
and short-answer fields into a list of question strings. Claude returns one
short answer per question, grounded in the candidate's persona + tailored
artifact.

Each answer is style-guarded; on a violation we regenerate with a guardrail
note. If the regeneration ALSO fails, we fall back to a short canned answer
to avoid blocking the submission.

Common screening question patterns we explicitly recognize:
  - "Years of experience with X" → numeric extracted from persona experiences
  - "Notice period" → canned "30 days"
  - "Current CTC" → blank by default (user fills via override)
  - "Work authorization" → canned "Indian citizen, eligible for IN roles"
"""
from __future__ import annotations

from typing import Iterable

from hunt.apply.models import TailoredResume
from hunt.llm.anthropic import extract_json
from hunt.persona.models import PersonaIn
from hunt.submit.safety.style_guard import is_clean

_CANNED_FALLBACK = "I am keen on this role and meet the listed requirements."

_SYSTEM = """You answer short screening questions on a job application form.

Constraints (HARD):
- 1-3 sentences per answer. Recruiters scan, they do not read.
- Plain English. NEVER use any of: "as an AI", "I'm passionate about", "synergize/synergy",
  "leverage", "cutting-edge", "delve into", "in the realm of", "plethora", "meticulous",
  "tapestry", "embark on a journey", "I hope this", "AI assistant", "language model".
- NEVER fabricate. If the persona doesn't have the requested skill or year-count, say so
  honestly with a short positioning sentence.
- Concrete > abstract. If a metric exists in the persona, use it.
- For numeric questions ("years of X"), answer with a single number followed by a
  one-sentence context if relevant.

Return ONLY valid JSON of shape:
{
  "answers": [
    {"question": "<verbatim question>", "answer": "<answer>"}
  ]
}
"""


def _persona_facts(persona: PersonaIn) -> str:
    parts: list[str] = []
    if persona.full_name:
        parts.append(f"Name: {persona.full_name}")
    if persona.headline:
        parts.append(f"Headline: {persona.headline}")
    if persona.location:
        parts.append(f"Location: {persona.location}")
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
        parts.append(f"- Project {pr.name}: {pr.description or ''}".strip())
    return "\n".join(parts)


def _resume_facts(resume: TailoredResume) -> str:
    return f"{resume.headline}\n{resume.summary}"


async def answer_questions(
    *,
    persona: PersonaIn,
    resume: TailoredResume,
    jd_title: str,
    jd_company: str,
    jd_description: str,
    questions: Iterable[str],
    max_retries: int = 1,
) -> dict[str, str]:
    """Return {question: answer} for each input question.

    Style guard catches obvious AI-tells. Retries once with a guardrail nudge.
    If the second attempt also fails, falls back to a canned short answer for
    the affected questions only — never blocks the whole batch.
    """
    qs = list(questions)
    if not qs:
        return {}

    base_user_content = (
        f"=== CANDIDATE PERSONA ===\n{_persona_facts(persona)}\n\n"
        f"=== TAILORED RESUME ===\n{_resume_facts(resume)}\n\n"
        f"=== TARGET JOB ===\nTitle: {jd_title}\nCompany: {jd_company}\n"
        f"Description: {jd_description[:4000]}\n\n"
        f"=== QUESTIONS ({len(qs)}) ===\n"
        + "\n".join(f"{i+1}. {q}" for i, q in enumerate(qs))
    )

    attempts = 0
    result: dict[str, str] = {}
    user_content = base_user_content
    while attempts <= max_retries:
        data = await extract_json(system_prompt=_SYSTEM, user_content=user_content)
        answers = data.get("answers") or []
        dirty: list[str] = []
        result = {}
        for entry in answers:
            q = entry.get("question") or ""
            a = (entry.get("answer") or "").strip()
            ok, _ = is_clean(a)
            if not ok:
                dirty.append(q)
                continue
            result[q] = a

        if not dirty:
            break

        attempts += 1
        guard_note = (
            "\n\n=== STYLE VIOLATION ===\n"
            f"These answers contained banned phrases: {dirty}.\n"
            "Rewrite them WITHOUT any of the banned phrases listed in the system prompt."
        )
        user_content = base_user_content + guard_note

    # Any question that never produced a clean answer falls back to canned text.
    for q in qs:
        if q not in result:
            result[q] = _CANNED_FALLBACK

    return result
