from __future__ import annotations

from hunt.coach.models import AnswerScore, Question
from hunt.llm import extract_json


_SYSTEM = """You are an interview coach evaluating a candidate's answer.

Score on a 1-5 scale (1=poor, 3=okay, 5=excellent) across these dimensions:
- overall: holistic quality
- star_coverage: only meaningful for behavioral; otherwise mirror overall.
  Did they cover Situation, Task, Action, Result?
- depth: did they go deep on the technical or strategic substance?
- clarity: was the structure clear and easy to follow?
- conciseness: was it appropriately concise (not too short, not rambling)?

Return ONLY this JSON:
{
  "overall": float in [1, 5],
  "star_coverage": float in [1, 5],
  "depth": float in [1, 5],
  "clarity": float in [1, 5],
  "conciseness": float in [1, 5],
  "strengths": [string, ...],
  "suggestions": [string, ...]
}

Be honest. Generic praise is unhelpful. Suggestions should be specific and actionable.
"""


def _clamp(x: float) -> float:
    return max(1.0, min(5.0, float(x)))


async def score_answer(*, question: Question, answer: str) -> AnswerScore:
    user_content = (
        f"=== QUESTION ({question.category}) ===\n{question.text}\n\n"
        f"=== ANSWER ===\n{answer[:8000]}\n"
    )
    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content)
    return AnswerScore(
        overall=_clamp(data.get("overall", 3.0)),
        star_coverage=_clamp(data.get("star_coverage", 3.0)),
        depth=_clamp(data.get("depth", 3.0)),
        clarity=_clamp(data.get("clarity", 3.0)),
        conciseness=_clamp(data.get("conciseness", 3.0)),
        strengths=list(data.get("strengths") or []),
        suggestions=list(data.get("suggestions") or []),
    )
