from __future__ import annotations

from beanie import PydanticObjectId

from hunt.apply.critic import critique
from hunt.apply.models import TailoredArtifact
from hunt.apply.tailor import TailorOutput, tailor_for_job
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.repo import PersonaRepo


MAX_REVISIONS = 2


async def tailor_with_critic(*, user_id: str, job_id: str) -> TailoredArtifact:
    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        raise ValueError("job not found")

    persona = PersonaRepo(user_id).fetch()

    revision_notes: list[str] = []
    artifact: TailorOutput | None = None
    verdict = None

    for attempt in range(MAX_REVISIONS + 1):
        artifact = await tailor_for_job(
            persona=persona,
            jd_title=job.title,
            jd_company=job.company,
            jd_description=job.description,
            revision_notes=revision_notes if revision_notes else None,
        )
        verdict = await critique(
            artifact=artifact,
            jd_title=job.title,
            jd_description=job.description,
        )
        log.info("tailor_critic_attempt", user_id=user_id, job_id=job_id, attempt=attempt, verdict=verdict.verdict, score=verdict.score)

        if verdict.verdict in {"pass", "block"}:
            break
        revision_notes = verdict.issues

    assert artifact is not None and verdict is not None

    # Replace any prior artifact for this (user, job)
    await TailoredArtifact.find(
        TailoredArtifact.user_id == user_id,
        TailoredArtifact.job_id == job_id,
    ).delete()

    doc = TailoredArtifact(
        user_id=user_id,
        job_id=job_id,
        resume=artifact.resume,
        cover_letter=artifact.cover_letter,
        critic_verdict=verdict,
        revision_count=attempt,
    )
    await doc.insert()
    return doc
