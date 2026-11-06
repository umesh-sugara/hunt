from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone

from hunt.apply.tailor import analyze_jd
from hunt.jobs.legitimacy import score_legitimacy
from hunt.jobs.matcher import score_match
from hunt.jobs.models import Job, RawJob
from hunt.jobs.sources.base import JobSource
from hunt.logging import log
from hunt.persona.repo import PersonaRepo

# Preference multipliers (Umesh 2026-11-06): they order the queue, they never exclude a job.
_AI_TITLE = re.compile(r"\b(ai|ml|machine learning|genai|gen ai|generative|agentic|llm|nlp|deep learning|"
                       r"computer vision|voice ai|rag)\b", re.I)
_ADJ_TITLE = re.compile(r"\b(mlops|applied|forward[- ]deployed|solutions engineer|data scientist|research engineer)\b", re.I)
_SWE_TITLE = re.compile(r"\b(backend|back-end|python|data engineer|software engineer|full[- ]?stack|platform)\b", re.I)
_VISA = re.compile(r"visa sponsor|sponsorship|relocation", re.I)
_INDIA = re.compile(r"india|bengaluru|bangalore|hyderabad|pune|mumbai|delhi|gurgaon|gurugram|noida|chennai|"
                    r"kolkata|ahmedabad|jaipur|kochi", re.I)
_BLR = re.compile(r"bengaluru|bangalore", re.I)
_TOP_LEVEL = {"staff", "principal", "architect", "scientist"}
_MAX_FACTOR = 1.25 * 1.10 * 1.15 * 1.0   # best location * salary * title * level


def _salary_lakhs(salary_min: float | None) -> float | None:
    """Best-effort INR lakhs: <1000 is already LPA, <1M is taken as annual USD, else annual INR."""
    if not salary_min:
        return None
    if salary_min < 1000:
        return salary_min
    if salary_min < 1_000_000:
        return salary_min * 85 / 100_000
    return salary_min / 100_000


def _rank_score(*, match: float, legitimacy: float, remote: bool, salary_min: float | None,
                title: str = "", location: str | None = None, description: str = "",
                years_required: int | None = None, seniority: str | None = None) -> float:
    base = 0.6 * match + 0.4 * legitimacy
    loc = location or ""
    if remote or "remote" in loc.lower():
        f_loc = 1.25
    elif _BLR.search(loc):
        f_loc = 1.15
    elif _INDIA.search(loc):
        f_loc = 1.05
    elif _VISA.search(description or ""):
        f_loc = 0.95
    else:
        f_loc = 0.85
    lakhs = _salary_lakhs(salary_min)
    f_sal = 1.0 if lakhs is None else 1.10 if lakhs >= 40 else 1.05 if lakhs >= 30 else 0.9
    f_title = 1.15 if _AI_TITLE.search(title) else 1.05 if _ADJ_TITLE.search(title) else 1.0 if _SWE_TITLE.search(title) else 0.9
    if (seniority or "").lower() in _TOP_LEVEL or (years_required or 0) > 5:
        f_level = 0.8
    elif (seniority or "").lower() == "senior":
        f_level = 0.95
    else:
        f_level = 1.0
    return min(1.0, base * f_loc * f_sal * f_title * f_level / _MAX_FACTOR)


async def hunt(
    *,
    user_id: str,
    sources: list[JobSource],
    query: str | None = None,
    per_source_limit: int = 25,
    legitimacy_threshold: float = 0.0,  # store everything; UI filters
    guard=None,
    source_outcomes: dict | None = None,
) -> list[Job]:
    persona = PersonaRepo(user_id).fetch()

    raw_jobs: list[RawJob] = []
    for src in sources:
        if guard: await guard()
        try:
            raw_jobs.extend(await src.fetch(query=query, limit=per_source_limit))
            if source_outcomes is not None: source_outcomes[src.name] = "ok"
        except Exception as exc:  # source-level failures shouldn't kill the run
            log.warning("source_fetch_failed", source=src.name, error=str(exc))
            if source_outcomes is not None: source_outcomes[src.name] = "failed"

    persisted: list[Job] = []
    for raw in raw_jobs:
        existing = await Job.find_one(
            Job.user_id == user_id,
            Job.source == raw.source,
            Job.external_id == raw.external_id,
        )
        if existing:
            continue

        # Score in parallel where possible; one job that cannot be scored never stops the run
        try:
            legitimacy_task = asyncio.to_thread(score_legitimacy, raw)
            match_task = asyncio.to_thread(score_match, persona, f"{raw.title} {raw.description}")
            (legit, reasons), match = await asyncio.gather(legitimacy_task, match_task)
        except Exception as exc:
            log.warning("job_scoring_failed", source=raw.source, external_id=raw.external_id, error=type(exc).__name__)
            continue
        if guard: await guard()

        if legit < legitimacy_threshold:
            continue

        jd = analyze_jd(raw.title, raw.description)
        rank = _rank_score(match=match, legitimacy=legit, remote=raw.remote, salary_min=raw.salary_min,
                           title=raw.title, location=raw.location, description=raw.description,
                           years_required=jd.years_required, seniority=jd.seniority)

        job = Job(
            user_id=user_id,
            source=raw.source,
            external_id=raw.external_id,
            title=raw.title,
            company=raw.company,
            url=raw.url,
            description=raw.description,
            location=raw.location,
            remote=raw.remote,
            posted_at=raw.posted_at,
            salary_min=raw.salary_min,
            salary_max=raw.salary_max,
            legitimacy_score=legit,
            legitimacy_reasons=reasons,
            match_score=match,
            rank_score=rank,
            years_required=jd.years_required,
            seniority=jd.seniority,
            role_family=jd.role_family,
            status="discovered",
            discovered_at=datetime.now(timezone.utc),
        )
        if guard: await guard()
        await job.insert()
        persisted.append(job)

        from hunt.cockpit.bus import event_bus
        await event_bus.emit(
            user_id=user_id, kind="job_discovered", agent="hunter",
            summary=f"{raw.title} @ {raw.company}",
            payload={"job_id": str(job.id), "rank_score": job.rank_score, "match_score": match, "legitimacy_score": legit},
        )

    log.info("hunt_complete", user_id=user_id, found=len(raw_jobs), persisted=len(persisted))
    from hunt.cockpit.bus import event_bus
    await event_bus.emit(
        user_id=user_id, kind="hunt_completed", agent="hunter",
        summary=f"Hunt complete · {len(persisted)} new jobs from {len(raw_jobs)} fetched",
        payload={"new": len(persisted), "fetched": len(raw_jobs)},
    )
    return persisted
