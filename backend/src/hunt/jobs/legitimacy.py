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


# Pulled from the company's own public ATS board API: the employer published it, no LLM check needed.
_OFFICIAL_BOARDS = {"greenhouse", "lever", "ashby"}


def score_legitimacy(job: RawJob) -> tuple[float, list[str]]:
    if job.source in _OFFICIAL_BOARDS:
        return 0.95, ["posted on the company's own ATS board"]
    prompt = _PROMPT.format(
        title=job.title,
        company=job.company,
        url=job.url,
        description=job.description[:4000],
    )
    try:
        data = extract_json_fast(prompt)
    except Exception as exc:  # a provider outage must not stop discovery
        return 0.5, [f"legitimacy check unavailable ({type(exc).__name__})"]
    score = float(data.get("score", 0.0))
    score = max(0.0, min(1.0, score))
    reasons = list(data.get("reasons") or [])
    return score, reasons
