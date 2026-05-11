from __future__ import annotations

from beanie import PydanticObjectId

from hunt.apply.critic import critique
from hunt.apply.models import TailoredArtifact
from hunt.apply.tailor import TailorOutput, tailor_for_job
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.repo import PersonaRepo


MAX_REVISIONS = 2
SUBMIT_GATE_SCORE = 0.80  # matches hunt.submit.tier_router.SUBMIT_GATE_SCORE


async def tailor_with_critic(
    *,
    user_id: str,
    job_id: str,
    submit_after_pass: bool = False,
) -> TailoredArtifact:
    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        raise ValueError("job not found")

    persona = PersonaRepo(user_id).fetch()

    from hunt.cockpit.bus import event_bus
    await event_bus.emit(user_id=user_id, kind="tailor_started", agent="tailor",
                          summary=f"Tailoring resume for {job.title} @ {job.company}",
                          payload={"job_id": job_id})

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
        await event_bus.emit(
            user_id=user_id, kind="critic_verdict", agent="critic",
            summary=f"Critic: {verdict.verdict} ({verdict.score:.2f}) for {job.company}",
            severity="block" if verdict.verdict == "block" else ("warn" if verdict.verdict == "revise" else "info"),
            payload={"job_id": job_id, "verdict": verdict.verdict, "score": verdict.score, "issues": verdict.issues, "attempt": attempt},
        )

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
    await event_bus.emit(
        user_id=user_id, kind="tailor_completed", agent="tailor",
        summary=f"Tailor done · {verdict.verdict}",
        payload={"job_id": job_id, "revisions": doc.revision_count},
    )

    if (
        submit_after_pass
        and verdict.verdict == "pass"
        and verdict.score >= SUBMIT_GATE_SCORE
    ):
        # Lazy import to avoid circular: submit.orchestrator imports apply.orchestrator
        from hunt.submit.orchestrator import attempt_single

        await attempt_single(
            user_id=user_id, job_id=job_id, artifact_id=str(doc.id)
        )

    return doc
