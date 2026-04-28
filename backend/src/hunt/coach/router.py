from __future__ import annotations

from datetime import datetime, timezone

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, status

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.coach.models import (
    AnswerSubmission,
    CoachSession,
    CoachSessionOut,
    CoachTurn,
    ReflectionSubmission,
)
from hunt.coach.question_bank import generate_question_bank
from hunt.coach.scorer import score_answer
from hunt.jobs.models import Job
from hunt.persona.repo import PersonaRepo


router = APIRouter()


def _to_out(s: CoachSession) -> CoachSessionOut:
    return CoachSessionOut(
        id=str(s.id),
        job_id=s.job_id,
        questions=s.questions,
        turns=s.turns,
        actual_questions_asked=s.actual_questions_asked,
        user_rating=s.user_rating,
        user_notes=s.user_notes,
        created_at=s.created_at,
        completed_at=s.completed_at,
    )


@router.post("/{job_id}/start", response_model=CoachSessionOut, status_code=status.HTTP_201_CREATED)
async def start_session(job_id: str, user: User = Depends(get_current_user)) -> CoachSessionOut:
    try:
        job = await Job.get(PydanticObjectId(job_id))
    except Exception:
        raise HTTPException(404, "job not found") from None
    if job is None or job.user_id != str(user.id):
        raise HTTPException(404, "job not found")

    persona = PersonaRepo(str(user.id)).fetch()
    questions = await generate_question_bank(
        persona=persona,
        jd_title=job.title,
        jd_company=job.company,
        jd_description=job.description,
    )
    sess = CoachSession(user_id=str(user.id), job_id=job_id, questions=questions)
    await sess.insert()
    from hunt.cockpit.bus import event_bus
    await event_bus.emit(
        user_id=str(user.id), kind="coach_started", agent="coach",
        summary=f"Coach session for {job.title} @ {job.company}",
        payload={"session_id": str(sess.id), "job_id": job_id, "questions": len(sess.questions)},
    )
    return _to_out(sess)


@router.get("/{session_id}", response_model=CoachSessionOut)
async def get_session(session_id: str, user: User = Depends(get_current_user)) -> CoachSessionOut:
    try:
        s = await CoachSession.get(PydanticObjectId(session_id))
    except Exception:
        raise HTTPException(404, "session not found") from None
    if s is None or s.user_id != str(user.id):
        raise HTTPException(404, "session not found")
    return _to_out(s)


@router.post("/{session_id}/answer", response_model=CoachSessionOut)
async def submit_answer(
    session_id: str,
    payload: AnswerSubmission,
    user: User = Depends(get_current_user),
) -> CoachSessionOut:
    try:
        s = await CoachSession.get(PydanticObjectId(session_id))
    except Exception:
        raise HTTPException(404, "session not found") from None
    if s is None or s.user_id != str(user.id):
        raise HTTPException(404, "session not found")

    question = next((q for q in s.questions if q.id == payload.question_id), None)
    if question is None:
        raise HTTPException(400, "unknown question_id")

    score = await score_answer(question=question, answer=payload.answer_text)
    turn = CoachTurn(question_id=payload.question_id, answer_text=payload.answer_text, score=score)
    s.turns.append(turn)
    await s.save()
    from hunt.cockpit.bus import event_bus
    await event_bus.emit(
        user_id=str(user.id), kind="coach_answer_scored", agent="coach",
        summary=f"Answer scored · overall {score.overall:.1f}/5",
        payload={"session_id": session_id, "score": score.overall},
    )
    return _to_out(s)


@router.post("/{session_id}/reflect", response_model=CoachSessionOut)
async def reflect(
    session_id: str,
    payload: ReflectionSubmission,
    user: User = Depends(get_current_user),
) -> CoachSessionOut:
    try:
        s = await CoachSession.get(PydanticObjectId(session_id))
    except Exception:
        raise HTTPException(404, "session not found") from None
    if s is None or s.user_id != str(user.id):
        raise HTTPException(404, "session not found")

    s.actual_questions_asked = payload.actual_questions_asked
    s.user_rating = payload.user_rating
    s.user_notes = payload.user_notes
    s.completed_at = datetime.now(timezone.utc)
    await s.save()
    return _to_out(s)


@router.get("", response_model=list[CoachSessionOut])
async def list_sessions(user: User = Depends(get_current_user)) -> list[CoachSessionOut]:
    sessions = await CoachSession.find(CoachSession.user_id == str(user.id)).sort(-CoachSession.created_at).to_list()
    return [_to_out(s) for s in sessions]
