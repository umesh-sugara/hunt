"""Answer screening questions extracted from a JD application form.

Inputs come from the per-platform submitter, which scrapes the form's free-text
and short-answer fields into a list of question strings. Claude returns one
short answer per question, grounded in the candidate's persona + tailored
artifact.

Each answer is style-guarded; on a violation we regenerate with a guardrail
note. A question the model did not answer, answered UNKNOWN, or kept answering
with banned phrases gets None, so the caller blocks on that single question
instead of submitting a made-up canned answer.

Common screening question patterns we explicitly recognize:
  - "Years of experience with X" → numeric extracted from persona experiences
  - "Notice period" → canned "30 days"
  - "Current CTC" → blank by default (user fills via override)
  - "Work authorization" → canned "Indian citizen, eligible for IN roles"
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from hunt.apply.models import TailoredResume
from hunt.llm import extract_json
from hunt.persona.models import PersonaIn
from hunt.submit.safety.style_guard import is_clean

# Kept only so callers can still recognise (and refuse) the old canned text; no longer returned.
_CANNED_FALLBACK = "I am keen on this role and meet the listed requirements."

_LEADING_NUMBER = re.compile(r"^\s*\(?\d{1,3}\s*[.)]\s+")
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def _norm(text: Any) -> str:
    """Casefold, drop a leading '1.' marker, punctuation (incl. trailing '*' / '?') and extra whitespace."""
    t = _LEADING_NUMBER.sub("", str(text or ""))
    return " ".join(_NON_WORD.sub(" ", t.casefold().replace("_", " ")).split())


def _entry_index(entry: dict, count: int) -> int | None:
    """0-based question index from an LLM entry's 'index' / 'number' field, or None."""
    for key in ("index", "number"):
        raw = entry.get(key)
        if isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.strip().isdigit()):
            i = int(raw) - 1
            if 0 <= i < count:
                return i
    return None


def _match_entries(entries: Any, questions: list[str]) -> dict[int, dict]:
    """Map question position -> LLM entry. The prompt numbers the questions, so the index is used, but it is
    cross-checked against the echoed question: an echo that matches a different question than the index means the
    model mis-numbered, so the entry is dropped rather than attached to the wrong question. With no index the echo
    is matched verbatim, then by a normalised form that must identify exactly one question. Unmatched or
    conflicting entries are dropped."""
    out: dict[int, dict] = {}
    if not isinstance(entries, list):
        return out
    by_norm: dict[str, list[int]] = {}
    for i, q in enumerate(questions):
        by_norm.setdefault(_norm(q), []).append(i)

    def echo_matches(echoed: str) -> tuple[list[int], bool]:
        """Question positions the echo names, and whether that match was verbatim."""
        if not echoed.strip():
            return [], False
        exact = [i for i, q in enumerate(questions) if q == echoed]
        if exact:
            return exact, True
        n = _norm(echoed)
        return (by_norm.get(n, []) if n else []), False

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        echoed = str(entry.get("question") or "")
        matches, verbatim = echo_matches(echoed)
        idx = _entry_index(entry, len(questions))
        if idx is not None:
            if matches and idx not in matches:
                continue  # echo names another question: the model mis-numbered, never guess
        else:
            if verbatim:
                free = [c for c in matches if c not in out]
                idx = free[0] if free else None
            elif len(matches) == 1:
                idx = matches[0]  # normalised echo only counts when it names a single question
        if idx is not None and idx not in out:
            out[idx] = entry
    return out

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

The questions are numbered. Return ONLY valid JSON of shape:
{
  "answers": [
    {"index": <question number>, "question": "<verbatim question>", "answer": "<answer>"}
  ]
}
If the persona gives no honest basis for an answer, set "answer" to "UNKNOWN".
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
) -> dict[str, str | None]:
    """Return {question: answer} for each input question; the value is None when the model gave no usable answer.

    Answers are matched to questions by the number in the prompt (falling back to a normalised match of the
    echoed question). Style guard catches obvious AI-tells; retries once with a guardrail nudge. A question
    that is missing, UNKNOWN or still dirty after the retry maps to None so the caller can block on that
    single question only.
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
    clean: dict[int, str] = {}
    user_content = base_user_content
    while attempts <= max_retries:
        data = await extract_json(system_prompt=_SYSTEM, user_content=user_content)
        matched = _match_entries(data.get("answers") if isinstance(data, dict) else None, qs)
        dirty_idx: list[int] = []
        for i, entry in matched.items():
            a = str(entry.get("answer") or "").strip()
            if not a or _norm(a) == "unknown":
                continue
            ok, _ = is_clean(a)
            if not ok:
                dirty_idx.append(i)
                continue
            clean[i] = a
        dirty = [qs[i] for i in dirty_idx if i not in clean]

        if not dirty:
            break

        attempts += 1
        guard_note = (
            "\n\n=== STYLE VIOLATION ===\n"
            f"These answers contained banned phrases: {dirty}.\n"
            "Rewrite them WITHOUT any of the banned phrases listed in the system prompt."
        )
        user_content = base_user_content + guard_note

    # Anything without a clean, known answer is None: the caller blocks on that question alone.
    out: dict[str, str | None] = {}
    for i, q in enumerate(qs):
        if out.get(q) is None:
            out[q] = clean.get(i)
    return out


_CHOICE_SYSTEM = """You pick answers for multiple-choice questions on a job application form.

Rules (HARD):
- For each question pick EXACTLY ONE of its listed options, copied verbatim.
- Use only the candidate facts, persona and resume given. NEVER claim a skill, year-count, location,
  citizenship or status they do not support.
- If the facts do not clearly support any option, answer "UNKNOWN". UNKNOWN is always better than a guess.
- For demographic / EEO questions (gender, race, veteran, disability), pick the decline-to-answer
  option if one is listed, else UNKNOWN.

The questions are numbered. Return ONLY valid JSON of shape:
{"choices": [{"index": <question number>, "question": "<verbatim question>", "choice": "<verbatim option or UNKNOWN>"}]}
"""


async def choose_options(
    *,
    persona: PersonaIn,
    resume: TailoredResume,
    jd_title: str,
    jd_company: str,
    jd_description: str,
    questions: list[tuple[str, list[str]]],
    candidate_facts: str,
) -> dict[str, str | None]:
    """Return {question: chosen option} for multiple-choice questions; None where the LLM was unsure
    or answered with something that is not one of the offered options (the caller then parks the form)."""
    if not questions:
        return {}
    user_content = (
        f"=== CANDIDATE FACTS ===\n{candidate_facts}\n\n"
        f"=== CANDIDATE PERSONA ===\n{_persona_facts(persona)}\n\n"
        f"=== TAILORED RESUME ===\n{_resume_facts(resume)}\n\n"
        f"=== TARGET JOB ===\nTitle: {jd_title}\nCompany: {jd_company}\n"
        f"Description: {jd_description[:4000]}\n\n"
        f"=== QUESTIONS ({len(questions)}) ===\n"
        + "\n".join(f"{i+1}. {q}\n   Options: " + " | ".join(opts) for i, (q, opts) in enumerate(questions))
    )
    data = await extract_json(system_prompt=_CHOICE_SYSTEM, user_content=user_content, temperature=0.1)
    qlist = [q for q, _ in questions]
    matched = _match_entries(data.get("choices") if isinstance(data, dict) else None, qlist)
    out: dict[str, str | None] = {}
    for i, (q, opts) in enumerate(questions):
        out[q] = _pick_option(str(matched[i].get("choice") or ""), opts) if i in matched else None
    return out


def _pick_option(choice: str, options: list[str]) -> str | None:
    """The offered option the LLM named: exact casefold match first, else a unique normalised match."""
    wanted = choice.strip().casefold()
    if not wanted or _norm(choice) == "unknown":
        return None
    exact = next((o for o in options if o.strip().casefold() == wanted), None)
    if exact is not None:
        return exact
    hits = [o for o in options if _norm(o) == _norm(choice) and _norm(o)]
    return hits[0] if len(hits) == 1 else None
