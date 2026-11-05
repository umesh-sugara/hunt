from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from hunt.apply.tailor import analyze_jd
from hunt.jobs.legitimacy import score_legitimacy
from hunt.jobs.matcher import score_match
from hunt.jobs.models import Job, RawJob
from hunt.jobs.sources.base import JobSource
from hunt.logging import log
from hunt.persona.repo import PersonaRepo


def _rank_score(*, match: float, legitimacy: float, remote: bool, salary_min: float | None) -> float:
    base = 0.6 * match + 0.4 * legitimacy
    if remote:
        base *= 1.05
    if salary_min and salary_min >= 100000:
        base *= 1.05
    return min(1.0, base)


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

        # Score in parallel where possible
        legitimacy_task = asyncio.to_thread(score_legitimacy, raw)
        match_task = asyncio.to_thread(score_match, persona, f"{raw.title} {raw.description}")
        (legit, reasons), match = await asyncio.gather(legitimacy_task, match_task)
        if guard: await guard()

        if legit < legitimacy_threshold:
            continue

        rank = _rank_score(match=match, legitimacy=legit, remote=raw.remote, salary_min=raw.salary_min)
        jd = analyze_jd(raw.title, raw.description)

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
