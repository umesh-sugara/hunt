from __future__ import annotations

from hunt.jobs.models import RawJob
from hunt.llm.gemini import extract_json_fast


_PROMPT = """Score the legitimacy of this job posting. Return JSON ONLY:
{{"score": float in [0,1], "reasons": [string, ...]}}

Score 0.9+ = clearly legitimate corporate posting.
Score 0.7-0.9 = likely real but missing some signals.
Score 0.5-0.7 = unclear; check company existence.
Score <0.5 = suspicious (pay-to-apply, MLM, copy-paste JD with no specifics, no company info).

Job:
Title: {title}
Company: {company}
URL: {url}
Description: {description}
"""


def score_legitimacy(job: RawJob) -> tuple[float, list[str]]:
    prompt = _PROMPT.format(
        title=job.title,
        company=job.company,
        url=job.url,
        description=job.description[:4000],
    )
    data = extract_json_fast(prompt)
    score = float(data.get("score", 0.0))
    score = max(0.0, min(1.0, score))
    reasons = list(data.get("reasons") or [])
    return score, reasons
