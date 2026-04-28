from __future__ import annotations

from hunt.apply.models import CriticVerdict
from hunt.apply.tailor import TailorOutput
from hunt.config import get_settings
from hunt.llm.anthropic import extract_json


_SYSTEM = """You are an adversarial reviewer of a tailored resume and cover letter for a specific job.

Your job: catch problems before the candidate submits. Be honest, not encouraging.
Look specifically for:
- Fabricated experience or skills not in the persona
- Generic phrasing that doesn't address THIS JD
- Missing critical keywords from the JD
- Overclaiming impact
- Tone mismatch with company culture if inferable
- Cover letter that could apply to anything

Return ONLY this JSON:
{
  "verdict": "pass" | "revise" | "block",
  "score": float in [0, 1],
  "issues": [string, ...]
}

verdict guidelines:
- "pass" (score >= 0.80): clear, honest, well-targeted, no critical issues
- "revise" (0.5 <= score < 0.80): fixable issues; list them so the worker can iterate
- "block" (score < 0.5): fundamental problems (fabrication, severe mismatch); do NOT submit
"""


async def critique(
    *,
    artifact: TailorOutput,
    jd_title: str,
    jd_description: str,
) -> CriticVerdict:
    settings = get_settings()
    user_content = (
        f"=== JOB ===\nTitle: {jd_title}\nDescription: {jd_description[:6000]}\n\n"
        f"=== TAILORED RESUME ===\n{artifact.resume.model_dump_json(indent=2)}\n\n"
        f"=== TAILORED COVER LETTER ===\n{artifact.cover_letter}\n"
    )
    data = await extract_json(
        system_prompt=_SYSTEM,
        user_content=user_content,
        # Use the deeper model for adversarial review
    )
    return CriticVerdict(**data)
