# SP-2 — Job Hunter Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Discover real remote jobs, score each against the persona graph + legitimacy, persist a ranked shortlist in MongoDB scoped to user. After this sub-project, an authenticated user clicks "Hunt" → 50 jobs are fetched → each is scored for legitimacy + persona-match → ranked + persisted → frontend shows the top matches.

**Architecture:** A `JobSource` interface with two implementations (Remotive public JSON API; URL-paste with Playwright fetch + LLM extraction). A `Matcher` that embeds persona + JD with `fastembed` (BGE-small) and computes cosine similarity. A `LegitimacyScorer` that uses Gemini Flash (cheap) for fake-job detection. A `HuntOrchestrator` that runs the pipeline. MongoDB `jobs` collection per-user. FastAPI `/jobs` router. Frontend `/jobs` page.

**Tech Stack:** fastembed, numpy, anthropic + google-generativeai, playwright (page fetch only), all existing stack.

---

## File Structure

**Backend new:**
- `backend/src/hunt/embed/__init__.py`
- `backend/src/hunt/embed/fastembed.py` — local embedding model wrapper (singleton)
- `backend/src/hunt/jobs/__init__.py`
- `backend/src/hunt/jobs/models.py` — `Job` Beanie document, `JobOut` Pydantic
- `backend/src/hunt/jobs/sources/__init__.py`
- `backend/src/hunt/jobs/sources/base.py` — `JobSource` ABC + `RawJob` dataclass
- `backend/src/hunt/jobs/sources/remotive.py` — fetches Remotive
- `backend/src/hunt/jobs/sources/url_paste.py` — Playwright + LLM extract a single URL
- `backend/src/hunt/jobs/legitimacy.py` — Gemini-based scorer
- `backend/src/hunt/jobs/matcher.py` — embedding-based persona↔JD score
- `backend/src/hunt/jobs/orchestrator.py` — runs sources → score → persist
- `backend/src/hunt/jobs/router.py` — `/jobs` endpoints
- `backend/src/hunt/llm/gemini.py` — Gemini wrapper
- `backend/tests/test_embed.py`
- `backend/tests/test_jobs_legitimacy.py`
- `backend/tests/test_jobs_matcher.py`
- `backend/tests/test_jobs_remotive.py`
- `backend/tests/test_jobs_api.py`
- `backend/tests/fixtures/sample_remotive.json`

**Backend modified:**
- `backend/pyproject.toml` — add `fastembed`, `numpy`, `google-generativeai`, `playwright`
- `backend/Dockerfile` — install Playwright Chromium browser
- `backend/src/hunt/main.py` — register Job Beanie model, include `/jobs` router

**Frontend new:**
- `frontend/app/(app)/jobs/page.tsx` — jobs dashboard
- `frontend/lib/jobs.ts` — TanStack Query hooks

**Frontend modified:**
- `frontend/app/(app)/dashboard/page.tsx` — add "Hunt jobs" tile when persona ready

---

## Phase A — Embeddings + Matcher

### Task A1: Add deps + Playwright browser

**Files:** `backend/pyproject.toml`, `backend/Dockerfile`

- [ ] **Step 1: Add to `pyproject.toml` `dependencies`**

```
"fastembed>=0.4",
"numpy>=2.0",
"google-generativeai>=0.8",
"playwright>=1.48",
```

- [ ] **Step 2: Modify `backend/Dockerfile`** — after `pip install -e ".[dev]"` line, add:

```dockerfile
RUN python -m playwright install --with-deps chromium
```

- [ ] **Step 3: Commit**

```bash
git add backend/pyproject.toml backend/Dockerfile
git commit -m "chore(deps): add fastembed, numpy, gemini, playwright + browser install"
```

---

### Task A2: fastembed singleton wrapper — TDD

**Files:** `backend/src/hunt/embed/__init__.py`, `embed/fastembed.py`, `tests/test_embed.py`

- [ ] **Step 1: Write `__init__.py`**

```python
"""Local embedding wrappers."""
```

- [ ] **Step 2: Write failing test**

```python
import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.embed.fastembed import embed_one, embed_many


def test_embed_one_returns_unit_vector():
    v = embed_one("hello world")
    assert len(v) == 384  # BGE-small dim
    norm_sq = sum(x * x for x in v)
    assert 0.99 < norm_sq < 1.01


def test_embed_many_returns_one_per_input():
    vs = embed_many(["a", "b", "c"])
    assert len(vs) == 3
    assert all(len(v) == 384 for v in vs)


def test_embed_one_is_deterministic():
    a = embed_one("same text")
    b = embed_one("same text")
    assert a == b
```

- [ ] **Step 3: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_embed.py -v
```
Expect ImportError.

- [ ] **Step 4: Implement `fastembed.py`**

```python
from __future__ import annotations

from threading import Lock

from fastembed import TextEmbedding

from hunt.config import get_settings


_model: TextEmbedding | None = None
_lock = Lock()


def _get_model() -> TextEmbedding:
    global _model
    with _lock:
        if _model is None:
            settings = get_settings()
            _model = TextEmbedding(
                model_name=settings.embedding_model,
                cache_dir=settings.embedding_cache_dir,
            )
        return _model


def embed_one(text: str) -> list[float]:
    return embed_many([text])[0]


def embed_many(texts: list[str]) -> list[list[float]]:
    model = _get_model()
    return [v.tolist() for v in model.embed(texts)]
```

- [ ] **Step 5: Add embedding settings to `config.py`**

```python
    embedding_model: str = Field("BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL")
    embedding_cache_dir: str = Field("data/models", alias="EMBEDDING_CACHE_DIR")
```

(Add after `github_token`.)

- [ ] **Step 6: Run, expect pass** (model download takes ~30s on first run)

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_embed.py -v
```
Expect 3 passed.

- [ ] **Step 7: Commit**

```bash
git add backend/src/hunt/embed/__init__.py backend/src/hunt/embed/fastembed.py backend/src/hunt/config.py backend/tests/test_embed.py
git commit -m "feat(embed): fastembed BGE-small singleton wrapper with tests"
```

---

### Task A3: Matcher — TDD

**Files:** `backend/src/hunt/jobs/__init__.py`, `jobs/matcher.py`, `tests/test_jobs_matcher.py`

- [ ] **Step 1: Write `jobs/__init__.py`**

```python
"""Jobs subsystem: discovery, scoring, ranking."""
```

- [ ] **Step 2: Write failing test**

```python
import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs.matcher import persona_text, score_match
from hunt.persona.models import (
    ExperienceIn,
    PersonaIn,
    ProjectIn,
    SkillIn,
)


def _persona() -> PersonaIn:
    return PersonaIn(
        full_name="Alice",
        headline="Backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL"), SkillIn(name="FastAPI")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme", description="Built APIs")],
        projects=[ProjectIn(name="API gateway", description="Python microservice")],
    )


def test_persona_text_includes_skills_and_experience():
    text = persona_text(_persona())
    assert "Python" in text
    assert "PostgreSQL" in text
    assert "Senior Engineer" in text


def test_score_match_returns_score_in_0_to_1():
    score = score_match(_persona(), "Python backend role with FastAPI and Postgres")
    assert 0.0 <= score <= 1.0
    assert score > 0.6  # high overlap


def test_score_match_lower_for_unrelated():
    score = score_match(_persona(), "Senior product designer for a fashion brand")
    assert score < 0.5
```

- [ ] **Step 3: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_matcher.py -v
```
Expect ImportError.

- [ ] **Step 4: Implement `matcher.py`**

```python
from __future__ import annotations

from hunt.embed.fastembed import embed_one
from hunt.persona.models import PersonaIn


def persona_text(persona: PersonaIn) -> str:
    """Compose a single text blob describing the persona for embedding."""
    parts: list[str] = []
    if persona.headline:
        parts.append(persona.headline)
    if persona.summary:
        parts.append(persona.summary)
    if persona.skills:
        parts.append("Skills: " + ", ".join(s.name for s in persona.skills))
    for e in persona.experiences:
        parts.append(f"{e.title} at {e.company}. {e.description or ''}".strip())
    for pr in persona.projects:
        parts.append(f"Project {pr.name}: {pr.description or ''}".strip())
    return "\n".join(parts)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    # both inputs are unit vectors from fastembed → cosine == dot
    return max(-1.0, min(1.0, dot))


def score_match(persona: PersonaIn, jd_text: str) -> float:
    p_vec = embed_one(persona_text(persona))
    j_vec = embed_one(jd_text)
    cos = _cosine(p_vec, j_vec)
    return (cos + 1.0) / 2.0  # rescale [-1,1] -> [0,1]
```

- [ ] **Step 5: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_matcher.py -v
```
Expect 3 passed.

- [ ] **Step 6: Commit**

```bash
git add backend/src/hunt/jobs/__init__.py backend/src/hunt/jobs/matcher.py backend/tests/test_jobs_matcher.py
git commit -m "feat(jobs): persona↔JD cosine match via fastembed"
```

---

## Phase B — Job sources + extraction

### Task B1: Job models (Beanie + Pydantic)

**Files:** `backend/src/hunt/jobs/models.py`

- [ ] **Step 1: Write `models.py`**

```python
from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class RawJob(BaseModel):
    """Source-agnostic raw job data passed through the pipeline."""
    source: str
    external_id: str
    title: str
    company: str
    url: str
    description: str
    location: str | None = None
    remote: bool = False
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    raw: dict = Field(default_factory=dict)


class Job(Document):
    user_id: Annotated[str, Indexed()]
    source: str
    external_id: Annotated[str, Indexed()]
    title: str
    company: str
    url: str
    description: str
    location: str | None = None
    remote: bool = False
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    legitimacy_score: float
    legitimacy_reasons: list[str] = Field(default_factory=list)
    match_score: float
    rank_score: float  # composite: weight match * legitimacy * remote_bonus * salary_bonus
    discovered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "shortlisted"  # shortlisted | applied | rejected | interview | offer | ghosted

    class Settings:
        name = "jobs"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("rank_score", pymongo.DESCENDING)],
            [("user_id", pymongo.ASCENDING), ("source", pymongo.ASCENDING),
             ("external_id", pymongo.ASCENDING)],
        ]


class JobOut(BaseModel):
    id: str
    title: str
    company: str
    url: str
    location: str | None
    remote: bool
    description: str
    legitimacy_score: float
    legitimacy_reasons: list[str]
    match_score: float
    rank_score: float
    salary_min: float | None
    salary_max: float | None
    posted_at: datetime | None
    discovered_at: datetime
    status: str
```

- [ ] **Step 2: Register Job in `main.py`**

In `lifespan`:

```python
    from hunt.auth.models import Session, User
    from hunt.jobs.models import Job

    await init_db([User, Session, Job])
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/jobs/models.py backend/src/hunt/main.py
git commit -m "feat(jobs): Job Beanie model + RawJob + JobOut"
```

---

### Task B2: JobSource ABC + Remotive — TDD

**Files:** `backend/src/hunt/jobs/sources/__init__.py`, `sources/base.py`, `sources/remotive.py`, `tests/fixtures/sample_remotive.json`, `tests/test_jobs_remotive.py`

- [ ] **Step 1: Write fixture `tests/fixtures/sample_remotive.json`**

```json
{
  "0-legacy-message": "...",
  "0-warning": "...",
  "job-count": 2,
  "jobs": [
    {
      "id": 1001,
      "url": "https://remotive.com/job/1001",
      "title": "Senior Python Engineer",
      "company_name": "Acme",
      "category": "Software Development",
      "tags": ["python", "fastapi"],
      "job_type": "full_time",
      "publication_date": "2026-04-20T12:00:00",
      "candidate_required_location": "Worldwide",
      "salary": "$120k-$160k",
      "description": "We are hiring a senior python engineer with FastAPI experience."
    },
    {
      "id": 1002,
      "url": "https://remotive.com/job/1002",
      "title": "Designer",
      "company_name": "Foo",
      "category": "Design",
      "tags": ["figma"],
      "job_type": "full_time",
      "publication_date": "2026-04-19T12:00:00",
      "candidate_required_location": "USA",
      "salary": "",
      "description": "Looking for a senior designer."
    }
  ]
}
```

- [ ] **Step 2: Write `sources/__init__.py`**

```python
"""Job sources."""
```

- [ ] **Step 3: Write `sources/base.py`**

```python
from __future__ import annotations

from abc import ABC, abstractmethod

from hunt.jobs.models import RawJob


class JobSource(ABC):
    name: str = "base"

    @abstractmethod
    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        ...
```

- [ ] **Step 4: Write failing test**

```python
import json
import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs.sources.remotive import RemotiveSource


@pytest.mark.asyncio
async def test_remotive_fetch_parses_jobs():
    fixture = json.loads(Path("tests/fixtures/sample_remotive.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)
    src = RemotiveSource(transport=transport)
    jobs = await src.fetch(query="python")
    assert len(jobs) == 2
    py = next(j for j in jobs if j.external_id == "1001")
    assert py.title == "Senior Python Engineer"
    assert py.company == "Acme"
    assert py.remote is True
    assert py.salary_min and py.salary_min >= 120000
```

- [ ] **Step 5: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_remotive.py -v
```
Expect ImportError.

- [ ] **Step 6: Implement `sources/remotive.py`**

```python
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import httpx

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource


_REMOTIVE_URL = "https://remotive.com/api/remote-jobs"


def _parse_salary(s: str | None) -> tuple[float | None, float | None]:
    if not s:
        return None, None
    nums = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*[kK]?", s)]
    multiplier = 1000.0 if "k" in s.lower() else 1.0
    if not nums:
        return None, None
    if len(nums) >= 2:
        return nums[0] * multiplier, nums[1] * multiplier
    return nums[0] * multiplier, None


def _parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


class RemotiveSource(JobSource):
    name = "remotive"

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["search"] = query
        async with httpx.AsyncClient(transport=self._transport, timeout=20.0) as client:
            r = await client.get(_REMOTIVE_URL, params=params)
            r.raise_for_status()
            payload = r.json()

        out: list[RawJob] = []
        for j in payload.get("jobs", [])[:limit]:
            sal_min, sal_max = _parse_salary(j.get("salary"))
            out.append(
                RawJob(
                    source=self.name,
                    external_id=str(j["id"]),
                    title=j.get("title", ""),
                    company=j.get("company_name", ""),
                    url=j.get("url", ""),
                    description=j.get("description", ""),
                    location=j.get("candidate_required_location"),
                    remote=True,
                    posted_at=_parse_date(j.get("publication_date")),
                    salary_min=sal_min,
                    salary_max=sal_max,
                    raw=j,
                )
            )
        return out
```

- [ ] **Step 7: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_remotive.py -v
```
Expect 1 passed.

- [ ] **Step 8: Commit**

```bash
git add backend/src/hunt/jobs/sources/__init__.py backend/src/hunt/jobs/sources/base.py backend/src/hunt/jobs/sources/remotive.py backend/tests/fixtures/sample_remotive.json backend/tests/test_jobs_remotive.py
git commit -m "feat(jobs): JobSource ABC + Remotive implementation with tests"
```

---

### Task B3: URL paste source (Playwright + LLM)

**Files:** `backend/src/hunt/jobs/sources/url_paste.py`

- [ ] **Step 1: Write `url_paste.py`**

```python
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource
from hunt.llm.anthropic import extract_json


_SYSTEM = """You extract job posting data from raw HTML/text of a careers page.

Return ONLY valid JSON matching this schema:
{
  "title": string,
  "company": string,
  "description": string,
  "location": string|null,
  "remote": boolean,
  "salary_min": number|null,
  "salary_max": number|null
}

Rules:
- Use null when unknown.
- description should be the full JD body (responsibilities + requirements + benefits if present), plain text.
- remote is true only if explicitly remote-friendly.
- Salary numbers in USD if shown as $; otherwise null.
- No prose. JSON only.
"""


class UrlPasteSource(JobSource):
    name = "url"

    async def fetch(self, *, url: str, **_kw) -> list[RawJob]:  # type: ignore[override]
        page_text = await self._fetch_page_text(url)
        data = await extract_json(system_prompt=_SYSTEM, user_content=page_text[:30000])
        ext_id = hashlib.sha256(url.encode()).hexdigest()[:24]
        return [
            RawJob(
                source=self.name,
                external_id=ext_id,
                title=data.get("title") or "Unknown",
                company=data.get("company") or urlparse(url).netloc,
                url=url,
                description=data.get("description") or "",
                location=data.get("location"),
                remote=bool(data.get("remote")),
                posted_at=datetime.now(timezone.utc),
                salary_min=data.get("salary_min"),
                salary_max=data.get("salary_max"),
                raw={"page_text": page_text[:5000]},
            )
        ]

    async def _fetch_page_text(self, url: str) -> str:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                ctx = await browser.new_context()
                page = await ctx.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                # Grab inner text — strips script/style by default
                text = await page.inner_text("body")
                return text
            finally:
                await browser.close()
```

- [ ] **Step 2: Commit** (no separate test — exercised in API E2E)

```bash
git add backend/src/hunt/jobs/sources/url_paste.py
git commit -m "feat(jobs): URL paste source via Playwright + LLM extraction"
```

---

## Phase C — Legitimacy + Orchestrator + API

### Task C1: Gemini wrapper

**Files:** `backend/src/hunt/llm/gemini.py`

- [ ] **Step 1: Write `gemini.py`**

```python
from __future__ import annotations

import json
from typing import Any

import google.generativeai as genai

from hunt.config import get_settings


_configured = False


def _ensure_configured() -> None:
    global _configured
    if _configured:
        return
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    genai.configure(api_key=settings.gemini_api_key)
    _configured = True


def extract_json_fast(prompt: str) -> dict[str, Any]:
    """Cheap call to Gemini Flash for classification / quick scoring."""
    _ensure_configured()
    settings = get_settings()
    model = genai.GenerativeModel(settings.gemini_model_fast)
    resp = model.generate_content(
        prompt,
        generation_config={"response_mime_type": "application/json", "temperature": 0.0},
    )
    text = resp.text.strip()
    return json.loads(text)
```

- [ ] **Step 2: Add Gemini settings to `config.py`** (after `embedding_cache_dir`):

```python
    gemini_api_key: str = Field("", alias="GEMINI_API_KEY")
    gemini_model_fast: str = Field("gemini-2.0-flash", alias="GEMINI_MODEL_FAST")
    gemini_model_deep: str = Field("gemini-2.0-pro", alias="GEMINI_MODEL_DEEP")
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/llm/gemini.py backend/src/hunt/config.py
git commit -m "feat(llm): Gemini Flash wrapper for cheap classification"
```

---

### Task C2: Legitimacy scorer — TDD with mock

**Files:** `backend/src/hunt/jobs/legitimacy.py`, `tests/test_jobs_legitimacy.py`

- [ ] **Step 1: Write failing test**

```python
import os
from unittest.mock import patch

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake-for-tests")

from hunt.jobs.legitimacy import score_legitimacy
from hunt.jobs.models import RawJob


def _job(**overrides) -> RawJob:
    base = dict(
        source="test",
        external_id="x",
        title="Senior Engineer",
        company="Acme",
        url="https://acme.com/careers/1",
        description="We are hiring an engineer with strong python skills.",
    )
    base.update(overrides)
    return RawJob(**base)


def test_legitimacy_high_for_normal_job():
    fake = {"score": 0.92, "reasons": ["clear job description", "real company URL"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, reasons = score_legitimacy(_job())
    assert score == 0.92
    assert "clear job description" in reasons


def test_legitimacy_low_for_suspicious_job():
    fake = {"score": 0.30, "reasons": ["pay-to-apply", "vague description"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, reasons = score_legitimacy(_job(description="Pay $99 to apply!"))
    assert score < 0.5


def test_legitimacy_clamps_to_unit_interval():
    fake = {"score": 1.7, "reasons": []}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, _ = score_legitimacy(_job())
    assert 0.0 <= score <= 1.0
```

- [ ] **Step 2: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_legitimacy.py -v
```
Expect ImportError.

- [ ] **Step 3: Implement `legitimacy.py`**

```python
from __future__ import annotations

from hunt.jobs.models import RawJob
from hunt.llm.gemini import extract_json_fast


_PROMPT = """Score the legitimacy of this job posting. Return JSON ONLY:
{"score": float in [0,1], "reasons": [string, ...]}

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
```

- [ ] **Step 4: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_legitimacy.py -v
```
Expect 3 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/src/hunt/jobs/legitimacy.py backend/tests/test_jobs_legitimacy.py
git commit -m "feat(jobs): legitimacy scorer via Gemini Flash"
```

---

### Task C3: Hunt orchestrator

**Files:** `backend/src/hunt/jobs/orchestrator.py`

- [ ] **Step 1: Write `orchestrator.py`**

```python
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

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
) -> list[Job]:
    persona = PersonaRepo(user_id).fetch()

    raw_jobs: list[RawJob] = []
    for src in sources:
        try:
            raw_jobs.extend(await src.fetch(query=query, limit=per_source_limit))
        except Exception as exc:  # source-level failures shouldn't kill the run
            log.warning("source_fetch_failed", source=src.name, error=str(exc))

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

        if legit < legitimacy_threshold:
            continue

        rank = _rank_score(match=match, legitimacy=legit, remote=raw.remote, salary_min=raw.salary_min)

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
            discovered_at=datetime.now(timezone.utc),
        )
        await job.insert()
        persisted.append(job)

    log.info("hunt_complete", user_id=user_id, found=len(raw_jobs), persisted=len(persisted))
    return persisted
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/jobs/orchestrator.py
git commit -m "feat(jobs): hunt orchestrator runs sources, scores, persists"
```

---

### Task C4: Jobs API router

**Files:** `backend/src/hunt/jobs/router.py`, modify `main.py`

- [ ] **Step 1: Write `router.py`**

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.jobs.models import Job, JobOut
from hunt.jobs.orchestrator import hunt
from hunt.jobs.sources.remotive import RemotiveSource
from hunt.jobs.sources.url_paste import UrlPasteSource


router = APIRouter()


class HuntRequest(BaseModel):
    query: str | None = None
    per_source_limit: int = Field(25, ge=1, le=100)
    use_remotive: bool = True


class IngestUrlRequest(BaseModel):
    url: str


def _to_out(job: Job) -> JobOut:
    return JobOut(
        id=str(job.id),
        title=job.title,
        company=job.company,
        url=job.url,
        location=job.location,
        remote=job.remote,
        description=job.description,
        legitimacy_score=job.legitimacy_score,
        legitimacy_reasons=job.legitimacy_reasons,
        match_score=job.match_score,
        rank_score=job.rank_score,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        posted_at=job.posted_at,
        discovered_at=job.discovered_at,
        status=job.status,
    )


@router.get("", response_model=list[JobOut])
async def list_jobs(
    user: User = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
    min_match: float = Query(0.0, ge=0.0, le=1.0),
    min_legitimacy: float = Query(0.0, ge=0.0, le=1.0),
) -> list[JobOut]:
    jobs = (
        await Job.find(
            Job.user_id == str(user.id),
            Job.match_score >= min_match,
            Job.legitimacy_score >= min_legitimacy,
        )
        .sort(-Job.rank_score)
        .limit(limit)
        .to_list()
    )
    return [_to_out(j) for j in jobs]


@router.post("/hunt", response_model=list[JobOut], status_code=status.HTTP_201_CREATED)
async def trigger_hunt(req: HuntRequest, user: User = Depends(get_current_user)) -> list[JobOut]:
    sources = []
    if req.use_remotive:
        sources.append(RemotiveSource())
    if not sources:
        raise HTTPException(400, "at least one source required")
    persisted = await hunt(
        user_id=str(user.id),
        sources=sources,
        query=req.query,
        per_source_limit=req.per_source_limit,
    )
    return [_to_out(j) for j in persisted]


@router.post("/ingest-url", response_model=JobOut, status_code=status.HTTP_201_CREATED)
async def ingest_url(req: IngestUrlRequest, user: User = Depends(get_current_user)) -> JobOut:
    persisted = await hunt(
        user_id=str(user.id),
        sources=[UrlPasteSource()],
        query=req.url,  # passed as `url=` kwarg via UrlPasteSource.fetch override
    )
    if not persisted:
        raise HTTPException(409, "already ingested or no extraction possible")
    return _to_out(persisted[0])
```

Wait — `UrlPasteSource.fetch` takes `url=` not `query=`. Adjust the orchestrator to pass through OR add a translation here. Simpler: modify the orchestrator to call source-specific kwargs OR use `query` as the URL.

Actually, easiest: change `UrlPasteSource.fetch` signature to accept `query` and treat it as the URL. Update `url_paste.py` accordingly:

In `url_paste.py`:

```python
    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        if not query:
            return []
        url = query
        page_text = await self._fetch_page_text(url)
        ...
```

Replace the previous `fetch` signature to match the ABC. Keep the rest.

- [ ] **Step 2: Update `url_paste.py` fetch signature**

Replace `async def fetch(self, *, url: str, **_kw)` with the body above (signature `query: str | None = None, limit: int = 50`).

- [ ] **Step 3: Modify `main.py` to register the jobs router**

```python
    from hunt.jobs.router import router as jobs_router

    app.include_router(jobs_router, prefix="/jobs", tags=["jobs"])
```

- [ ] **Step 4: Commit**

```bash
git add backend/src/hunt/jobs/router.py backend/src/hunt/main.py backend/src/hunt/jobs/sources/url_paste.py
git commit -m "feat(jobs): /jobs API (list, trigger hunt, ingest single URL)"
```

---

### Task C5: Jobs API E2E test

**Files:** `backend/tests/test_jobs_api.py`

- [ ] **Step 1: Write test**

```python
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest


@pytest.mark.asyncio
async def test_list_jobs_requires_auth(client):
    r = await client.get("/jobs")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_hunt_with_remotive_persists_and_lists(client, monkeypatch, tmp_path):
    # Isolate persona and reset settings
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    fixture = json.loads(Path("tests/fixtures/sample_remotive.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)

    await client.post("/auth/signup", json={"email": "h@b.co", "password": "hunter2!"})

    # Patch RemotiveSource to use MockTransport, and stub legitimacy
    fake_legit = {"score": 0.9, "reasons": ["ok"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake_legit), \
         patch("hunt.jobs.router.RemotiveSource", lambda *a, **k: __import__(
             "hunt.jobs.sources.remotive", fromlist=["RemotiveSource"]
         ).RemotiveSource(transport=transport)):
        r = await client.post("/jobs/hunt", json={"query": "python", "use_remotive": True})
    assert r.status_code == 201
    body = r.json()
    assert len(body) == 2
    assert all("rank_score" in j for j in body)

    r2 = await client.get("/jobs")
    assert r2.status_code == 200
    assert len(r2.json()) == 2
```

- [ ] **Step 2: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_jobs_api.py -v
```
Expect 2 passed.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_jobs_api.py
git commit -m "test(jobs): API E2E for hunt + list"
```

---

## Phase D — Frontend + Smoke + Tag

### Task D1: Frontend jobs hooks

**Files:** `frontend/lib/jobs.ts`

- [ ] **Step 1: Write `jobs.ts`**

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Job = {
  id: string;
  title: string;
  company: string;
  url: string;
  location?: string | null;
  remote: boolean;
  description: string;
  legitimacy_score: number;
  legitimacy_reasons: string[];
  match_score: number;
  rank_score: number;
  salary_min?: number | null;
  salary_max?: number | null;
  posted_at?: string | null;
  discovered_at: string;
  status: string;
};

export function useJobs(opts?: { minMatch?: number; minLegit?: number; limit?: number }) {
  const params = new URLSearchParams();
  if (opts?.minMatch) params.set("min_match", String(opts.minMatch));
  if (opts?.minLegit) params.set("min_legitimacy", String(opts.minLegit));
  if (opts?.limit) params.set("limit", String(opts.limit));
  const qs = params.toString() ? "?" + params.toString() : "";

  return useQuery<Job[]>({
    queryKey: ["jobs", opts],
    queryFn: () => api<Job[]>(`/jobs${qs}`),
  });
}

export function useTriggerHunt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { query?: string; use_remotive?: boolean; per_source_limit?: number }) =>
      api<Job[]>("/jobs/hunt", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useIngestUrl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (url: string) =>
      api<Job>("/jobs/ingest-url", { method: "POST", body: JSON.stringify({ url }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/lib/jobs.ts
git commit -m "feat(frontend): jobs query/mutation hooks"
```

---

### Task D2: Jobs dashboard page

**Files:** `frontend/app/(app)/jobs/page.tsx`

- [ ] **Step 1: Write the page**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "../../../lib/auth";
import { useIngestUrl, useJobs, useTriggerHunt } from "../../../lib/jobs";

export default function JobsPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [pasteUrl, setPasteUrl] = useState("");
  const { data: jobs, isLoading: jobsLoading } = useJobs({ limit: 50 });
  const trigger = useTriggerHunt();
  const ingestUrl = useIngestUrl();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Jobs</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>

      <section className="space-y-4 border border-rule p-6">
        <h2 className="font-serif text-xl">Hunt remote jobs</h2>
        <div className="flex gap-3">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="search query (e.g. python backend)"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() => trigger.mutate({ query: query || undefined })}
            disabled={trigger.isPending}
            className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {trigger.isPending ? "Hunting…" : "Hunt"}
          </button>
        </div>
        {trigger.isError && <p className="text-accent text-sm">{(trigger.error as Error).message}</p>}
      </section>

      <section className="space-y-4 border border-rule p-6">
        <h2 className="font-serif text-xl">Ingest a job URL</h2>
        <div className="flex gap-3">
          <input
            value={pasteUrl}
            onChange={(e) => setPasteUrl(e.target.value)}
            placeholder="https://… any careers page"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() => ingestUrl.mutate(pasteUrl)}
            disabled={!pasteUrl || ingestUrl.isPending}
            className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {ingestUrl.isPending ? "Fetching…" : "Add"}
          </button>
        </div>
        {ingestUrl.isError && <p className="text-accent text-sm">{(ingestUrl.error as Error).message}</p>}
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-4">Shortlist</h2>
        {jobsLoading && <p className="text-muted">Loading…</p>}
        {!jobsLoading && (!jobs || jobs.length === 0) && (
          <p className="text-muted">No jobs yet. Click Hunt to discover some.</p>
        )}
        <div className="space-y-6">
          {jobs?.map((j) => (
            <article key={j.id} className="border-b border-rule pb-6">
              <div className="flex items-baseline justify-between">
                <h3 className="font-serif text-xl">
                  <a href={j.url} target="_blank" className="hover:underline">{j.title}</a>
                </h3>
                <span className="text-xs uppercase tracking-wider text-muted">
                  fit {(j.match_score * 100).toFixed(0)}% · legit {(j.legitimacy_score * 100).toFixed(0)}%
                </span>
              </div>
              <p className="text-muted mt-1">
                {j.company}{j.location ? ` · ${j.location}` : ""}{j.remote ? " · Remote" : ""}
                {j.salary_min ? ` · $${(j.salary_min / 1000).toFixed(0)}k${j.salary_max ? `–$${(j.salary_max / 1000).toFixed(0)}k` : "+"}` : ""}
              </p>
              <p className="mt-3 text-sm line-clamp-3">{j.description.slice(0, 280)}{j.description.length > 280 ? "…" : ""}</p>
            </article>
          ))}
        </div>
      </section>
    </main>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/jobs/page.tsx"
git commit -m "feat(frontend): jobs dashboard with hunt + URL ingest"
```

---

### Task D3: Dashboard tile linking to jobs

**Files:** `frontend/app/(app)/dashboard/page.tsx`

- [ ] **Step 1: Add a Jobs tile**

Insert after the persona tile in the dashboard:

```tsx
      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Jobs</h2>
          <p className="text-muted mt-2">Discover remote jobs ranked by fit + legitimacy.</p>
          <button onClick={() => router.push("/jobs")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Open jobs</button>
        </section>
      )}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): dashboard tile linking to /jobs"
```

---

### Task D4: Run all tests + smoke + tag

- [ ] **Step 1: Run full backend suite in Docker**

```bash
docker compose build backend
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```

Expect ≥ **48 passed** (36 prior + 3 embed + 3 matcher + 1 remotive + 3 legitimacy + 2 jobs api).

- [ ] **Step 2: Browser smoke (manual via curl since subagent can't drive a browser)**

Bring up: `docker compose up -d`. Then:

```bash
# Sign up
curl -i -X POST http://localhost:8005/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"sp2-smoke@test.co","password":"hunter2!"}' \
  -c cookies.txt

# Ingest LinkedIn fixture so persona has signal
curl -X POST http://localhost:8005/persona/ingest/linkedin \
  -H 'Content-Type: application/json' \
  -d "{\"raw\": $(cat backend/tests/fixtures/sample_linkedin.json)}" \
  -b cookies.txt

# Trigger a real Remotive hunt (this hits the live API, requires GEMINI_API_KEY in .env)
curl -X POST http://localhost:8005/jobs/hunt \
  -H 'Content-Type: application/json' \
  -d '{"query":"python","per_source_limit":5}' \
  -b cookies.txt

# List
curl http://localhost:8005/jobs?limit=10 -b cookies.txt | head -c 1000
```

If `GEMINI_API_KEY` is not set, the legitimacy scorer fails. Either set it in `.env` first, or skip the live hunt and rely on the unit tests.

- [ ] **Step 3: Tear down**

```bash
docker compose down
```

- [ ] **Step 4: Tag + README**

```bash
git tag -a sp2-job-hunter -m "SP-2 complete: persona-aware job hunter"
```

Update README sub-project status table — mark SP-2 as ✅ Tagged `sp2-job-hunter`, SP-3 as ⏳ Next.

```bash
git add README.md
git commit -m "docs(readme): mark SP-2 complete, SP-3 next"
```

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 48 passed
- [ ] `POST /jobs/hunt` discovers Remotive jobs and persists scored, ranked Jobs in MongoDB
- [ ] `POST /jobs/ingest-url` accepts a job URL, scrapes via Playwright, extracts JD via LLM, persists
- [ ] `GET /jobs` returns ranked shortlist scoped to user
- [ ] Frontend `/jobs` page shows Hunt + Ingest URL controls and renders the shortlist
- [ ] Dashboard shows a Jobs tile when persona is built
- [ ] Per-user Job documents appear in MongoDB `jobs` collection

## Out of Scope

- Real LinkedIn / Naukri / Wellfound / Indeed Playwright scraping (SP-2.5 if needed)
- LangGraph supervisor (deferred — single async orchestrator is simpler for v1)
- CriticAgent (SP-3, before applying)
- Resume tailoring per job (SP-3)
- Email monitoring (SP-4)
- Reflection / threshold tuning (SP-6)
