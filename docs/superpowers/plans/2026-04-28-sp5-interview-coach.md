# SP-5 — Interview Coach Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Given a Job + Persona, generate a stratified interview-prep question bank, run an interactive mock interview where the user types answers and the coach scores each (STAR coverage, technical depth, clarity, conciseness), and capture post-interview reflections (what was actually asked) so the system learns over time. After this sub-project, an authenticated user opens any Job → "Coach" → starts a session → receives 30 scored questions with feedback → can mark a real interview as done and submit reflections that feed SP-6.

**Architecture:**
- `CoachSession` Beanie doc holds the full Q&A trace + scores
- `question_bank.py` generates 30 stratified questions using Gemini DEEP with persona + JD context
- `scorer.py` evaluates each answer using Gemini DEEP with structured output
- `router.py` exposes session lifecycle endpoints
- Frontend: `/coach/{job_id}` interactive page

**Tech Stack:** Existing — Gemini DEEP via `hunt.llm.extract_json`, Beanie, FastAPI, Next.js.

---

## File Structure

**Backend new:**
- `backend/src/hunt/coach/__init__.py`
- `backend/src/hunt/coach/models.py` — `CoachSession`, `QuestionBank`, `Question`, `CoachTurn`, `AnswerScore`
- `backend/src/hunt/coach/question_bank.py` — generate 30 stratified questions
- `backend/src/hunt/coach/scorer.py` — score a single answer
- `backend/src/hunt/coach/router.py` — `/coach/*` REST
- `backend/tests/test_coach_question_bank.py`
- `backend/tests/test_coach_scorer.py`
- `backend/tests/test_coach_api.py`

**Backend modified:**
- `backend/src/hunt/main.py` — register CoachSession; include `/coach` router

**Frontend new:**
- `frontend/lib/coach.ts`
- `frontend/app/(app)/coach/[jobId]/page.tsx`

**Frontend modified:**
- `frontend/app/(app)/jobs/page.tsx` — add "Coach" button per job (alongside Tailor)
- `frontend/app/(app)/dashboard/page.tsx` — add quick-link to recent coach sessions if any

---

## Phase A — Models + Question Bank

### Task A1: CoachSession + Question models

**Files:** `backend/src/hunt/coach/__init__.py`, `coach/models.py`, modify `main.py`

- [ ] Write `__init__.py`: `"""Interview Coach: prep, mock, reflection."""`

- [ ] Write `models.py`:

```python
from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class Question(BaseModel):
    id: str
    category: str  # behavioral | technical | system_design | company_fit
    text: str
    rationale: str | None = None  # why this question for THIS persona/JD


class AnswerScore(BaseModel):
    overall: float  # 1-5
    star_coverage: float  # 1-5; behavioral only
    depth: float  # 1-5
    clarity: float  # 1-5
    conciseness: float  # 1-5
    suggestions: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)


class CoachTurn(BaseModel):
    question_id: str
    answer_text: str
    score: AnswerScore | None = None
    answered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CoachSession(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    questions: list[Question]
    turns: list[CoachTurn] = Field(default_factory=list)
    actual_questions_asked: list[str] = Field(default_factory=list)  # post-interview reflection
    user_rating: int | None = None  # 1-5; how did the real interview feel
    user_notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None

    class Settings:
        name = "coach_sessions"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
        ]


class CoachSessionOut(BaseModel):
    id: str
    job_id: str
    questions: list[Question]
    turns: list[CoachTurn]
    actual_questions_asked: list[str]
    user_rating: int | None
    user_notes: str | None
    created_at: datetime
    completed_at: datetime | None


class AnswerSubmission(BaseModel):
    question_id: str
    answer_text: str = Field(..., min_length=1, max_length=10000)


class ReflectionSubmission(BaseModel):
    actual_questions_asked: list[str] = Field(default_factory=list)
    user_rating: int = Field(..., ge=1, le=5)
    user_notes: str | None = Field(None, max_length=4000)
```

- [ ] Modify `main.py` lifespan registration:
```python
    from hunt.coach.models import CoachSession
    await init_db([User, Session, Job, TailoredArtifact, EmailAccount, EmailMessage, Interview, CoachSession])
```

- [ ] Commit:
```
git add backend/src/hunt/coach/__init__.py backend/src/hunt/coach/models.py backend/src/hunt/main.py
git commit -m "feat(coach): CoachSession + Question + AnswerScore models"
```

---

### Task A2: Question bank generator — TDD

**Files:** `backend/src/hunt/coach/question_bank.py`, `backend/tests/test_coach_question_bank.py`

- [ ] Write failing test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.coach.question_bank import generate_question_bank
from hunt.persona.models import ExperienceIn, PersonaIn, SkillIn


@pytest.mark.asyncio
async def test_generate_returns_30_stratified_questions():
    persona = PersonaIn(
        full_name="Alice",
        headline="Backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme")],
    )

    fake = {
        "questions": [
            {"category": "behavioral", "text": f"Tell me about a time {i}", "rationale": "..."}
            for i in range(8)
        ] + [
            {"category": "technical", "text": f"How would you do X{i}", "rationale": "..."}
            for i in range(8)
        ] + [
            {"category": "system_design", "text": f"Design Y{i}", "rationale": "..."}
            for i in range(7)
        ] + [
            {"category": "company_fit", "text": f"Why us {i}", "rationale": "..."}
            for i in range(7)
        ]
    }

    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake)):
        bank = await generate_question_bank(
            persona=persona, jd_title="Backend Engineer", jd_company="Foo", jd_description="Python role"
        )

    assert len(bank) == 30
    cats = [q.category for q in bank]
    assert "behavioral" in cats and "technical" in cats and "system_design" in cats and "company_fit" in cats
    assert all(q.id and q.text for q in bank)


@pytest.mark.asyncio
async def test_generate_assigns_unique_ids():
    persona = PersonaIn(full_name="Alice")
    fake = {"questions": [{"category": "behavioral", "text": f"q{i}"} for i in range(30)]}
    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake)):
        bank = await generate_question_bank(
            persona=persona, jd_title="X", jd_company="Y", jd_description="Z"
        )
    assert len({q.id for q in bank}) == 30
```

- [ ] Run failing.

- [ ] Implement `question_bank.py`:

```python
from __future__ import annotations

from uuid import uuid4

from hunt.coach.models import Question
from hunt.llm import extract_json
from hunt.persona.models import PersonaIn


_SYSTEM = """You are an expert interview coach generating a tailored question bank.

Given a candidate persona and a target job, produce exactly 30 high-quality interview
questions stratified across four categories:

- 8 BEHAVIORAL: STAR-format situational questions referencing the candidate's
  actual experience and projects, framed for THIS role.
- 8 TECHNICAL: questions probing the specific skills the JD requires, calibrated
  to the candidate's seniority. Mix of concept + practical.
- 7 SYSTEM_DESIGN: open-ended design questions matching the role's domain.
- 7 COMPANY_FIT: motivation, values, why-this-company questions.

Return ONLY this JSON:
{
  "questions": [
    {"category": "behavioral"|"technical"|"system_design"|"company_fit",
     "text": string,
     "rationale": string|null},
    ...
  ]
}

Rules:
- Reference real items from the persona (companies, projects, skills) where natural.
- Calibrate difficulty to the candidate's seniority — don't ask juniors L7-staff questions.
- "rationale" briefly explains why THIS question for THIS candidate/role.
- No prose around JSON. JSON only.
"""


def _persona_block(p: PersonaIn) -> str:
    parts = []
    if p.full_name: parts.append(f"Name: {p.full_name}")
    if p.headline: parts.append(f"Headline: {p.headline}")
    if p.skills: parts.append("Skills: " + ", ".join(s.name for s in p.skills))
    for e in p.experiences:
        parts.append(f"- {e.title} at {e.company} ({e.start_date or '?'} - {e.end_date or 'Present'})")
    for pr in p.projects:
        parts.append(f"- Project: {pr.name} ({pr.primary_language or '?'})")
    return "\n".join(parts)


async def generate_question_bank(
    *,
    persona: PersonaIn,
    jd_title: str,
    jd_company: str,
    jd_description: str,
) -> list[Question]:
    user_content = (
        "=== CANDIDATE ===\n"
        f"{_persona_block(persona)}\n\n"
        "=== TARGET ROLE ===\n"
        f"Title: {jd_title}\n"
        f"Company: {jd_company}\n"
        f"Description:\n{jd_description[:6000]}\n"
    )
    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=8000)
    qs = data.get("questions") or []
    return [
        Question(
            id=str(uuid4()),
            category=q.get("category", "behavioral"),
            text=q.get("text", ""),
            rationale=q.get("rationale"),
        )
        for q in qs
    ][:30]
```

- [ ] Run, expect 2 passed.

- [ ] Commit:
```
git add backend/src/hunt/coach/question_bank.py backend/tests/test_coach_question_bank.py
git commit -m "feat(coach): question bank generator (30 stratified, persona-aware)"
```

---

## Phase B — Scorer + API

### Task B1: Answer scorer — TDD

**Files:** `backend/src/hunt/coach/scorer.py`, `backend/tests/test_coach_scorer.py`

- [ ] Write failing test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.coach.scorer import score_answer
from hunt.coach.models import Question


@pytest.mark.asyncio
async def test_score_returns_structured_score():
    fake = {
        "overall": 4.0, "star_coverage": 4.5, "depth": 3.5, "clarity": 4.0, "conciseness": 4.0,
        "strengths": ["Clear situation"], "suggestions": ["Quantify impact"],
    }
    q = Question(id="q1", category="behavioral", text="Tell me about a time you led a migration.")
    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake)):
        s = await score_answer(question=q, answer="When I led the X migration at Acme...")
    assert s.overall == 4.0
    assert "Quantify impact" in s.suggestions


@pytest.mark.asyncio
async def test_score_clamps_values_to_1_5():
    fake = {
        "overall": 7.0, "star_coverage": 0.5, "depth": 4.0, "clarity": 4.0, "conciseness": 4.0,
        "strengths": [], "suggestions": [],
    }
    q = Question(id="q1", category="behavioral", text="Q")
    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake)):
        s = await score_answer(question=q, answer="A")
    assert 1.0 <= s.overall <= 5.0
    assert 1.0 <= s.star_coverage <= 5.0
```

- [ ] Run failing.

- [ ] Implement `scorer.py`:

```python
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
```

- [ ] Run, expect 2 passed.

- [ ] Commit:
```
git add backend/src/hunt/coach/scorer.py backend/tests/test_coach_scorer.py
git commit -m "feat(coach): answer scorer with structured rubric"
```

---

### Task B2: Coach API + main.py wiring

**Files:** `backend/src/hunt/coach/router.py`, modify `main.py`

- [ ] Write `router.py`:

```python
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
```

- [ ] Modify `main.py` to include coach router:
```python
    from hunt.coach.router import router as coach_router
    app.include_router(coach_router, prefix="/coach", tags=["coach"])
```

- [ ] Commit:
```
git add backend/src/hunt/coach/router.py backend/src/hunt/main.py
git commit -m "feat(coach): /coach REST API (start, answer, reflect, list)"
```

---

### Task B3: Coach API E2E test

**Files:** `backend/tests/test_coach_api.py`

- [ ] Write test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_coach_requires_auth(client):
    r = await client.post("/coach/somejobid/start")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_coach_full_flow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    await client.post("/auth/signup", json={"email": "c@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    job = Job(
        user_id=user_id, source="manual", external_id="x1",
        title="Backend Engineer", company="Foo", url="https://foo.co",
        description="Python role.",
        legitimacy_score=0.9, legitimacy_reasons=["ok"],
        match_score=0.8, rank_score=0.85,
    )
    await job.insert()

    fake_questions = {"questions": [
        {"category": "behavioral", "text": "Tell me about a time you led a project.", "rationale": "Leadership signal."},
        {"category": "technical", "text": "Explain Python's GIL.", "rationale": "Core language depth."},
    ]}
    fake_score = {
        "overall": 4.0, "star_coverage": 4.0, "depth": 4.0, "clarity": 4.0, "conciseness": 4.0,
        "strengths": ["clear structure"], "suggestions": ["quantify impact"],
    }

    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake_questions)):
        r = await client.post(f"/coach/{job.id}/start")

    assert r.status_code == 201
    sess = r.json()
    assert len(sess["questions"]) == 2
    qid = sess["questions"][0]["id"]
    sess_id = sess["id"]

    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake_score)):
        r2 = await client.post(
            f"/coach/{sess_id}/answer",
            json={"question_id": qid, "answer_text": "I led a billing migration at Acme..."},
        )

    assert r2.status_code == 200
    sess2 = r2.json()
    assert len(sess2["turns"]) == 1
    assert sess2["turns"][0]["score"]["overall"] == 4.0
    assert "quantify impact" in sess2["turns"][0]["score"]["suggestions"]

    r3 = await client.post(
        f"/coach/{sess_id}/reflect",
        json={"actual_questions_asked": ["What's your favourite project?"], "user_rating": 4, "user_notes": "Felt fine."},
    )
    assert r3.status_code == 200
    sess3 = r3.json()
    assert sess3["user_rating"] == 4
    assert sess3["completed_at"] is not None

    r4 = await client.get("/coach")
    assert r4.status_code == 200
    assert len(r4.json()) == 1
```

- [ ] Run, expect 2 passed.

- [ ] Commit:
```
git add backend/tests/test_coach_api.py
git commit -m "test(coach): E2E test for start/answer/reflect/list"
```

---

## Phase C — Frontend + Smoke + Tag

### Task C1: Frontend hooks

**Files:** `frontend/lib/coach.ts`

- [ ] Write `coach.ts`:

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Question = { id: string; category: string; text: string; rationale?: string | null };
export type AnswerScore = {
  overall: number; star_coverage: number; depth: number; clarity: number; conciseness: number;
  strengths: string[]; suggestions: string[];
};
export type CoachTurn = { question_id: string; answer_text: string; score: AnswerScore | null; answered_at: string };
export type CoachSession = {
  id: string; job_id: string;
  questions: Question[];
  turns: CoachTurn[];
  actual_questions_asked: string[];
  user_rating: number | null;
  user_notes: string | null;
  created_at: string;
  completed_at: string | null;
};

export function useStartCoach() {
  return useMutation({
    mutationFn: (jobId: string) => api<CoachSession>(`/coach/${jobId}/start`, { method: "POST" }),
  });
}

export function useCoachSession(sessionId: string | null) {
  return useQuery<CoachSession | null>({
    enabled: !!sessionId,
    queryKey: ["coach", sessionId],
    queryFn: () => sessionId ? api<CoachSession>(`/coach/${sessionId}`) : Promise.resolve(null),
  });
}

export function useSubmitAnswer(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { question_id: string; answer_text: string }) =>
      api<CoachSession>(`/coach/${sessionId}/answer`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["coach", sessionId], data),
  });
}

export function useReflect(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { actual_questions_asked: string[]; user_rating: number; user_notes: string | null }) =>
      api<CoachSession>(`/coach/${sessionId}/reflect`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["coach", sessionId], data),
  });
}
```

- [ ] Commit:
```
git add frontend/lib/coach.ts
git commit -m "feat(frontend): coach hooks"
```

---

### Task C2: Coach page

**Files:** `frontend/app/(app)/coach/[jobId]/page.tsx`

- [ ] Write the page:

```tsx
"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "../../../../lib/auth";
import { useReflect, useStartCoach, useSubmitAnswer, type CoachSession } from "../../../../lib/coach";

export default function CoachPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const start = useStartCoach();
  const [session, setSession] = useState<CoachSession | null>(null);
  const [currentQ, setCurrentQ] = useState(0);
  const [answer, setAnswer] = useState("");
  const submit = useSubmitAnswer(session?.id ?? "");
  const reflect = useReflect(session?.id ?? "");
  const [reflectMode, setReflectMode] = useState(false);
  const [actualQs, setActualQs] = useState("");
  const [rating, setRating] = useState(4);
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  async function begin() {
    try {
      const s = await start.mutateAsync(jobId);
      setSession(s);
    } catch (e) { alert((e as Error).message); }
  }

  async function next() {
    if (!session || !answer.trim()) return;
    const q = session.questions[currentQ];
    try {
      const updated = await submit.mutateAsync({ question_id: q.id, answer_text: answer });
      setSession(updated);
      setAnswer("");
      if (currentQ + 1 < session.questions.length) setCurrentQ((i) => i + 1);
      else setReflectMode(true);
    } catch (e) { alert((e as Error).message); }
  }

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  if (!session) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
        <header className="border-b border-rule pb-4">
          <h1 className="font-serif text-3xl">Interview Coach</h1>
          <p className="text-muted mt-2">Generate a 30-question prep bank tailored to this job + your persona.</p>
        </header>
        <button onClick={begin} disabled={start.isPending} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
          {start.isPending ? "Generating…" : "Start coaching session"}
        </button>
      </main>
    );
  }

  if (reflectMode || session.completed_at) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
        <header className="border-b border-rule pb-4">
          <h1 className="font-serif text-3xl">Post-Interview Reflection</h1>
        </header>
        {!session.completed_at ? (
          <div className="space-y-4">
            <label className="block">
              <span className="text-sm text-muted">Questions actually asked (one per line)</span>
              <textarea value={actualQs} onChange={(e) => setActualQs(e.target.value)} className="mt-1 w-full h-32 border border-rule p-2 bg-transparent" />
            </label>
            <label className="block">
              <span className="text-sm text-muted">How did it feel? 1-5</span>
              <input type="number" min={1} max={5} value={rating} onChange={(e) => setRating(parseInt(e.target.value))} className="ml-2 border-b border-rule bg-transparent w-16" />
            </label>
            <label className="block">
              <span className="text-sm text-muted">Notes</span>
              <textarea value={notes} onChange={(e) => setNotes(e.target.value)} className="mt-1 w-full h-24 border border-rule p-2 bg-transparent" />
            </label>
            <button
              onClick={async () => {
                try {
                  const updated = await reflect.mutateAsync({
                    actual_questions_asked: actualQs.split("\n").map((x) => x.trim()).filter(Boolean),
                    user_rating: rating,
                    user_notes: notes || null,
                  });
                  setSession(updated);
                } catch (e) { alert((e as Error).message); }
              }}
              disabled={reflect.isPending}
              className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
            >
              {reflect.isPending ? "Saving…" : "Save reflection"}
            </button>
          </div>
        ) : (
          <p className="text-muted">Reflection saved. Thank you.</p>
        )}
        <button onClick={() => router.push("/jobs")} className="text-sm underline text-muted">← Back to jobs</button>
      </main>
    );
  }

  const q = session.questions[currentQ];
  const lastTurn = session.turns[session.turns.length - 1];

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Coach</h1>
        <span className="text-sm text-muted">Question {currentQ + 1} / {session.questions.length}</span>
      </header>

      <section>
        <p className="text-xs uppercase tracking-wider text-muted">{q.category.replace("_", " ")}</p>
        <p className="font-serif text-xl mt-2">{q.text}</p>
        {q.rationale && <p className="text-xs text-muted mt-2 italic">{q.rationale}</p>}
      </section>

      <textarea
        value={answer}
        onChange={(e) => setAnswer(e.target.value)}
        placeholder="Your answer…"
        className="w-full h-48 border border-rule p-3 bg-transparent text-sm"
      />

      <div className="flex justify-between items-center">
        <button onClick={() => setReflectMode(true)} className="text-sm underline text-muted">Skip to reflection</button>
        <button onClick={next} disabled={!answer.trim() || submit.isPending} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
          {submit.isPending ? "Scoring…" : "Submit & next"}
        </button>
      </div>

      {lastTurn?.score && (
        <section className="border border-rule p-4 text-sm space-y-2">
          <div className="text-xs uppercase tracking-wider text-muted">Last answer score</div>
          <div>Overall: <strong>{lastTurn.score.overall.toFixed(1)}</strong> · Depth {lastTurn.score.depth.toFixed(1)} · Clarity {lastTurn.score.clarity.toFixed(1)}</div>
          {lastTurn.score.strengths.length > 0 && (
            <div><span className="text-muted">Strengths:</span> {lastTurn.score.strengths.join(", ")}</div>
          )}
          {lastTurn.score.suggestions.length > 0 && (
            <div><span className="text-muted">Suggestions:</span> {lastTurn.score.suggestions.join(", ")}</div>
          )}
        </section>
      )}
    </main>
  );
}
```

- [ ] Commit:
```
git add "frontend/app/(app)/coach/[jobId]/page.tsx"
git commit -m "feat(frontend): interactive coach session page"
```

---

### Task C3: Add Coach button to Jobs page

**Files:** modify `frontend/app/(app)/jobs/page.tsx`

- [ ] In the `JobCard` component (defined at the bottom of the file), add a Coach button next to the existing Tailor button. Add this button right after the Tailor button:

```tsx
        <button
          onClick={() => router.push(`/coach/${job.id}`)}
          className="border border-ink px-4 py-2 text-sm hover:bg-ink hover:text-paper transition"
        >
          Coach
        </button>
```

You'll need `useRouter` imported in the JobCard. If it's not already there, add at the top of the file:
```tsx
import { useRouter } from "next/navigation";
```

And inside `JobCard`:
```tsx
const router = useRouter();
```

- [ ] Commit:
```
git add "frontend/app/(app)/jobs/page.tsx"
git commit -m "feat(frontend): Coach button on each job card"
```

---

### Task C4: Run all tests + tag

- [ ] Full backend suite:
```
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```
Expect ≥ 70 passed (64 prior + 2 question_bank + 2 scorer + 2 coach api = 70).

- [ ] Tag:
```
git tag -a sp5-interview-coach -m "SP-5 complete: interview coach with question bank + scorer + reflection"
```

- [ ] Update README sub-project status — SP-5 ✅, SP-6 ⏳ Next. Commit.

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 70 passed
- [ ] `POST /coach/{job_id}/start` returns 30 stratified questions
- [ ] `POST /coach/{session_id}/answer` scores the answer and appends to turns
- [ ] `POST /coach/{session_id}/reflect` saves real-interview feedback and marks session complete
- [ ] Frontend coach page walks through questions interactively, shows scores after each
- [ ] Reflection mode captures actual questions + rating + notes
- [ ] Tag `sp5-interview-coach` created

## Out of Scope

- Voice / TTS interviews (post-v1)
- Real-time streaming scores (one-shot scoring per answer)
- Practice queue prioritization (SP-6 will use weak categories to surface in dashboard)
- Calendar integration with Interviews (SP-9)
