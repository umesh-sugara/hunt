"""Resume-packet review queue and per-platform confidence ramp.

Spec: docs/superpowers/specs/2026-05-31-auto-apply-confidence-ramp-design.md

A platform starts in `review_first`: every tailored packet that passes the critic
is parked as a pending review instead of being submitted. Once the user has
approved `review_threshold` packets on that platform (and rejected none as
`serious` since), the platform becomes `trusted_auto` and clean packets go
straight to the submitter, logged here with status `auto` for audit.
"""
from __future__ import annotations

import asyncio
import re
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from beanie import PydanticObjectId

from hunt.config import get_settings
from hunt.submit.models import ConfidenceOut, ResumePacketReview, ReviewStatus
from hunt.submit.safety.rate_limiter import DAILY_CAPS

REVIEW_FIRST = "review_first"
TRUSTED_AUTO = "trusted_auto"

# Statuses that mean "this job already went through review; don't queue it again".
# Approved/auto are included: in form_fill_only mode the job stays "shortlisted"
# after the form is filled, so without them the next run would queue it again
# (or, once the platform is trusted, submit it a second time).
_BLOCKING_STATUSES = {
    ReviewStatus.PENDING.value,
    ReviewStatus.APPROVED.value,
    ReviewStatus.REJECTED.value,
    ReviewStatus.EDIT_REQUESTED.value,
    ReviewStatus.AUTO.value,
}


class ReviewStateError(ValueError):
    """Raised when a review decision doesn't fit the packet's current status."""


def _as_utc(value: datetime) -> datetime:
    # Mongo returns naive datetimes; everything here is stored in UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _decided_at(review: ResumePacketReview) -> datetime:
    return _as_utc(review.reviewed_at or review.created_at)


async def _platform_reviews(user_id: str, platform: str) -> list[ResumePacketReview]:
    return await ResumePacketReview.find(
        ResumePacketReview.user_id == user_id,
        ResumePacketReview.platform == platform,
    ).to_list()


def _counted_approvals(reviews: list[ResumePacketReview]) -> int:
    """Approvals since the most recent serious rejection (which resets trust)."""
    serious = [
        _decided_at(r) for r in reviews
        if r.status == ReviewStatus.REJECTED.value and r.serious
    ]
    cutoff = max(serious) if serious else None
    return sum(
        1 for r in reviews
        if r.status == ReviewStatus.APPROVED.value
        and (cutoff is None or _decided_at(r) >= cutoff)
    )


# Hosted ATS platforms: their final click is only automated when ATS_AUTO_SUBMIT is also on.
_HOSTED_ATS_PLATFORMS = frozenset({"greenhouse", "lever", "ashby", "workday"})


def auto_submit_exempt(platform: str) -> bool:
    """True when job applications on `platform` skip the approval ramp.

    Umesh's standing rule (CLAUDE.md "Minimal human dependency", 2026-11-02): job applications
    are submitted without asking. That is SUBMIT_MODE=auto_submit, and for hosted ATS also
    ATS_AUTO_SUBMIT (the submitter still hands the final click to a human without it).
    form_fill_only and any other mode keep the review-first ramp.
    """
    settings = get_settings()
    if (settings.submit_mode or "").lower().strip() != "auto_submit":
        return False
    if platform in _HOSTED_ATS_PLATFORMS and not settings.ats_auto_submit:
        return False
    return True


async def platform_phase(user_id: str, platform: str) -> str:
    if auto_submit_exempt(platform):
        return TRUSTED_AUTO
    threshold = get_settings().review_threshold
    approved = _counted_approvals(await _platform_reviews(user_id, platform))
    return TRUSTED_AUTO if approved >= threshold else REVIEW_FIRST


async def already_reviewed(user_id: str, job_id: str) -> bool:
    """True if this job already has a packet in the queue or decided."""
    existing = await ResumePacketReview.find(
        ResumePacketReview.user_id == user_id,
        ResumePacketReview.job_id == job_id,
    ).to_list()
    return any(r.status in _BLOCKING_STATUSES for r in existing)


async def record_packet(*, user_id: str, job, artifact, platform: str, status: str, review_id: str | None = None, parent_review_id: str | None = None) -> ResumePacketReview:
    """Store a packet as `pending` (review-first) or `auto` (trusted)."""
    matched, missing = keyword_overlap(job.description or "", _resume_text(artifact))
    verdict = artifact.critic_verdict
    doc = ResumePacketReview(
        user_id=user_id,
        job_id=str(job.id),
        artifact_id=str(artifact.id),
        platform=platform,
        company=job.company,
        title=job.title,
        url=job.url,
        status=status,
        critic_verdict=verdict.verdict,
        critic_score=verdict.score,
        critic_issues=list(verdict.issues),
        matched_keywords=matched,
        missing_keywords=missing,
        reviewed_at=datetime.now(timezone.utc) if status == ReviewStatus.AUTO.value else None,
    )
    if review_id:
        doc.id = PydanticObjectId(review_id)
    doc.parent_review_id = parent_review_id
    await doc.insert()
    return doc


async def get_owned(user_id: str, review_id: str) -> ResumePacketReview | None:
    try:
        doc = await ResumePacketReview.get(PydanticObjectId(review_id))
    except Exception:  # noqa: BLE001 — malformed id
        return None
    if doc is None or doc.user_id != user_id:
        return None
    return doc


async def _decide(user_id: str, review_id: str, *, status: str, notes: str | None, serious: bool = False) -> ResumePacketReview:
    doc = await get_owned(user_id, review_id)
    if doc is None:
        raise LookupError(review_id)
    # Conditional update on status == pending, so two concurrent approvals can't
    # both win and schedule two submissions.
    result = await ResumePacketReview.get_motor_collection().update_one(
        {"_id": doc.id, "user_id": user_id, "status": ReviewStatus.PENDING.value},
        {"$set": {
            "status": status,
            "notes": notes,
            "serious": serious,
            "reviewed_at": datetime.now(timezone.utc),
        }},
    )
    if result.modified_count != 1:
        current = await get_owned(user_id, review_id)
        raise ReviewStateError(f"packet is already {current.status if current else 'gone'}")
    return await get_owned(user_id, review_id)


async def approve(user_id: str, review_id: str, notes: str | None = None) -> ResumePacketReview:
    return await _decide(user_id, review_id, status=ReviewStatus.APPROVED.value, notes=notes)


async def reject(user_id: str, review_id: str, notes: str | None = None, serious: bool = False) -> ResumePacketReview:
    return await _decide(user_id, review_id, status=ReviewStatus.REJECTED.value, notes=notes, serious=serious)


async def request_edit(user_id: str, review_id: str, notes: str | None = None) -> ResumePacketReview:
    if not notes or not notes.strip():
        raise ReviewStateError("Reviewer notes are required")
    doc = await _decide(user_id, review_id, status=ReviewStatus.EDIT_REQUESTED.value, notes=notes.strip())
    return await regenerate_edit(user_id, str(doc.id))


async def regenerate_edit(user_id: str, review_id: str) -> ResumePacketReview:
    """Explicit, bounded edit recovery; this path never submits an application."""
    from hunt.apply.models import TailoredArtifact
    from hunt.apply.orchestrator import tailor_with_critic
    from hunt.apply.pdf import ensure_resume_pdf
    from hunt.jobs.models import Job
    from hunt.submit.tier_router import SUBMIT_GATE_SCORE

    doc = await get_owned(user_id, review_id)
    if doc is None:
        raise LookupError(review_id)
    if doc.status != ReviewStatus.EDIT_REQUESTED.value or not doc.notes or not doc.notes.strip():
        raise ReviewStateError("Packet is not awaiting an edit")
    now = datetime.now(timezone.utc)
    stale = now - timedelta(seconds=180)
    token = uuid4().hex
    collection = ResumePacketReview.get_motor_collection()
    # Publishing recovery always uses the previously persisted artifact and child ID.
    publishing = doc.edit_state == "publishing"
    condition = {"_id": doc.id, "user_id": user_id, "status": "edit_requested"}
    if publishing:
        condition.update({"edit_state": "publishing", "edit_token": doc.edit_token,
            "$or": [{"edit_error": {"$ne": None}}, {"edit_started_at": {"$lt": stale}}]})
    else:
        condition["$or"] = [
            {"edit_state": None}, {"edit_state": "failed"},
            {"edit_state": "running", "edit_started_at": {"$lt": stale}},
        ]
    claim = await collection.update_one(condition, {"$set": {
        "edit_state": "publishing" if publishing else "running",
        "edit_token": token, "edit_started_at": now, "edit_error": None,
    }})
    if claim.modified_count != 1:
        raise ReviewStateError("Regeneration is already running or completed")
    fence = {"_id": doc.id, "user_id": user_id, "edit_token": token}

    async def work():
        nonlocal publishing
        job = await Job.get(PydanticObjectId(doc.job_id))
        if job is None or job.user_id != user_id:
            raise ValueError("Job not found")
        if publishing:
            artifact = await TailoredArtifact.get(PydanticObjectId(doc.replacement_artifact_id))
            child_id = doc.replacement_review_id
        else:
            artifact = await tailor_with_critic(
                user_id=user_id, job_id=doc.job_id, reviewer_notes=[doc.notes],
                submit_after_pass=False,
            )
            child_id = doc.replacement_review_id or str(PydanticObjectId())
        if (artifact is None or artifact.user_id != user_id or artifact.job_id != doc.job_id
                or artifact.critic_verdict.verdict != "pass"
                or not artifact.critic_verdict.score >= SUBMIT_GATE_SCORE):
            raise ValueError("Edited packet failed identity or critic gate")
        await ensure_resume_pdf(artifact)
        if not publishing:
            result = await collection.update_one({**fence, "edit_state": "running"}, {"$set": {
                "edit_state": "publishing", "replacement_artifact_id": str(artifact.id),
                "replacement_review_id": child_id,
            }})
            if result.modified_count != 1:
                raise ReviewStateError("Regeneration claim expired")
            publishing = True
        child = await get_owned(user_id, child_id)
        if child is None:
            try:
                child = await record_packet(user_id=user_id, job=job, artifact=artifact,
                    platform=doc.platform, status="pending", review_id=child_id,
                    parent_review_id=str(doc.id))
            except Exception:
                child = await get_owned(user_id, child_id)
                if child is None:
                    raise
        if (child.parent_review_id != str(doc.id) or child.job_id != doc.job_id
                or child.artifact_id != str(artifact.id) or child.platform != doc.platform):
            raise ValueError("Replacement packet identity mismatch")
        completed = await collection.update_one(fence, {"$set": {"edit_state": "completed", "edit_error": None}})
        if completed.modified_count != 1:
            raise ReviewStateError("Regeneration claim expired")

    try:
        await asyncio.wait_for(work(), timeout=120)
    except asyncio.CancelledError:
        await collection.update_one(fence, {"$set": {
            "edit_state": "publishing" if publishing else "failed", "edit_error": "Regeneration interrupted",
        }})
        raise
    except Exception as exc:
        # Never expose provider errors or credentials; retain recoverable publication.
        await collection.update_one(fence, {"$set": {
            "edit_state": "publishing" if publishing else "failed",
            "edit_error": "Regeneration timed out" if isinstance(exc, TimeoutError) else f"Regeneration failed ({type(exc).__name__})",
        }})
    return await get_owned(user_id, review_id)


async def confidence_summary(user_id: str) -> list[ConfidenceOut]:
    threshold = get_settings().review_threshold
    rows = []
    for platform in DAILY_CAPS:
        reviews = await _platform_reviews(user_id, platform)
        approved = _counted_approvals(reviews)
        rows.append(ConfidenceOut(
            platform=platform,
            phase=TRUSTED_AUTO if approved >= threshold else REVIEW_FIRST,
            approved=approved,
            threshold=threshold,
            pending=sum(r.status == ReviewStatus.PENDING.value for r in reviews),
            rejected=sum(r.status == ReviewStatus.REJECTED.value for r in reviews),
            auto=sum(r.status == ReviewStatus.AUTO.value for r in reviews),
        ))
    return rows


# --- keyword coverage (shown on the review card; not a gate) -----------------

# Skills and tools recruiters screen for in AI / backend roles. Matched as whole words.
_SKILL_TERMS = {
    "python", "java", "javascript", "typescript", "go", "rust", "sql", "nosql", "c++",
    "fastapi", "flask", "django", "node", "react", "angular", "next.js",
    "llm", "llms", "genai", "rag", "langchain", "langgraph", "llamaindex", "crewai", "autogen",
    "mcp", "a2a", "agents", "agentic", "multi-agent", "prompt", "evals", "evaluation",
    "openai", "anthropic", "claude", "gemini", "bedrock", "vertex", "hugging", "transformers",
    "pytorch", "tensorflow", "keras", "scikit-learn", "sklearn", "xgboost", "nlp", "cv",
    "fine-tuning", "lora", "qlora", "embeddings", "vector", "faiss", "pinecone", "weaviate",
    "pgvector", "chroma", "milvus", "elasticsearch", "opensearch",
    "aws", "gcp", "azure", "docker", "kubernetes", "terraform", "ci/cd", "mlops", "mlflow",
    "airflow", "spark", "kafka", "databricks", "snowflake", "etl",
    "mongodb", "postgres", "postgresql", "mysql", "redis", "graphql", "rest", "grpc",
    "websockets", "voice", "livekit", "pipecat", "stt", "tts", "whisper", "playwright",
    "selenium", "microservices", "observability", "opentelemetry",
}
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#./-]*")


def _terms(text: str) -> set[str]:
    return {t.rstrip(".,") for t in _TOKEN.findall(text.lower())} & _SKILL_TERMS


def keyword_overlap(jd_text: str, resume_text: str) -> tuple[list[str], list[str]]:
    wanted = _terms(jd_text)
    have = _terms(resume_text)
    return sorted(wanted & have), sorted(wanted - have)


def _resume_text(artifact) -> str:
    resume = artifact.resume
    parts = [resume.headline, resume.summary]
    for block in resume.blocks:
        parts.append(block.heading)
        parts.extend(block.bullets)
        if block.body:
            parts.append(block.body)
    return "\n".join(p for p in parts if p)
