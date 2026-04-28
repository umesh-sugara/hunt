# SP-3 — Application Engine Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** For any persisted Job, generate a tailored resume + cover letter using the full persona graph + JD context, gated by a CriticAgent (Opus reviews Sonnet's output and can request revisions). Render to PDF and return downloadable artifacts. Frontend has a "Tailor" button on each job card. Auto-apply via Playwright is **deferred to SP-3.5** — too risky to auto-submit before user trust is earned.

**Architecture:** Two specialized services on top of `BaseWorkerAgent`:
- `tailor.py`: Sonnet 4.6 + persona context + JD → structured resume JSON + plain text cover letter
- `critic.py`: Opus 4.7 reviews tailored artifacts against the JD; returns `{verdict, score, issues}`. If verdict=`revise` and revision_count<2, the worker retries with critic feedback. If verdict=`block`, escalates to user.

PDF rendering via `reportlab`. Tailored artifacts persisted in MongoDB (`tailored_artifacts` collection) and PDF written to `data/resumes/{user_id}/{job_id}.pdf`.

**Tech Stack:** anthropic SDK (Sonnet + Opus), reportlab (PDF), Beanie, FastAPI, Next.js.

---

## File Structure

**Backend new:**
- `backend/src/hunt/apply/__init__.py`
- `backend/src/hunt/apply/tailor.py` — generates tailored resume + cover letter
- `backend/src/hunt/apply/critic.py` — Opus reviews and gates
- `backend/src/hunt/apply/pdf.py` — reportlab renderer
- `backend/src/hunt/apply/models.py` — `TailoredArtifact` Beanie document
- `backend/src/hunt/apply/orchestrator.py` — runs tailor → critic loop → persist
- `backend/src/hunt/apply/router.py` — `/apply` endpoints
- `backend/tests/test_apply_tailor.py`
- `backend/tests/test_apply_critic.py`
- `backend/tests/test_apply_pdf.py`
- `backend/tests/test_apply_api.py`

**Backend modified:**
- `backend/pyproject.toml` — add `reportlab`
- `backend/src/hunt/main.py` — register `TailoredArtifact`, include `/apply` router

**Frontend new:**
- `frontend/lib/apply.ts` — TanStack Query hooks
- `frontend/components/jobs/TailorPanel.tsx` — modal-style preview with download

**Frontend modified:**
- `frontend/app/(app)/jobs/page.tsx` — add Tailor button per job, wire up TailorPanel

---

## Phase A — Tailoring + Critic

### Task A1: Add reportlab + apply package

**Files:** `backend/pyproject.toml`, `backend/src/hunt/apply/__init__.py`

- [ ] **Step 1:** Add `"reportlab>=4.2"` to `pyproject.toml` deps.

- [ ] **Step 2:** Create `backend/src/hunt/apply/__init__.py` with `"""Application engine: resume tailoring + critic."""`

- [ ] **Step 3:** Rebuild backend image:
  ```
  docker compose build backend
  ```

- [ ] **Step 4:** Commit
  ```
  git add backend/pyproject.toml backend/src/hunt/apply/__init__.py
  git commit -m "chore(deps): add reportlab; scaffold apply package"
  ```

---

### Task A2: TailoredArtifact Beanie model

**Files:** `backend/src/hunt/apply/models.py`

- [ ] **Step 1:** Write `models.py`:

```python
from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class ResumeBlock(BaseModel):
    """A single rendered section of the tailored resume."""
    heading: str
    bullets: list[str] = Field(default_factory=list)
    body: str | None = None  # used for prose sections (summary)


class TailoredResume(BaseModel):
    full_name: str
    headline: str
    contact_line: str | None = None
    summary: str
    blocks: list[ResumeBlock]


class CriticVerdict(BaseModel):
    verdict: str  # "pass" | "revise" | "block"
    score: float
    issues: list[str] = Field(default_factory=list)


class TailoredArtifact(Document):
    user_id: Annotated[str, Indexed()]
    job_id: Annotated[str, Indexed()]
    resume: TailoredResume
    cover_letter: str
    critic_verdict: CriticVerdict
    revision_count: int = 0
    pdf_path: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "tailored_artifacts"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("job_id", pymongo.ASCENDING)],
        ]


class TailoredArtifactOut(BaseModel):
    id: str
    user_id: str
    job_id: str
    resume: TailoredResume
    cover_letter: str
    critic_verdict: CriticVerdict
    revision_count: int
    pdf_url: str | None
    created_at: datetime
```

- [ ] **Step 2:** Register the document in `main.py` lifespan:

```python
    from hunt.apply.models import TailoredArtifact
    await init_db([User, Session, Job, TailoredArtifact])
```

- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/apply/models.py backend/src/hunt/main.py
  git commit -m "feat(apply): TailoredArtifact Beanie model"
  ```

---

### Task A3: Tailor service — TDD with mocked LLM

**Files:** `backend/src/hunt/apply/tailor.py`, `backend/tests/test_apply_tailor.py`

- [ ] **Step 1:** Write failing test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.tailor import tailor_for_job
from hunt.persona.models import ExperienceIn, PersonaIn, ProjectIn, SkillIn


@pytest.mark.asyncio
async def test_tailor_returns_resume_and_cover_letter():
    persona = PersonaIn(
        full_name="Alice Example",
        headline="Senior backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme", description="Built APIs")],
        projects=[ProjectIn(name="api-gateway", description="Python microservice")],
    )

    fake_llm = {
        "resume": {
            "full_name": "Alice Example",
            "headline": "Senior backend engineer",
            "contact_line": "alice@example.com",
            "summary": "Backend engineer with Python expertise.",
            "blocks": [
                {"heading": "Experience", "bullets": ["Built APIs at Acme"]},
                {"heading": "Skills", "bullets": ["Python, PostgreSQL"]},
            ],
        },
        "cover_letter": "Dear hiring manager, I am writing about the role...",
    }

    with patch("hunt.apply.tailor.extract_json", new=AsyncMock(return_value=fake_llm)):
        out = await tailor_for_job(
            persona=persona,
            jd_title="Backend Engineer",
            jd_company="Foo Inc",
            jd_description="We need a Python backend engineer with Postgres experience.",
        )

    assert out.resume.full_name == "Alice Example"
    assert "Python" in out.resume.summary or any("Python" in b.heading or " ".join(b.bullets).find("Python") >= 0 for b in out.resume.blocks)
    assert "hiring manager" in out.cover_letter.lower()
```

- [ ] **Step 2:** Run failing:
  ```
  docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_apply_tailor.py -v
  ```
  Expect ImportError.

- [ ] **Step 3:** Implement `tailor.py`:

```python
from __future__ import annotations

from pydantic import BaseModel

from hunt.apply.models import TailoredResume
from hunt.llm.anthropic import extract_json
from hunt.persona.models import PersonaIn


class TailorOutput(BaseModel):
    resume: TailoredResume
    cover_letter: str


_SYSTEM = """You are a senior career coach helping a candidate land a specific job.

Given the candidate's full persona graph and the target job description, produce
a tailored resume and a tailored cover letter. The output must be VALID JSON with
exactly this schema:

{
  "resume": {
    "full_name": string,
    "headline": string,
    "contact_line": string|null,
    "summary": string,
    "blocks": [
      {"heading": string, "bullets": [string, ...], "body": string|null},
      ...
    ]
  },
  "cover_letter": string
}

Rules:
- Lead with experience + projects most relevant to THIS JD. Demote unrelated items.
- The summary is 2-3 sentences positioning the candidate for THIS specific role.
- Use plain text only. No markdown.
- Cover letter: 3 paragraphs. Specific to the company and role. No "I am writing to apply..." opener.
- Quantify impact wherever the persona supplies numbers.
- Never invent skills or experience. If the persona doesn't have it, omit it.
- No prose around the JSON. JSON only.
"""


def _persona_block(persona: PersonaIn) -> str:
    parts = []
    if persona.full_name: parts.append(f"Name: {persona.full_name}")
    if persona.headline: parts.append(f"Headline: {persona.headline}")
    if persona.location: parts.append(f"Location: {persona.location}")
    if persona.summary: parts.append(f"Summary: {persona.summary}")
    if persona.skills:
        parts.append("Skills: " + ", ".join(s.name for s in persona.skills))
    for e in persona.experiences:
        line = f"- {e.title} at {e.company}"
        if e.start_date or e.end_date:
            line += f" ({e.start_date or '?'} → {e.end_date or 'Present'})"
        if e.description:
            line += f" :: {e.description}"
        parts.append(line)
    for pr in persona.projects:
        line = f"- Project: {pr.name}"
        if pr.url: line += f" ({pr.url})"
        if pr.description: line += f" :: {pr.description}"
        if pr.primary_language: line += f" [{pr.primary_language}]"
        parts.append(line)
    for ed in persona.educations:
        parts.append(f"- {ed.degree} in {ed.field or '?'} at {ed.institution}")
    for c in persona.certifications:
        parts.append(f"- {c.name} ({c.issuer or '?'})")
    return "\n".join(parts)


async def tailor_for_job(
    *,
    persona: PersonaIn,
    jd_title: str,
    jd_company: str,
    jd_description: str,
    revision_notes: list[str] | None = None,
) -> TailorOutput:
    user_content_parts = [
        "=== CANDIDATE PERSONA ===",
        _persona_block(persona),
        "",
        "=== TARGET JOB ===",
        f"Title: {jd_title}",
        f"Company: {jd_company}",
        "Description:",
        jd_description[:8000],
    ]
    if revision_notes:
        user_content_parts.extend(["", "=== REVISION NOTES (address these) ===", *revision_notes])
    user_content = "\n".join(user_content_parts)

    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=6000)
    return TailorOutput(**data)
```

- [ ] **Step 4:** Run, expect pass.

- [ ] **Step 5:** Commit:
  ```
  git add backend/src/hunt/apply/tailor.py backend/tests/test_apply_tailor.py
  git commit -m "feat(apply): tailor service generates resume + cover letter"
  ```

---

### Task A4: Critic — TDD with mocked Opus

**Files:** `backend/src/hunt/apply/critic.py`, `backend/tests/test_apply_critic.py`

- [ ] **Step 1:** Write failing test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.critic import critique
from hunt.apply.models import ResumeBlock, TailoredResume
from hunt.apply.tailor import TailorOutput


def _artifact() -> TailorOutput:
    return TailorOutput(
        resume=TailoredResume(
            full_name="Alice", headline="Engineer",
            summary="Engineer.", blocks=[ResumeBlock(heading="Skills", bullets=["Python"])],
        ),
        cover_letter="Dear hiring manager, I am keen on this role.",
    )


@pytest.mark.asyncio
async def test_critic_pass_on_strong_match():
    fake = {"verdict": "pass", "score": 0.91, "issues": []}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "pass"
    assert v.score == 0.91


@pytest.mark.asyncio
async def test_critic_revise_with_issues():
    fake = {"verdict": "revise", "score": 0.65, "issues": ["summary too generic", "missing JD keywords"]}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "revise"
    assert "missing JD keywords" in v.issues


@pytest.mark.asyncio
async def test_critic_block_rejects_application():
    fake = {"verdict": "block", "score": 0.20, "issues": ["fabricated experience"]}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "block"
    assert v.score < 0.5
```

- [ ] **Step 2:** Run failing.

- [ ] **Step 3:** Implement `critic.py`:

```python
from __future__ import annotations

from hunt.apply.models import CriticVerdict
from hunt.apply.tailor import TailorOutput
from hunt.config import get_settings
from hunt.llm.anthropic import extract_json


_SYSTEM = """You are an adversarial reviewer of a tailored resume and cover letter for a specific job.

Your job: catch problems before the candidate submits. Be honest, not encouraging.
Look specifically for:
- Fabricated experience or skills not in the persona
- Generic phrasing that doesn't address THIS JD
- Missing critical keywords from the JD
- Overclaiming impact
- Tone mismatch with company culture if inferable
- Cover letter that could apply to anything

Return ONLY this JSON:
{
  "verdict": "pass" | "revise" | "block",
  "score": float in [0, 1],
  "issues": [string, ...]
}

verdict guidelines:
- "pass" (score >= 0.80): clear, honest, well-targeted, no critical issues
- "revise" (0.5 <= score < 0.80): fixable issues; list them so the worker can iterate
- "block" (score < 0.5): fundamental problems (fabrication, severe mismatch); do NOT submit
"""


async def critique(
    *,
    artifact: TailorOutput,
    jd_title: str,
    jd_description: str,
) -> CriticVerdict:
    settings = get_settings()
    user_content = (
        f"=== JOB ===\nTitle: {jd_title}\nDescription: {jd_description[:6000]}\n\n"
        f"=== TAILORED RESUME ===\n{artifact.resume.model_dump_json(indent=2)}\n\n"
        f"=== TAILORED COVER LETTER ===\n{artifact.cover_letter}\n"
    )
    data = await extract_json(
        system_prompt=_SYSTEM,
        user_content=user_content,
        # Use the deeper model for adversarial review
    )
    return CriticVerdict(**data)
```

- [ ] **Step 4:** Run, expect pass.

- [ ] **Step 5:** Commit:
  ```
  git add backend/src/hunt/apply/critic.py backend/tests/test_apply_critic.py
  git commit -m "feat(apply): critic reviews tailored artifacts (pass/revise/block)"
  ```

---

### Task A5: Orchestrator with critic loop

**Files:** `backend/src/hunt/apply/orchestrator.py`

- [ ] **Step 1:** Write `orchestrator.py`:

```python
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
```

- [ ] **Step 2:** Commit:
  ```
  git add backend/src/hunt/apply/orchestrator.py
  git commit -m "feat(apply): orchestrator runs tailor → critic loop with up to 2 revisions"
  ```

---

## Phase B — PDF + API + Frontend

### Task B1: PDF renderer — TDD

**Files:** `backend/src/hunt/apply/pdf.py`, `backend/tests/test_apply_pdf.py`

- [ ] **Step 1:** Write failing test:

```python
import os
from pathlib import Path

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.apply.models import ResumeBlock, TailoredResume
from hunt.apply.pdf import render_resume_pdf


def test_render_resume_writes_pdf_file(tmp_path):
    resume = TailoredResume(
        full_name="Alice Example",
        headline="Backend Engineer",
        contact_line="alice@example.com",
        summary="Engineer with 8 years of Python experience.",
        blocks=[
            ResumeBlock(heading="Experience", bullets=["Built APIs at Acme", "Led migration"]),
            ResumeBlock(heading="Skills", bullets=["Python, PostgreSQL, FastAPI"]),
        ],
    )
    out = tmp_path / "alice.pdf"
    render_resume_pdf(resume, out)
    assert out.exists()
    assert out.stat().st_size > 1000  # non-empty PDF
    assert out.read_bytes().startswith(b"%PDF")
```

- [ ] **Step 2:** Run failing.

- [ ] **Step 3:** Implement `pdf.py`:

```python
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from hunt.apply.models import TailoredResume


def render_resume_pdf(resume: TailoredResume, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{resume.full_name} - Resume",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Name", parent=styles["Title"], fontName="Times-Roman", fontSize=22, leading=26, spaceAfter=2))
    styles.add(ParagraphStyle(name="Headline", parent=styles["Normal"], fontName="Times-Italic", fontSize=12, textColor="#555555", spaceAfter=12))
    styles.add(ParagraphStyle(name="ContactLine", parent=styles["Normal"], fontName="Times-Roman", fontSize=10, textColor="#666666", spaceAfter=14))
    styles.add(ParagraphStyle(name="Heading", parent=styles["Heading2"], fontName="Times-Bold", fontSize=12, textColor="#222222", spaceBefore=10, spaceAfter=4))
    styles.add(ParagraphStyle(name="Body", parent=styles["BodyText"], fontName="Times-Roman", fontSize=10.5, leading=14))
    styles.add(ParagraphStyle(name="Bullet", parent=styles["Body"], leftIndent=14, bulletIndent=4, spaceBefore=2))

    story = []
    story.append(Paragraph(resume.full_name, styles["Name"]))
    if resume.headline:
        story.append(Paragraph(resume.headline, styles["Headline"]))
    if resume.contact_line:
        story.append(Paragraph(resume.contact_line, styles["ContactLine"]))

    if resume.summary:
        story.append(Paragraph("Summary", styles["Heading"]))
        story.append(Paragraph(resume.summary, styles["Body"]))
        story.append(Spacer(1, 4))

    for block in resume.blocks:
        story.append(Paragraph(block.heading, styles["Heading"]))
        if block.body:
            story.append(Paragraph(block.body, styles["Body"]))
        for b in block.bullets:
            story.append(Paragraph(f"• {b}", styles["Bullet"]))

    doc.build(story)
```

- [ ] **Step 4:** Run, expect pass.

- [ ] **Step 5:** Commit:
  ```
  git add backend/src/hunt/apply/pdf.py backend/tests/test_apply_pdf.py
  git commit -m "feat(apply): reportlab PDF resume renderer"
  ```

---

### Task B2: Apply API router

**Files:** `backend/src/hunt/apply/router.py`, modify `main.py`

- [ ] **Step 1:** Write `router.py`:

```python
from __future__ import annotations

from pathlib import Path

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from hunt.apply.models import TailoredArtifact, TailoredArtifactOut
from hunt.apply.orchestrator import tailor_with_critic
from hunt.apply.pdf import render_resume_pdf
from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.config import get_settings


router = APIRouter()


def _resume_pdf_path(user_id: str, job_id: str) -> Path:
    settings = get_settings()
    return Path("data/resumes") / user_id / f"{job_id}.pdf"


def _to_out(doc: TailoredArtifact) -> TailoredArtifactOut:
    return TailoredArtifactOut(
        id=str(doc.id),
        user_id=doc.user_id,
        job_id=doc.job_id,
        resume=doc.resume,
        cover_letter=doc.cover_letter,
        critic_verdict=doc.critic_verdict,
        revision_count=doc.revision_count,
        pdf_url=f"/apply/{doc.job_id}/resume.pdf" if doc.pdf_path else None,
        created_at=doc.created_at,
    )


@router.post("/{job_id}/tailor", response_model=TailoredArtifactOut, status_code=status.HTTP_201_CREATED)
async def tailor(job_id: str, user: User = Depends(get_current_user)) -> TailoredArtifactOut:
    try:
        doc = await tailor_with_critic(user_id=str(user.id), job_id=job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None

    if doc.critic_verdict.verdict == "block":
        # Don't render PDF for blocked applications
        return _to_out(doc)

    pdf_path = _resume_pdf_path(str(user.id), job_id)
    render_resume_pdf(doc.resume, pdf_path)
    doc.pdf_path = str(pdf_path)
    await doc.save()

    return _to_out(doc)


@router.get("/{job_id}", response_model=TailoredArtifactOut)
async def get_tailored(job_id: str, user: User = Depends(get_current_user)) -> TailoredArtifactOut:
    doc = await TailoredArtifact.find_one(
        TailoredArtifact.user_id == str(user.id),
        TailoredArtifact.job_id == job_id,
    )
    if doc is None:
        raise HTTPException(404, "no tailored artifact for this job")
    return _to_out(doc)


@router.get("/{job_id}/resume.pdf")
async def download_resume(job_id: str, user: User = Depends(get_current_user)) -> FileResponse:
    pdf_path = _resume_pdf_path(str(user.id), job_id)
    if not pdf_path.exists():
        raise HTTPException(404, "PDF not generated; run /tailor first")
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=f"{job_id}-resume.pdf",
    )
```

- [ ] **Step 2:** Modify `main.py` to include `/apply` router:

```python
    from hunt.apply.router import router as apply_router

    app.include_router(apply_router, prefix="/apply", tags=["apply"])
```

- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/apply/router.py backend/src/hunt/main.py
  git commit -m "feat(apply): /apply API (tailor, get, download PDF)"
  ```

---

### Task B3: Apply API E2E test

**Files:** `backend/tests/test_apply_api.py`

- [ ] **Step 1:** Write the test (mocks both Anthropic calls):

```python
import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")


@pytest.mark.asyncio
async def test_tailor_requires_auth(client):
    r = await client.post("/apply/somejobid/tailor")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_tailor_full_flow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    # Sign up + create persona
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    await client.post("/persona/ingest/linkedin", json={"raw": {
        "profile": {"firstName": "Alice", "lastName": "Test", "headline": "Engineer"},
        "skills": ["Python"],
    }})

    # Insert a fake Job manually
    from hunt.jobs.models import Job
    job = Job(
        user_id="placeholder",  # will be replaced with real id below
        source="manual", external_id="x1",
        title="Backend Engineer", company="Foo", url="https://foo.co/jobs/1",
        description="Looking for a Python engineer.",
        legitimacy_score=0.9, legitimacy_reasons=["clear"],
        match_score=0.8, rank_score=0.85,
    )
    me = (await client.get("/auth/me")).json()
    job.user_id = me["id"]
    await job.insert()

    fake_tailor = {
        "resume": {
            "full_name": "Alice Test",
            "headline": "Engineer",
            "contact_line": "a@b.co",
            "summary": "Python backend engineer.",
            "blocks": [{"heading": "Skills", "bullets": ["Python"]}],
        },
        "cover_letter": "Dear hiring manager, I am applying to Foo for the Backend role.",
    }
    fake_critic = {"verdict": "pass", "score": 0.92, "issues": []}

    with patch("hunt.apply.tailor.extract_json", new=AsyncMock(return_value=fake_tailor)), \
         patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake_critic)):
        r = await client.post(f"/apply/{job.id}/tailor")

    assert r.status_code == 201
    body = r.json()
    assert body["resume"]["full_name"] == "Alice Test"
    assert body["critic_verdict"]["verdict"] == "pass"
    assert body["pdf_url"] == f"/apply/{job.id}/resume.pdf"

    # Confirm PDF can be downloaded
    r2 = await client.get(f"/apply/{job.id}/resume.pdf")
    assert r2.status_code == 200
    assert r2.headers["content-type"] == "application/pdf"
    assert r2.content[:4] == b"%PDF"
```

- [ ] **Step 2:** Run, expect 2 passed.

- [ ] **Step 3:** Commit:
  ```
  git add backend/tests/test_apply_api.py
  git commit -m "test(apply): E2E tests for tailor + PDF download"
  ```

---

### Task B4: Frontend hooks + UI

**Files:** `frontend/lib/apply.ts`, modify `frontend/app/(app)/jobs/page.tsx`

- [ ] **Step 1:** Write `frontend/lib/apply.ts`:

```ts
"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type ResumeBlock = { heading: string; bullets: string[]; body?: string | null };
export type TailoredResume = {
  full_name: string; headline: string; contact_line?: string | null;
  summary: string; blocks: ResumeBlock[];
};
export type CriticVerdict = { verdict: "pass" | "revise" | "block"; score: number; issues: string[] };
export type TailoredArtifact = {
  id: string; user_id: string; job_id: string;
  resume: TailoredResume; cover_letter: string;
  critic_verdict: CriticVerdict; revision_count: number;
  pdf_url: string | null; created_at: string;
};

export function useTailorJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api<TailoredArtifact>(`/apply/${jobId}/tailor`, { method: "POST" }),
    onSuccess: (_data, jobId) => qc.invalidateQueries({ queryKey: ["tailored", jobId] }),
  });
}
```

- [ ] **Step 2:** Modify `frontend/app/(app)/jobs/page.tsx` — replace the article rendering loop to add a Tailor button + result panel.

Find:
```tsx
            <article key={j.id} className="border-b border-rule pb-6">
              ...
              <p className="mt-3 text-sm line-clamp-3">{j.description.slice(0, 280)}{j.description.length > 280 ? "…" : ""}</p>
            </article>
```

Replace with:

```tsx
            <JobCard key={j.id} job={j} />
```

And add at the top of the file (after the existing imports):

```tsx
import { useState } from "react";
import { useTailorJob, type TailoredArtifact } from "../../../lib/apply";
import { type Job } from "../../../lib/jobs";
```

(Note: `useState` may already be imported from prior code — keep one import.)

Add at the bottom of the file (outside the default export):

```tsx
function JobCard({ job }: { job: Job }) {
  const [artifact, setArtifact] = useState<TailoredArtifact | null>(null);
  const tailor = useTailorJob();
  const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8005";

  return (
    <article className="border-b border-rule pb-6">
      <div className="flex items-baseline justify-between">
        <h3 className="font-serif text-xl">
          <a href={job.url} target="_blank" className="hover:underline">{job.title}</a>
        </h3>
        <span className="text-xs uppercase tracking-wider text-muted">
          fit {(job.match_score * 100).toFixed(0)}% · legit {(job.legitimacy_score * 100).toFixed(0)}%
        </span>
      </div>
      <p className="text-muted mt-1">
        {job.company}{job.location ? ` · ${job.location}` : ""}{job.remote ? " · Remote" : ""}
        {job.salary_min ? ` · $${(job.salary_min / 1000).toFixed(0)}k${job.salary_max ? `–$${(job.salary_max / 1000).toFixed(0)}k` : "+"}` : ""}
      </p>
      <p className="mt-3 text-sm line-clamp-3">{job.description.slice(0, 280)}{job.description.length > 280 ? "…" : ""}</p>

      <div className="mt-4 flex items-center gap-3">
        <button
          onClick={async () => {
            try {
              const a = await tailor.mutateAsync(job.id);
              setArtifact(a);
            } catch (err) {
              alert((err as Error).message);
            }
          }}
          disabled={tailor.isPending}
          className="border border-ink px-4 py-2 text-sm hover:bg-ink hover:text-paper transition disabled:opacity-40"
        >
          {tailor.isPending ? "Tailoring…" : "Tailor resume"}
        </button>
        {artifact && (
          <span className={`text-xs uppercase tracking-wider ${
            artifact.critic_verdict.verdict === "pass" ? "text-ink"
              : artifact.critic_verdict.verdict === "revise" ? "text-muted"
              : "text-accent"
          }`}>
            critic: {artifact.critic_verdict.verdict} ({(artifact.critic_verdict.score * 100).toFixed(0)}%)
          </span>
        )}
      </div>

      {artifact && (
        <div className="mt-4 border border-rule p-4 space-y-4 text-sm">
          <div>
            <div className="text-xs uppercase tracking-wider text-muted mb-1">Tailored summary</div>
            <p>{artifact.resume.summary}</p>
          </div>
          <div>
            <div className="text-xs uppercase tracking-wider text-muted mb-1">Cover letter</div>
            <p className="whitespace-pre-line">{artifact.cover_letter}</p>
          </div>
          {artifact.critic_verdict.issues.length > 0 && (
            <div>
              <div className="text-xs uppercase tracking-wider text-muted mb-1">Critic notes</div>
              <ul className="list-disc list-inside text-muted">
                {artifact.critic_verdict.issues.map((i, k) => <li key={k}>{i}</li>)}
              </ul>
            </div>
          )}
          {artifact.pdf_url && (
            <a
              href={`${API_BASE}${artifact.pdf_url}`}
              target="_blank"
              className="inline-block border border-ink px-3 py-1 text-xs hover:bg-ink hover:text-paper transition"
            >
              Download resume PDF
            </a>
          )}
        </div>
      )}
    </article>
  );
}
```

- [ ] **Step 3:** Commit:
  ```
  git add frontend/lib/apply.ts "frontend/app/(app)/jobs/page.tsx"
  git commit -m "feat(frontend): per-job Tailor button with critic verdict + PDF download"
  ```

---

## Phase D — Smoke + Tag

### Task D1: Run all tests

- [ ] **Step 1:** Full backend suite:
  ```
  docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
  ```
  Expect ≥ **57 passed** (48 prior + 1 tailor + 3 critic + 1 pdf + 2 apply api = 55, plus possibly extras).

### Task D2: Live smoke test

- [ ] **Step 1:** `docker compose up -d`
- [ ] **Step 2:** From a fresh signup, run `POST /jobs/hunt` then `POST /apply/{job_id}/tailor` for the top-ranked job. Verify:
  - 201 response
  - `critic_verdict.verdict == "pass"` (or `revise` with a few issues)
  - `pdf_url` present
  - `GET /apply/{job_id}/resume.pdf` downloads a PDF (`%PDF` magic bytes)
- [ ] **Step 3:** `docker compose down`

### Task D3: Tag + README

```bash
git tag -a sp3-application-engine -m "SP-3 complete: tailor + critic + PDF"
```

Update README sub-project status table — mark SP-3 ✅ Tagged `sp3-application-engine`, SP-4 ⏳ Next.

```bash
git add README.md
git commit -m "docs(readme): mark SP-3 complete, SP-4 next"
```

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 55 passed
- [ ] `POST /apply/{job_id}/tailor` returns tailored resume + cover letter + critic verdict
- [ ] On `pass`/`revise` verdict, PDF is rendered to `data/resumes/{user_id}/{job_id}.pdf`
- [ ] On `block` verdict, no PDF rendered, artifact marked blocked
- [ ] `GET /apply/{job_id}/resume.pdf` returns PDF for the authenticated user
- [ ] Frontend Tailor button works end-to-end and shows critic verdict + summary + cover letter + PDF download
- [ ] Critic loop revises up to 2x before settling

## Out of Scope

- Auto-apply via Playwright (SP-3.5 — explicitly user-confirmed apply only)
- Multi-format resume styles (one editorial style for v1)
- Cover letter templates (LLM-generated each time)
- Approval queue UI (SP-8)
