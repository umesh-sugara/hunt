# SP-1B — Persona Graph + Ingestion Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the persona graph foundation. After this sub-project, an authenticated user can upload a resume PDF, link their GitHub username, and import a LinkedIn JSON export — and a Kuzu-backed persona graph is created scoped to their user_id. The system can answer queries like "list this user's skills" and "give me projects matching keywords X, Y" via REST API. Frontend has a working onboarding wizard.

**Architecture:** Kuzu embedded graph DB, one file per user at `data/persona/{user_id}.db`. Resume PDF parsed with `pypdf` (text) + Claude API (structured extraction via Anthropic SDK with prompt caching). GitHub via authenticated REST. LinkedIn via user-supplied JSON export (Settings → Get a copy of your data). FastAPI endpoints under `/persona`. Next.js onboarding wizard at `/onboard`.

**Tech Stack:** Kuzu 0.7+ Python bindings, pypdf 5.x, anthropic SDK 0.40+, httpx for GitHub, all existing backend stack. Frontend: react-hook-form for the wizard, native file upload.

---

## File Structure

**New backend files:**
- `backend/src/hunt/persona/__init__.py`
- `backend/src/hunt/persona/db.py` — per-user Kuzu connection + schema bootstrap
- `backend/src/hunt/persona/schema.py` — Cypher DDL strings (node tables, rel tables)
- `backend/src/hunt/persona/models.py` — Pydantic types for persona data (Skill, Experience, Project, etc.)
- `backend/src/hunt/persona/repo.py` — write/read API on top of Kuzu
- `backend/src/hunt/persona/router.py` — `/persona` REST endpoints
- `backend/src/hunt/ingest/__init__.py`
- `backend/src/hunt/ingest/resume.py` — PDF text + LLM structured extraction
- `backend/src/hunt/ingest/github.py` — GitHub REST client (repos, languages, READMEs)
- `backend/src/hunt/ingest/linkedin.py` — LinkedIn JSON export normalizer
- `backend/src/hunt/ingest/builder.py` — orchestrates merging all sources into the persona graph
- `backend/src/hunt/llm/__init__.py`
- `backend/src/hunt/llm/anthropic.py` — Anthropic SDK client with caching helpers
- `backend/tests/test_persona_db.py`
- `backend/tests/test_persona_repo.py`
- `backend/tests/test_ingest_resume.py`
- `backend/tests/test_ingest_github.py`
- `backend/tests/test_ingest_linkedin.py`
- `backend/tests/test_persona_api.py`
- `backend/tests/fixtures/sample_resume.txt` — fake resume text (no PDF needed for tests)
- `backend/tests/fixtures/sample_linkedin.json`
- `backend/tests/fixtures/sample_github_repo.json`

**Modified backend files:**
- `backend/src/hunt/main.py` — include the persona router
- `backend/src/hunt/config.py` — add `github_token` (optional), make sure `anthropic_api_key` is read
- `backend/pyproject.toml` — add `kuzu`, `pypdf`, `anthropic`

**New frontend files:**
- `frontend/app/(app)/onboard/page.tsx` — multi-step wizard
- `frontend/app/(app)/persona/page.tsx` — persona view
- `frontend/components/onboard/StepResume.tsx`
- `frontend/components/onboard/StepGitHub.tsx`
- `frontend/components/onboard/StepLinkedIn.tsx`
- `frontend/lib/persona.ts` — TanStack Query hooks: `useIngestResume`, `useIngestGitHub`, `useIngestLinkedIn`, `usePersona`

**Modified frontend files:**
- `frontend/app/(app)/dashboard/page.tsx` — link to `/onboard` if persona empty, link to `/persona` if populated
- `frontend/middleware.ts` (NEW) — server-side route protection by checking `hunt_session` cookie

---

## Phase A — Kuzu + Persona Models

### Task A1: Add Kuzu and friends to pyproject

**Files:**
- Modify: `backend/pyproject.toml`

- [ ] **Step 1: Add deps**

In `[project] dependencies` array, add:

```
"kuzu>=0.7,<0.8",
"pypdf>=5.1",
"anthropic>=0.40",
```

- [ ] **Step 2: Commit**

```bash
git add backend/pyproject.toml
git commit -m "chore(deps): add kuzu, pypdf, anthropic for persona/ingest"
```

---

### Task A2: Kuzu connection module

**Files:**
- Create: `backend/src/hunt/persona/__init__.py`
- Create: `backend/src/hunt/persona/db.py`

- [ ] **Step 1: Write `__init__.py`**

```python
"""Persona graph subsystem (Kuzu)."""
```

- [ ] **Step 2: Write `db.py`**

```python
from pathlib import Path
from threading import Lock

import kuzu

from hunt.config import get_settings
from hunt.logging import log
from hunt.persona.schema import SCHEMA_DDL


_dbs: dict[str, kuzu.Database] = {}
_conns: dict[str, kuzu.Connection] = {}
_lock = Lock()


def _user_db_path(user_id: str) -> Path:
    settings = get_settings()
    base = Path(settings.persona_dir).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{user_id}.db"


def get_connection(user_id: str) -> kuzu.Connection:
    """Return a Kuzu connection for the given user, creating + initializing on first call."""
    with _lock:
        if user_id in _conns:
            return _conns[user_id]
        path = _user_db_path(user_id)
        is_new = not path.exists()
        db = kuzu.Database(str(path))
        conn = kuzu.Connection(db)
        if is_new:
            for stmt in SCHEMA_DDL:
                conn.execute(stmt)
            log.info("persona_db_initialized", user_id=user_id, path=str(path))
        _dbs[user_id] = db
        _conns[user_id] = conn
        return conn


def close_user(user_id: str) -> None:
    with _lock:
        _conns.pop(user_id, None)
        _dbs.pop(user_id, None)


def close_all() -> None:
    with _lock:
        _conns.clear()
        _dbs.clear()
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/persona/__init__.py backend/src/hunt/persona/db.py
git commit -m "feat(persona): per-user Kuzu connection with on-create schema bootstrap"
```

---

### Task A3: Persona graph schema (Cypher DDL)

**Files:**
- Create: `backend/src/hunt/persona/schema.py`

- [ ] **Step 1: Write `schema.py`**

```python
"""Kuzu DDL for the persona graph.

Each statement is executed once when a new per-user database file is created.
Schema is intentionally normalized to enable rich Cypher queries (e.g.
"skills used in projects that match X") without joins-by-string.
"""

SCHEMA_DDL = [
    # Node tables
    """CREATE NODE TABLE IF NOT EXISTS PersonaNode(
        id STRING PRIMARY KEY,
        user_id STRING,
        full_name STRING,
        headline STRING,
        location STRING,
        summary STRING,
        updated_at TIMESTAMP
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Skill(
        name STRING PRIMARY KEY,
        category STRING,
        years DOUBLE
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Experience(
        id STRING PRIMARY KEY,
        title STRING,
        company STRING,
        start_date STRING,
        end_date STRING,
        description STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Project(
        id STRING PRIMARY KEY,
        name STRING,
        url STRING,
        description STRING,
        impact STRING,
        stars INT64,
        primary_language STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Education(
        id STRING PRIMARY KEY,
        degree STRING,
        institution STRING,
        field STRING,
        start_year INT64,
        end_year INT64
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Extracurricular(
        id STRING PRIMARY KEY,
        activity STRING,
        role STRING,
        start_year INT64,
        end_year INT64
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Certification(
        id STRING PRIMARY KEY,
        name STRING,
        issuer STRING,
        year INT64
    )""",
    # Relationship tables
    """CREATE REL TABLE IF NOT EXISTS HAS_SKILL(FROM PersonaNode TO Skill, weight DOUBLE)""",
    """CREATE REL TABLE IF NOT EXISTS WORKED_AT(FROM PersonaNode TO Experience)""",
    """CREATE REL TABLE IF NOT EXISTS BUILT(FROM PersonaNode TO Project)""",
    """CREATE REL TABLE IF NOT EXISTS STUDIED_AT(FROM PersonaNode TO Education)""",
    """CREATE REL TABLE IF NOT EXISTS PARTICIPATED_IN(FROM PersonaNode TO Extracurricular)""",
    """CREATE REL TABLE IF NOT EXISTS HOLDS(FROM PersonaNode TO Certification)""",
    """CREATE REL TABLE IF NOT EXISTS USED_IN(FROM Skill TO Project, evidence STRING)""",
    """CREATE REL TABLE IF NOT EXISTS DEMONSTRATED_AT(FROM Skill TO Experience, evidence STRING)""",
]
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/persona/schema.py
git commit -m "feat(persona): Kuzu schema DDL for persona graph"
```

---

### Task A4: Add `persona_dir` setting

**Files:**
- Modify: `backend/src/hunt/config.py`

- [ ] **Step 1: Add field after `cors_origins`**

```python
    persona_dir: str = Field("data/persona", alias="PERSONA_DIR")
    github_token: str = Field("", alias="GITHUB_TOKEN")
```

- [ ] **Step 2: Add to `.env.example` (under Service section)**

```
# ── Persona graph (Kuzu, per-user files) ─────────────────
PERSONA_DIR="data/persona"

# ── Optional: GitHub PAT for higher rate limits during ingest ─
# Read-only "repo" + "user" scopes are enough.
GITHUB_TOKEN=""
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/config.py .env.example
git commit -m "feat(config): add persona_dir and github_token settings"
```

---

### Task A5: Persona Pydantic models

**Files:**
- Create: `backend/src/hunt/persona/models.py`

- [ ] **Step 1: Write `models.py`**

```python
from datetime import datetime
from pydantic import BaseModel, Field


class SkillIn(BaseModel):
    name: str
    category: str | None = None
    years: float | None = None


class ExperienceIn(BaseModel):
    title: str
    company: str
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None
    skills: list[str] = Field(default_factory=list)


class ProjectIn(BaseModel):
    name: str
    url: str | None = None
    description: str | None = None
    impact: str | None = None
    stars: int | None = None
    primary_language: str | None = None
    skills: list[str] = Field(default_factory=list)


class EducationIn(BaseModel):
    degree: str
    institution: str
    field: str | None = None
    start_year: int | None = None
    end_year: int | None = None


class ExtracurricularIn(BaseModel):
    activity: str
    role: str | None = None
    start_year: int | None = None
    end_year: int | None = None


class CertificationIn(BaseModel):
    name: str
    issuer: str | None = None
    year: int | None = None


class PersonaIn(BaseModel):
    full_name: str | None = None
    headline: str | None = None
    location: str | None = None
    summary: str | None = None
    skills: list[SkillIn] = Field(default_factory=list)
    experiences: list[ExperienceIn] = Field(default_factory=list)
    projects: list[ProjectIn] = Field(default_factory=list)
    educations: list[EducationIn] = Field(default_factory=list)
    extracurriculars: list[ExtracurricularIn] = Field(default_factory=list)
    certifications: list[CertificationIn] = Field(default_factory=list)


class PersonaOut(PersonaIn):
    user_id: str
    updated_at: datetime
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/persona/models.py
git commit -m "feat(persona): Pydantic input/output models for persona graph"
```

---

### Task A6: Persona repository (write + query helpers) — TDD

**Files:**
- Create: `backend/src/hunt/persona/repo.py`
- Create: `backend/tests/test_persona_db.py`

- [ ] **Step 1: Write failing test**

```python
import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("PERSONA_DIR", "data/persona_test")

from hunt.persona import db as persona_db
from hunt.persona.models import (
    ExperienceIn,
    PersonaIn,
    ProjectIn,
    SkillIn,
)
from hunt.persona.repo import PersonaRepo


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    persona_db.close_all()
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    persona_db.close_all()


def test_creates_db_and_persists_persona():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(
            full_name="Alice Example",
            headline="Senior Engineer",
            skills=[SkillIn(name="Python", years=8.0), SkillIn(name="Rust")],
            experiences=[
                ExperienceIn(
                    title="Staff Engineer",
                    company="Acme",
                    skills=["Python", "Rust"],
                )
            ],
            projects=[
                ProjectIn(
                    name="hunt",
                    url="https://github.com/x/hunt",
                    primary_language="Python",
                    skills=["Python"],
                )
            ],
        )
    )
    p = repo.fetch()
    assert p.full_name == "Alice Example"
    assert {s.name for s in p.skills} == {"Python", "Rust"}
    assert any(e.company == "Acme" for e in p.experiences)
    assert any(pr.name == "hunt" for pr in p.projects)


def test_query_skills_returns_unique_skills_in_alpha_order():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(skills=[SkillIn(name="Rust"), SkillIn(name="Go"), SkillIn(name="rust")])
    )
    names = repo.list_skill_names()
    # Skill primary key is exact-string; "Rust" and "rust" are distinct nodes.
    assert names == sorted(names)


def test_isolated_per_user_dbs():
    PersonaRepo("user-1").upsert(PersonaIn(full_name="A", skills=[SkillIn(name="Python")]))
    PersonaRepo("user-2").upsert(PersonaIn(full_name="B", skills=[SkillIn(name="JavaScript")]))
    assert PersonaRepo("user-1").fetch().full_name == "A"
    assert PersonaRepo("user-2").fetch().full_name == "B"
    assert PersonaRepo("user-1").list_skill_names() == ["Python"]
    assert PersonaRepo("user-2").list_skill_names() == ["JavaScript"]
```

- [ ] **Step 2: Run failing**

```bash
cd D:/hunt && docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_persona_db.py -v
```
Expected: ImportError on `hunt.persona.repo`.

- [ ] **Step 3: Implement `repo.py`**

```python
from datetime import datetime, timezone
from uuid import uuid4

from hunt.persona.db import get_connection
from hunt.persona.models import (
    CertificationIn,
    EducationIn,
    ExperienceIn,
    ExtracurricularIn,
    PersonaIn,
    PersonaOut,
    ProjectIn,
    SkillIn,
)


class PersonaRepo:
    """Write + read API on top of the per-user Kuzu graph."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.conn = get_connection(user_id)

    # ── Writes ─────────────────────────────────────────────
    def upsert(self, persona: PersonaIn) -> None:
        now = datetime.now(timezone.utc)
        self.conn.execute(
            "MERGE (p:PersonaNode {id: $id}) "
            "SET p.user_id = $uid, p.full_name = $name, p.headline = $headline, "
            "p.location = $loc, p.summary = $summary, p.updated_at = $now",
            {
                "id": self.user_id,
                "uid": self.user_id,
                "name": persona.full_name,
                "headline": persona.headline,
                "loc": persona.location,
                "summary": persona.summary,
                "now": now,
            },
        )
        for s in persona.skills:
            self._add_skill(s)
        for e in persona.experiences:
            self._add_experience(e)
        for pr in persona.projects:
            self._add_project(pr)
        for ed in persona.educations:
            self._add_education(ed)
        for x in persona.extracurriculars:
            self._add_extracurricular(x)
        for c in persona.certifications:
            self._add_certification(c)

    def _add_skill(self, s: SkillIn) -> None:
        self.conn.execute(
            "MERGE (sk:Skill {name: $n}) "
            "SET sk.category = coalesce($cat, sk.category), "
            "sk.years = coalesce($y, sk.years)",
            {"n": s.name, "cat": s.category, "y": s.years},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $id}), (sk:Skill {name: $n}) "
            "MERGE (p)-[:HAS_SKILL]->(sk)",
            {"id": self.user_id, "n": s.name},
        )

    def _add_experience(self, e: ExperienceIn) -> None:
        eid = f"exp::{self.user_id}::{e.company}::{e.title}::{e.start_date or ''}"
        self.conn.execute(
            "MERGE (e:Experience {id: $id}) "
            "SET e.title = $t, e.company = $c, e.start_date = $sd, "
            "e.end_date = $ed, e.description = $d",
            {
                "id": eid,
                "t": e.title,
                "c": e.company,
                "sd": e.start_date,
                "ed": e.end_date,
                "d": e.description,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (e:Experience {id: $eid}) "
            "MERGE (p)-[:WORKED_AT]->(e)",
            {"uid": self.user_id, "eid": eid},
        )
        for sname in e.skills:
            self.conn.execute("MERGE (sk:Skill {name: $n})", {"n": sname})
            self.conn.execute(
                "MATCH (sk:Skill {name: $n}), (e:Experience {id: $eid}) "
                "MERGE (sk)-[:DEMONSTRATED_AT {evidence: $ev}]->(e)",
                {"n": sname, "eid": eid, "ev": e.title},
            )

    def _add_project(self, pr: ProjectIn) -> None:
        pid = f"proj::{self.user_id}::{pr.name}"
        self.conn.execute(
            "MERGE (p:Project {id: $id}) "
            "SET p.name = $n, p.url = $u, p.description = $d, "
            "p.impact = $i, p.stars = $s, p.primary_language = $pl",
            {
                "id": pid,
                "n": pr.name,
                "u": pr.url,
                "d": pr.description,
                "i": pr.impact,
                "s": pr.stars,
                "pl": pr.primary_language,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (pr:Project {id: $pid}) "
            "MERGE (p)-[:BUILT]->(pr)",
            {"uid": self.user_id, "pid": pid},
        )
        for sname in pr.skills:
            self.conn.execute("MERGE (sk:Skill {name: $n})", {"n": sname})
            self.conn.execute(
                "MATCH (sk:Skill {name: $n}), (pr:Project {id: $pid}) "
                "MERGE (sk)-[:USED_IN {evidence: $ev}]->(pr)",
                {"n": sname, "pid": pid, "ev": pr.name},
            )

    def _add_education(self, ed: EducationIn) -> None:
        eid = f"edu::{self.user_id}::{ed.institution}::{ed.degree}::{ed.start_year or ''}"
        self.conn.execute(
            "MERGE (e:Education {id: $id}) "
            "SET e.degree = $d, e.institution = $i, e.field = $f, "
            "e.start_year = $sy, e.end_year = $ey",
            {
                "id": eid,
                "d": ed.degree,
                "i": ed.institution,
                "f": ed.field,
                "sy": ed.start_year,
                "ey": ed.end_year,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (e:Education {id: $eid}) "
            "MERGE (p)-[:STUDIED_AT]->(e)",
            {"uid": self.user_id, "eid": eid},
        )

    def _add_extracurricular(self, x: ExtracurricularIn) -> None:
        xid = f"xc::{self.user_id}::{x.activity}::{x.start_year or ''}"
        self.conn.execute(
            "MERGE (x:Extracurricular {id: $id}) "
            "SET x.activity = $a, x.role = $r, x.start_year = $sy, x.end_year = $ey",
            {"id": xid, "a": x.activity, "r": x.role, "sy": x.start_year, "ey": x.end_year},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (x:Extracurricular {id: $xid}) "
            "MERGE (p)-[:PARTICIPATED_IN]->(x)",
            {"uid": self.user_id, "xid": xid},
        )

    def _add_certification(self, c: CertificationIn) -> None:
        cid = f"cert::{self.user_id}::{c.name}::{c.year or ''}"
        self.conn.execute(
            "MERGE (c:Certification {id: $id}) "
            "SET c.name = $n, c.issuer = $i, c.year = $y",
            {"id": cid, "n": c.name, "i": c.issuer, "y": c.year},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (c:Certification {id: $cid}) "
            "MERGE (p)-[:HOLDS]->(c)",
            {"uid": self.user_id, "cid": cid},
        )

    # ── Reads ──────────────────────────────────────────────
    def fetch(self) -> PersonaOut:
        head = self.conn.execute(
            "MATCH (p:PersonaNode {id: $id}) "
            "RETURN p.full_name, p.headline, p.location, p.summary, p.updated_at",
            {"id": self.user_id},
        )
        row = head.get_next() if head.has_next() else None
        full_name, headline, loc, summary, updated_at = row if row else (None, None, None, None, datetime.now(timezone.utc))

        skills = [
            SkillIn(name=r[0], category=r[1], years=r[2])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HAS_SKILL]->(sk:Skill) "
                "RETURN sk.name, sk.category, sk.years ORDER BY sk.name"
            )
        ]
        experiences = [
            ExperienceIn(
                title=r[0],
                company=r[1],
                start_date=r[2],
                end_date=r[3],
                description=r[4],
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:WORKED_AT]->(e:Experience) "
                "RETURN e.title, e.company, e.start_date, e.end_date, e.description "
                "ORDER BY e.start_date DESC"
            )
        ]
        projects = [
            ProjectIn(
                name=r[0],
                url=r[1],
                description=r[2],
                impact=r[3],
                stars=r[4],
                primary_language=r[5],
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:BUILT]->(pr:Project) "
                "RETURN pr.name, pr.url, pr.description, pr.impact, pr.stars, pr.primary_language "
                "ORDER BY pr.stars DESC"
            )
        ]
        educations = [
            EducationIn(
                degree=r[0], institution=r[1], field=r[2], start_year=r[3], end_year=r[4]
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:STUDIED_AT]->(e:Education) "
                "RETURN e.degree, e.institution, e.field, e.start_year, e.end_year"
            )
        ]
        extracurriculars = [
            ExtracurricularIn(activity=r[0], role=r[1], start_year=r[2], end_year=r[3])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:PARTICIPATED_IN]->(x:Extracurricular) "
                "RETURN x.activity, x.role, x.start_year, x.end_year"
            )
        ]
        certifications = [
            CertificationIn(name=r[0], issuer=r[1], year=r[2])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HOLDS]->(c:Certification) "
                "RETURN c.name, c.issuer, c.year"
            )
        ]
        return PersonaOut(
            user_id=self.user_id,
            updated_at=updated_at or datetime.now(timezone.utc),
            full_name=full_name,
            headline=headline,
            location=loc,
            summary=summary,
            skills=skills,
            experiences=experiences,
            projects=projects,
            educations=educations,
            extracurriculars=extracurriculars,
            certifications=certifications,
        )

    def list_skill_names(self) -> list[str]:
        return [
            r[0]
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HAS_SKILL]->(sk:Skill) "
                "RETURN sk.name ORDER BY sk.name"
            )
        ]

    def _all(self, cypher: str) -> list[list]:
        result = self.conn.execute(cypher, {"id": self.user_id})
        rows: list[list] = []
        while result.has_next():
            rows.append(result.get_next())
        return rows
```

- [ ] **Step 4: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_persona_db.py -v
```
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/src/hunt/persona/repo.py backend/tests/test_persona_db.py
git commit -m "feat(persona): repo with upsert + fetch + skill query (Kuzu)"
```

---

## Phase B — Ingestion Engines

### Task B1: Anthropic LLM client wrapper

**Files:**
- Create: `backend/src/hunt/llm/__init__.py`
- Create: `backend/src/hunt/llm/anthropic.py`

- [ ] **Step 1: Write `__init__.py`**

```python
"""LLM client wrappers."""
```

- [ ] **Step 2: Write `anthropic.py`**

```python
import json
from typing import Any

from anthropic import AsyncAnthropic

from hunt.config import get_settings
from hunt.logging import log


_client: AsyncAnthropic | None = None


def get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        _client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _client


async def extract_json(
    *,
    system_prompt: str,
    user_content: str,
    cache_system: bool = True,
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """Call Claude with prompt caching on the system prompt and parse JSON output."""
    settings = get_settings()
    client = get_client()
    msg = await client.messages.create(
        model=settings.anthropic_model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}]
        if cache_system
        else system_prompt,
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    log.info("llm_extract_complete", input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens)
    return _coerce_json(text)


def _coerce_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Strip ``` fences if Claude returned a code block
    if text.startswith("```"):
        first_nl = text.find("\n")
        if first_nl != -1:
            text = text[first_nl + 1 :]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return json.loads(text)
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/llm/__init__.py backend/src/hunt/llm/anthropic.py
git commit -m "feat(llm): Anthropic client wrapper with prompt caching"
```

---

### Task B2: Resume parser — TDD with mocked LLM

**Files:**
- Create: `backend/src/hunt/ingest/__init__.py`
- Create: `backend/src/hunt/ingest/resume.py`
- Create: `backend/tests/fixtures/sample_resume.txt`
- Create: `backend/tests/test_ingest_resume.py`

- [ ] **Step 1: Write fixture `tests/fixtures/sample_resume.txt`**

```
ALICE EXAMPLE
San Francisco · alice@example.com

EXPERIENCE
Staff Engineer, Acme Corp (2021-Present)
  Led the migration of the billing system from monolith to microservices.
  Tech: Python, Kubernetes, PostgreSQL.

Senior Engineer, Foo Inc (2018-2021)
  Built the streaming analytics platform. Tech: Rust, Kafka.

EDUCATION
BS Computer Science, MIT, 2014-2018

PROJECTS
hunt - github.com/x/hunt - Autonomous job hunting platform. Python.

SKILLS
Python · Rust · Kubernetes · PostgreSQL · Kafka
```

- [ ] **Step 2: Write failing test**

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-key-for-tests")

from hunt.ingest import resume


def test_parse_text_returns_persona_in():
    text = open("tests/fixtures/sample_resume.txt").read()

    fake_llm_output = {
        "full_name": "Alice Example",
        "headline": "Staff Engineer",
        "location": "San Francisco",
        "summary": None,
        "skills": [{"name": "Python"}, {"name": "Rust"}, {"name": "Kubernetes"}],
        "experiences": [
            {
                "title": "Staff Engineer",
                "company": "Acme Corp",
                "start_date": "2021",
                "end_date": "Present",
                "skills": ["Python", "Kubernetes"],
            }
        ],
        "projects": [{"name": "hunt", "url": "https://github.com/x/hunt"}],
        "educations": [
            {"degree": "BS", "institution": "MIT", "field": "Computer Science", "start_year": 2014, "end_year": 2018}
        ],
        "extracurriculars": [],
        "certifications": [],
    }

    with patch("hunt.ingest.resume.extract_json", new=AsyncMock(return_value=fake_llm_output)):
        import asyncio

        persona = asyncio.run(resume.parse_text(text))

    assert persona.full_name == "Alice Example"
    assert {s.name for s in persona.skills} == {"Python", "Rust", "Kubernetes"}
    assert persona.experiences[0].company == "Acme Corp"
    assert persona.educations[0].institution == "MIT"


def test_extract_text_from_pdf_bytes_handles_text_pdf(tmp_path):
    # Build a minimal PDF with pypdf-friendly content
    from pypdf import PdfWriter

    pdf_path = tmp_path / "tiny.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    with open(pdf_path, "wb") as f:
        writer.write(f)

    extracted = resume.extract_text_from_pdf(pdf_path.read_bytes())
    assert isinstance(extracted, str)
```

- [ ] **Step 3: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_resume.py -v
```
Expected: ImportError on `hunt.ingest.resume`.

- [ ] **Step 4: Implement `__init__.py`**

```python
"""Profile ingestion engines."""
```

- [ ] **Step 5: Implement `resume.py`**

```python
import io
from pathlib import Path

from pypdf import PdfReader

from hunt.llm.anthropic import extract_json
from hunt.persona.models import PersonaIn


_SYSTEM = """You extract structured profile data from resumes for a job-hunting platform.

Return ONLY valid JSON matching exactly this schema:
{
  "full_name": string|null,
  "headline": string|null,
  "location": string|null,
  "summary": string|null,
  "skills": [{"name": string, "category": string|null, "years": number|null}, ...],
  "experiences": [{"title": string, "company": string, "start_date": string|null,
                   "end_date": string|null, "description": string|null,
                   "skills": [string, ...]}, ...],
  "projects": [{"name": string, "url": string|null, "description": string|null,
                "impact": string|null, "stars": int|null,
                "primary_language": string|null, "skills": [string, ...]}, ...],
  "educations": [{"degree": string, "institution": string, "field": string|null,
                  "start_year": int|null, "end_year": int|null}, ...],
  "extracurriculars": [{"activity": string, "role": string|null,
                        "start_year": int|null, "end_year": int|null}, ...],
  "certifications": [{"name": string, "issuer": string|null, "year": int|null}, ...]
}

Rules:
- Use null for missing fields, never empty string.
- Skill names: deduplicate, keep canonical casing ("Python" not "python").
- For each experience and project, include the relevant skills array drawn from the skills list.
- No prose. No markdown. JSON only.
"""


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


async def parse_text(text: str) -> PersonaIn:
    data = await extract_json(system_prompt=_SYSTEM, user_content=text)
    return PersonaIn(**data)


async def parse_pdf(pdf_bytes: bytes) -> PersonaIn:
    text = extract_text_from_pdf(pdf_bytes)
    return await parse_text(text)
```

- [ ] **Step 6: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_resume.py -v
```
Expected: 2 passed.

- [ ] **Step 7: Commit**

```bash
git add backend/src/hunt/ingest/__init__.py backend/src/hunt/ingest/resume.py \
        backend/tests/fixtures/sample_resume.txt backend/tests/test_ingest_resume.py
git commit -m "feat(ingest): resume PDF + text extraction with LLM structured output"
```

---

### Task B3: GitHub ingest — TDD with httpx mock

**Files:**
- Create: `backend/src/hunt/ingest/github.py`
- Create: `backend/tests/fixtures/sample_github_repo.json`
- Create: `backend/tests/test_ingest_github.py`

- [ ] **Step 1: Write fixture `tests/fixtures/sample_github_repo.json`**

```json
[
  {
    "name": "hunt",
    "html_url": "https://github.com/x/hunt",
    "description": "Autonomous job hunting platform",
    "stargazers_count": 42,
    "language": "Python",
    "fork": false,
    "archived": false
  },
  {
    "name": "fork-of-something",
    "html_url": "https://github.com/x/fork-of-something",
    "description": "fork",
    "stargazers_count": 0,
    "language": "JavaScript",
    "fork": true,
    "archived": false
  }
]
```

- [ ] **Step 2: Write failing test**

```python
import json
import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.ingest import github


@pytest.mark.asyncio
async def test_fetch_user_repos_filters_forks_and_archived():
    fixture = json.loads(Path("tests/fixtures/sample_github_repo.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/users/alice/repos"
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)
    repos = await github.fetch_user_repos("alice", transport=transport)
    names = [r.name for r in repos]
    assert names == ["hunt"]
    assert repos[0].stars == 42
    assert repos[0].primary_language == "Python"
```

- [ ] **Step 3: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_github.py -v
```
Expected: ImportError.

- [ ] **Step 4: Implement `github.py`**

```python
import httpx

from hunt.config import get_settings
from hunt.persona.models import ProjectIn


GITHUB_API = "https://api.github.com"


async def fetch_user_repos(
    username: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ProjectIn]:
    settings = get_settings()
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    async with httpx.AsyncClient(
        base_url=GITHUB_API, headers=headers, transport=transport, timeout=15.0
    ) as client:
        r = await client.get(f"/users/{username}/repos", params={"per_page": 100, "sort": "updated"})
        r.raise_for_status()
        repos = r.json()

    out: list[ProjectIn] = []
    for repo in repos:
        if repo.get("fork") or repo.get("archived"):
            continue
        out.append(
            ProjectIn(
                name=repo["name"],
                url=repo.get("html_url"),
                description=repo.get("description"),
                stars=repo.get("stargazers_count"),
                primary_language=repo.get("language"),
                skills=[repo["language"]] if repo.get("language") else [],
            )
        )
    return out
```

- [ ] **Step 5: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_github.py -v
```
Expected: 1 passed.

- [ ] **Step 6: Commit**

```bash
git add backend/src/hunt/ingest/github.py backend/tests/fixtures/sample_github_repo.json backend/tests/test_ingest_github.py
git commit -m "feat(ingest): GitHub REST client (filters forks + archived)"
```

---

### Task B4: LinkedIn JSON importer — TDD

**Files:**
- Create: `backend/src/hunt/ingest/linkedin.py`
- Create: `backend/tests/fixtures/sample_linkedin.json`
- Create: `backend/tests/test_ingest_linkedin.py`

- [ ] **Step 1: Write fixture `tests/fixtures/sample_linkedin.json`**

```json
{
  "profile": {
    "firstName": "Alice",
    "lastName": "Example",
    "headline": "Staff Engineer",
    "geoLocationName": "San Francisco, CA",
    "summary": "Engineer who likes systems."
  },
  "positions": [
    {
      "title": "Staff Engineer",
      "companyName": "Acme Corp",
      "startDate": "2021-01",
      "endDate": null,
      "description": "Migration"
    }
  ],
  "education": [
    {
      "schoolName": "MIT",
      "degreeName": "BS",
      "fieldOfStudy": "Computer Science",
      "startDate": "2014",
      "endDate": "2018"
    }
  ],
  "skills": ["Python", "Rust"],
  "certifications": [
    {"name": "AWS SA", "authority": "AWS", "endDate": "2023"}
  ]
}
```

- [ ] **Step 2: Write failing test**

```python
import json
import os
from pathlib import Path

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.ingest import linkedin


def test_normalize_returns_persona_in():
    raw = json.loads(Path("tests/fixtures/sample_linkedin.json").read_text())
    p = linkedin.normalize(raw)
    assert p.full_name == "Alice Example"
    assert p.headline == "Staff Engineer"
    assert p.location == "San Francisco, CA"
    assert {s.name for s in p.skills} == {"Python", "Rust"}
    assert p.experiences[0].company == "Acme Corp"
    assert p.educations[0].institution == "MIT"
    assert p.certifications[0].name == "AWS SA"
```

- [ ] **Step 3: Run failing**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_linkedin.py -v
```
Expected: ImportError.

- [ ] **Step 4: Implement `linkedin.py`**

```python
from typing import Any

from hunt.persona.models import (
    CertificationIn,
    EducationIn,
    ExperienceIn,
    PersonaIn,
    SkillIn,
)


def _year(s: str | None) -> int | None:
    if not s:
        return None
    try:
        return int(s[:4])
    except (ValueError, TypeError):
        return None


def normalize(raw: dict[str, Any]) -> PersonaIn:
    """Convert a LinkedIn data-export-style dict into a PersonaIn.

    LinkedIn exports vary in shape — this normalizer handles the most common
    structure (top-level profile/positions/education/skills/certifications).
    Missing fields are left as None.
    """
    profile = raw.get("profile") or {}
    full_name = " ".join(filter(None, [profile.get("firstName"), profile.get("lastName")])).strip() or None

    experiences = [
        ExperienceIn(
            title=p.get("title", "Unknown"),
            company=p.get("companyName", "Unknown"),
            start_date=p.get("startDate"),
            end_date=p.get("endDate"),
            description=p.get("description"),
        )
        for p in raw.get("positions") or []
    ]
    educations = [
        EducationIn(
            degree=e.get("degreeName", "Unknown"),
            institution=e.get("schoolName", "Unknown"),
            field=e.get("fieldOfStudy"),
            start_year=_year(e.get("startDate")),
            end_year=_year(e.get("endDate")),
        )
        for e in raw.get("education") or []
    ]
    skills_raw = raw.get("skills") or []
    skills = [SkillIn(name=s if isinstance(s, str) else s.get("name", "")) for s in skills_raw if s]
    certifications = [
        CertificationIn(name=c.get("name", "Unknown"), issuer=c.get("authority"), year=_year(c.get("endDate")))
        for c in raw.get("certifications") or []
    ]
    return PersonaIn(
        full_name=full_name,
        headline=profile.get("headline"),
        location=profile.get("geoLocationName") or profile.get("locationName"),
        summary=profile.get("summary"),
        skills=skills,
        experiences=experiences,
        educations=educations,
        certifications=certifications,
    )
```

- [ ] **Step 5: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_ingest_linkedin.py -v
```
Expected: 1 passed.

- [ ] **Step 6: Commit**

```bash
git add backend/src/hunt/ingest/linkedin.py backend/tests/fixtures/sample_linkedin.json backend/tests/test_ingest_linkedin.py
git commit -m "feat(ingest): LinkedIn JSON export normalizer"
```

---

### Task B5: Persona builder (orchestrates merging)

**Files:**
- Create: `backend/src/hunt/ingest/builder.py`

- [ ] **Step 1: Write `builder.py`**

```python
from hunt.persona.models import PersonaIn
from hunt.persona.repo import PersonaRepo


def merge_personas(*personas: PersonaIn) -> PersonaIn:
    """Combine multiple PersonaIn into one, deduplicating skills by name (case-insensitive)."""
    if not personas:
        return PersonaIn()
    base = personas[0].model_copy(deep=True)
    for p in personas[1:]:
        base.full_name = base.full_name or p.full_name
        base.headline = base.headline or p.headline
        base.location = base.location or p.location
        base.summary = base.summary or p.summary
        seen_skill = {s.name.lower() for s in base.skills}
        for s in p.skills:
            if s.name.lower() not in seen_skill:
                base.skills.append(s)
                seen_skill.add(s.name.lower())
        base.experiences.extend(p.experiences)
        base.projects.extend(p.projects)
        base.educations.extend(p.educations)
        base.extracurriculars.extend(p.extracurriculars)
        base.certifications.extend(p.certifications)
    return base


def commit_persona(user_id: str, persona: PersonaIn) -> None:
    PersonaRepo(user_id).upsert(persona)
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/ingest/builder.py
git commit -m "feat(ingest): persona builder merges multiple sources into the graph"
```

---

## Phase C — Persona API + Frontend Onboarding

### Task C1: Persona FastAPI router

**Files:**
- Create: `backend/src/hunt/persona/router.py`
- Modify: `backend/src/hunt/main.py`

- [ ] **Step 1: Write `router.py`**

```python
from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.ingest import github, linkedin, resume
from hunt.ingest.builder import commit_persona
from hunt.persona.models import PersonaIn, PersonaOut
from hunt.persona.repo import PersonaRepo


router = APIRouter()


class GitHubIngestRequest(BaseModel):
    username: str


class LinkedInIngestRequest(BaseModel):
    raw: dict


@router.get("", response_model=PersonaOut)
async def get_persona(user: User = Depends(get_current_user)) -> PersonaOut:
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/resume", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_resume(
    file: UploadFile, user: User = Depends(get_current_user)
) -> PersonaOut:
    if file.content_type not in {"application/pdf", "text/plain"}:
        raise HTTPException(415, "only PDF or plain text resumes supported")
    raw = await file.read()
    if file.content_type == "application/pdf":
        persona = await resume.parse_pdf(raw)
    else:
        persona = await resume.parse_text(raw.decode("utf-8", errors="replace"))
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/github", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_github(
    req: GitHubIngestRequest, user: User = Depends(get_current_user)
) -> PersonaOut:
    projects = await github.fetch_user_repos(req.username)
    persona = PersonaIn(projects=projects)
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()


@router.post("/ingest/linkedin", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
async def ingest_linkedin(
    req: LinkedInIngestRequest, user: User = Depends(get_current_user)
) -> PersonaOut:
    persona = linkedin.normalize(req.raw)
    commit_persona(str(user.id), persona)
    return PersonaRepo(str(user.id)).fetch()
```

- [ ] **Step 2: Modify `main.py`** — add the persona router

In `create_app`, after the auth router include line, add:

```python
    from hunt.persona.router import router as persona_router

    app.include_router(persona_router, prefix="/persona", tags=["persona"])
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/persona/router.py backend/src/hunt/main.py
git commit -m "feat(persona): /persona REST API (get, ingest resume/github/linkedin)"
```

---

### Task C2: Persona API E2E test

**Files:**
- Create: `backend/tests/test_persona_api.py`

- [ ] **Step 1: Write test**

```python
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest


@pytest.mark.asyncio
async def test_get_persona_requires_auth(client):
    r = await client.get("/persona")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_ingest_linkedin_persists(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    await client.post("/auth/signup", json={"email": "p@b.co", "password": "hunter2!"})
    raw = json.loads(Path("tests/fixtures/sample_linkedin.json").read_text())
    r = await client.post("/persona/ingest/linkedin", json={"raw": raw})
    assert r.status_code == 201
    body = r.json()
    assert body["full_name"] == "Alice Example"
    assert {s["name"] for s in body["skills"]} == {"Python", "Rust"}


@pytest.mark.asyncio
async def test_ingest_resume_text_persists(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    fake_llm = {
        "full_name": "Bob",
        "headline": None,
        "location": None,
        "summary": None,
        "skills": [{"name": "Python"}],
        "experiences": [],
        "projects": [],
        "educations": [],
        "extracurriculars": [],
        "certifications": [],
    }

    await client.post("/auth/signup", json={"email": "rt@b.co", "password": "hunter2!"})
    with patch("hunt.ingest.resume.extract_json", new=AsyncMock(return_value=fake_llm)):
        files = {"file": ("resume.txt", b"Bob\nSkills: Python", "text/plain")}
        r = await client.post("/persona/ingest/resume", files=files)
    assert r.status_code == 201
    assert r.json()["full_name"] == "Bob"
```

- [ ] **Step 2: Run, expect pass**

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest tests/test_persona_api.py -v
```
Expected: 3 passed.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_persona_api.py
git commit -m "test(persona): API E2E tests for ingest + get"
```

---

### Task C3: Frontend persona hooks

**Files:**
- Create: `frontend/lib/persona.ts`

- [ ] **Step 1: Write `persona.ts`**

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type Skill = { name: string; category?: string | null; years?: number | null };
export type Experience = {
  title: string; company: string;
  start_date?: string | null; end_date?: string | null;
  description?: string | null; skills?: string[];
};
export type Project = {
  name: string; url?: string | null; description?: string | null;
  impact?: string | null; stars?: number | null; primary_language?: string | null;
  skills?: string[];
};
export type Persona = {
  user_id: string;
  updated_at: string;
  full_name?: string | null;
  headline?: string | null;
  location?: string | null;
  summary?: string | null;
  skills: Skill[];
  experiences: Experience[];
  projects: Project[];
  educations: { degree: string; institution: string; field?: string | null; start_year?: number | null; end_year?: number | null }[];
  extracurriculars: { activity: string; role?: string | null; start_year?: number | null; end_year?: number | null }[];
  certifications: { name: string; issuer?: string | null; year?: number | null }[];
};

export function usePersona() {
  return useQuery<Persona | null>({
    queryKey: ["persona"],
    queryFn: async () => {
      try {
        return await api<Persona>("/persona");
      } catch {
        return null;
      }
    },
  });
}

export function useIngestGitHub() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { username: string }) =>
      api<Persona>("/persona/ingest/github", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}

export function useIngestLinkedIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (raw: unknown) =>
      api<Persona>("/persona/ingest/linkedin", { method: "POST", body: JSON.stringify({ raw }) }),
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}

export function useIngestResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8005";
      const res = await fetch(`${API_BASE}/persona/ingest/resume`, {
        method: "POST",
        body: fd,
        credentials: "include",
      });
      if (!res.ok) throw new Error(await res.text());
      return (await res.json()) as Persona;
    },
    onSuccess: (data) => qc.setQueryData(["persona"], data),
  });
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/lib/persona.ts
git commit -m "feat(frontend): persona hooks (TanStack Query)"
```

---

### Task C4: Onboarding wizard page

**Files:**
- Create: `frontend/app/(app)/onboard/page.tsx`

- [ ] **Step 1: Write the page**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useIngestGitHub, useIngestLinkedIn, useIngestResume } from "../../../lib/persona";
import { useMe } from "../../../lib/auth";

type Step = "intro" | "resume" | "github" | "linkedin" | "done";

export default function OnboardPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const [step, setStep] = useState<Step>("intro");
  const [error, setError] = useState<string | null>(null);

  const ingestResume = useIngestResume();
  const ingestGitHub = useIngestGitHub();
  const ingestLinkedIn = useIngestLinkedIn();

  if (!isLoading && !user) {
    router.replace("/auth");
    return null;
  }

  return (
    <main className="min-h-screen px-6 py-16 max-w-measure mx-auto">
      <header className="mb-12">
        <p className="text-sm uppercase tracking-[0.2em] text-muted">Onboarding</p>
        <h1 className="font-serif text-4xl mt-2">Tell us about you.</h1>
        <p className="text-muted mt-2">Three sources. Two minutes. The agents take it from there.</p>
      </header>

      {error && <p className="text-accent mb-6">{error}</p>}

      {step === "intro" && (
        <section className="space-y-6">
          <p>Your data stays on this machine. We build a private graph from your resume, GitHub, and LinkedIn — used only to match you to jobs.</p>
          <button onClick={() => setStep("resume")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Begin</button>
        </section>
      )}

      {step === "resume" && (
        <section className="space-y-6">
          <h2 className="font-serif text-2xl">Step 1 — Resume</h2>
          <p className="text-muted">Upload a PDF or text resume. We extract structured data with Claude.</p>
          <input
            type="file"
            accept="application/pdf,text/plain"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              setError(null);
              try {
                await ingestResume.mutateAsync(f);
                setStep("github");
              } catch (err) {
                setError((err as Error).message || "Resume parse failed");
              }
            }}
            className="block"
          />
          <div className="flex justify-between text-sm text-muted pt-4">
            <button onClick={() => setStep("intro")}>← Back</button>
            <button onClick={() => setStep("github")} className="underline">Skip</button>
          </div>
        </section>
      )}

      {step === "github" && (
        <GitHubStep
          onSubmit={async (username) => {
            setError(null);
            try {
              await ingestGitHub.mutateAsync({ username });
              setStep("linkedin");
            } catch (err) {
              setError((err as Error).message || "GitHub fetch failed");
            }
          }}
          onSkip={() => setStep("linkedin")}
          onBack={() => setStep("resume")}
        />
      )}

      {step === "linkedin" && (
        <LinkedInStep
          onSubmit={async (raw) => {
            setError(null);
            try {
              await ingestLinkedIn.mutateAsync(raw);
              setStep("done");
            } catch (err) {
              setError((err as Error).message || "LinkedIn import failed");
            }
          }}
          onSkip={() => setStep("done")}
          onBack={() => setStep("github")}
        />
      )}

      {step === "done" && (
        <section className="space-y-6">
          <h2 className="font-serif text-2xl">All set.</h2>
          <p className="text-muted">Your persona graph is built. The agents start hunting once SP-2 ships.</p>
          <button onClick={() => router.push("/persona")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">View persona</button>
        </section>
      )}
    </main>
  );
}

function GitHubStep({ onSubmit, onSkip, onBack }: { onSubmit: (u: string) => void; onSkip: () => void; onBack: () => void }) {
  const [u, setU] = useState("");
  return (
    <section className="space-y-6">
      <h2 className="font-serif text-2xl">Step 2 — GitHub</h2>
      <p className="text-muted">Your username only. We pull non-fork, non-archived repos.</p>
      <input value={u} onChange={(e) => setU(e.target.value)} placeholder="github username" className="w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink" />
      <div className="flex items-center gap-4">
        <button onClick={() => onSubmit(u)} disabled={!u} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">Continue</button>
        <button onClick={onSkip} className="text-sm underline text-muted">Skip</button>
        <button onClick={onBack} className="text-sm underline text-muted ml-auto">← Back</button>
      </div>
    </section>
  );
}

function LinkedInStep({ onSubmit, onSkip, onBack }: { onSubmit: (raw: unknown) => void; onSkip: () => void; onBack: () => void }) {
  const [text, setText] = useState("");
  const [parseErr, setParseErr] = useState<string | null>(null);
  return (
    <section className="space-y-6">
      <h2 className="font-serif text-2xl">Step 3 — LinkedIn</h2>
      <p className="text-muted">Export your data from LinkedIn (Settings → Get a copy of your data → Profile). Paste the JSON below.</p>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder='{"profile": {...}, "positions": [...], ...}'
        className="w-full h-48 border border-rule p-3 font-mono text-xs bg-transparent"
      />
      {parseErr && <p className="text-accent text-sm">{parseErr}</p>}
      <div className="flex items-center gap-4">
        <button
          onClick={() => {
            try {
              onSubmit(JSON.parse(text));
            } catch {
              setParseErr("Not valid JSON");
            }
          }}
          disabled={!text.trim()}
          className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
        >
          Continue
        </button>
        <button onClick={onSkip} className="text-sm underline text-muted">Skip</button>
        <button onClick={onBack} className="text-sm underline text-muted ml-auto">← Back</button>
      </div>
    </section>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/onboard/page.tsx"
git commit -m "feat(frontend): onboarding wizard (resume/GitHub/LinkedIn)"
```

---

### Task C5: Persona view page

**Files:**
- Create: `frontend/app/(app)/persona/page.tsx`

- [ ] **Step 1: Write the page**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { usePersona } from "../../../lib/persona";

export default function PersonaPage() {
  const { data: user, isLoading: authLoading } = useMe();
  const router = useRouter();
  const { data: persona, isLoading } = usePersona();

  useEffect(() => {
    if (!authLoading && !user) router.replace("/auth");
  }, [user, authLoading, router]);

  if (authLoading || isLoading || !user) {
    return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;
  }

  if (!persona || !persona.full_name) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-6">
        <h1 className="font-serif text-3xl">No persona yet</h1>
        <p className="text-muted">Run onboarding to build your persona graph.</p>
        <button onClick={() => router.push("/onboard")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Start onboarding</button>
      </main>
    );
  }

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-6">
        <h1 className="font-serif text-4xl">{persona.full_name}</h1>
        {persona.headline && <p className="text-muted text-lg mt-2">{persona.headline}</p>}
        {persona.location && <p className="text-sm text-muted mt-1">{persona.location}</p>}
      </header>

      {persona.summary && (
        <section>
          <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Summary</h2>
          <p>{persona.summary}</p>
        </section>
      )}

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Skills ({persona.skills.length})</h2>
        <div className="flex flex-wrap gap-2">
          {persona.skills.map((s) => (
            <span key={s.name} className="border border-rule px-3 py-1 text-sm">{s.name}</span>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Experience ({persona.experiences.length})</h2>
        <div className="space-y-6">
          {persona.experiences.map((e, i) => (
            <div key={i}>
              <div className="font-serif text-lg">{e.title}</div>
              <div className="text-muted">{e.company} · {e.start_date} → {e.end_date ?? "Present"}</div>
              {e.description && <p className="mt-1 text-sm">{e.description}</p>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Projects ({persona.projects.length})</h2>
        <div className="space-y-4">
          {persona.projects.map((p, i) => (
            <div key={i}>
              <div className="font-serif text-lg">
                {p.url ? <a href={p.url} target="_blank" className="underline">{p.name}</a> : p.name}
                {p.stars != null && <span className="ml-2 text-sm text-muted">★ {p.stars}</span>}
              </div>
              {p.description && <p className="text-sm">{p.description}</p>}
              {p.primary_language && <p className="text-xs text-muted mt-1">{p.primary_language}</p>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Education</h2>
        <div className="space-y-2">
          {persona.educations.map((e, i) => (
            <div key={i} className="font-serif">{e.degree} · {e.institution}</div>
          ))}
        </div>
      </section>
    </main>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/persona/page.tsx"
git commit -m "feat(frontend): persona view page"
```

---

### Task C6: Update dashboard to link onboarding/persona

**Files:**
- Modify: `frontend/app/(app)/dashboard/page.tsx`

- [ ] **Step 1: Replace the body of the page**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useMe } from "../../../lib/auth";
import { usePersona } from "../../../lib/persona";

export default function DashboardPage() {
  const { data: user, isLoading } = useMe();
  const { data: persona } = usePersona();
  const logout = useLogout();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  const hasPersona = !!persona?.full_name;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="flex items-baseline justify-between border-b border-rule pb-4">
        <h1 className="font-serif text-3xl">Dashboard</h1>
        <button onClick={() => logout.mutate()} className="text-sm underline text-muted hover:text-ink">Log out</button>
      </header>
      <p className="text-muted">Signed in as <span className="text-ink">{user.email}</span></p>

      {!hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Build your persona</h2>
          <p className="text-muted mt-2">Upload your resume, link GitHub, paste a LinkedIn export. Two minutes.</p>
          <button onClick={() => router.push("/onboard")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Start onboarding</button>
        </section>
      )}

      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Your persona</h2>
          <p className="text-muted mt-2">{persona.skills.length} skills · {persona.experiences.length} experiences · {persona.projects.length} projects</p>
          <button onClick={() => router.push("/persona")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">View persona</button>
        </section>
      )}
    </main>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): dashboard links to onboarding or persona based on state"
```

---

## Phase D — Smoke test + tag

### Task D1: Volume mount for persona dir

**Files:**
- Modify: `docker-compose.yml`

- [ ] **Step 1: Verify the existing `./data:/app/data` volume mount on backend**

It already exists from Phase D of SP-1A. The `data/persona/{user_id}.db` files will land in the host's `data/persona/` dir.

- [ ] **Step 2: Add frontend volume mount for the new directories**

Append to the frontend service's `volumes:`:

```yaml
      - ./frontend/components:/app/components
```

(May already exist — if so, no change.)

- [ ] **Step 3: Commit if changed**

```bash
git add docker-compose.yml
git commit -m "chore(compose): ensure components volume mount for hot-reload"
```

(Skip commit if no change needed.)

---

### Task D2: Run all tests in Docker

- [ ] **Step 1: Build and run**

```bash
cd D:/hunt
docker compose build backend
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```

Expected: 26 (auth) + 3 (persona_db) + 2 (resume) + 1 (github) + 1 (linkedin) + 3 (persona_api) = **36 passed**.

If any fail, fix and re-run.

- [ ] **Step 2: No commit unless fixes were needed**

---

### Task D3: Browser smoke test

- [ ] **Step 1: Bring everything up**

```bash
docker compose up --build
```

- [ ] **Step 2: Verify the flow manually in browser**

Open `http://localhost:3001`. Sign up (if you don't have an account from SP-1A). On `/dashboard`, click "Start onboarding". 

- Upload a real PDF resume → wait for the LLM to parse → should advance to GitHub step.
- Enter your GitHub username → should advance to LinkedIn step.
- Paste a JSON LinkedIn export (or skip) → see "All set".
- Click "View persona" → confirm skills, experiences, projects render.

- [ ] **Step 3: Verify on disk**

```bash
ls data/persona/
```

Expected: a `<user_id>.db` file exists (this is the Kuzu database).

- [ ] **Step 4: Verify via curl**

```bash
curl http://localhost:8005/persona -b /tmp/hunt-cookies.txt
```

Expected: JSON with your skills, experiences, projects.

---

### Task D4: Tag SP-1B

- [ ] **Step 1: Tag**

```bash
git tag -a sp1b-persona-graph -m "SP-1B complete: persona graph + ingestion"
```

- [ ] **Step 2: Update README sub-project status table**

Mark SP-1B `✅ Tagged sp1b-persona-graph`. Mark SP-2 as ⏳ Next.

- [ ] **Step 3: Commit README**

```bash
git add README.md
git commit -m "docs(readme): mark SP-1B complete"
```

---

## Acceptance Criteria

- [ ] `pytest -v` passes ≥ 36 tests in Docker
- [ ] `POST /persona/ingest/resume` parses a PDF/text resume and persists to Kuzu
- [ ] `POST /persona/ingest/github` fetches non-fork non-archived repos and stores them as projects
- [ ] `POST /persona/ingest/linkedin` normalizes raw JSON and stores it
- [ ] `GET /persona` returns the merged persona scoped to the authenticated user
- [ ] Browser onboarding wizard completes end-to-end with a real resume PDF
- [ ] Persona view renders skills, experiences, projects
- [ ] Dashboard shows "Start onboarding" or "View persona" depending on graph state
- [ ] Per-user Kuzu file appears at `data/persona/{user_id}.db`
- [ ] No data crosses users — `PersonaRepo("user-1")` and `PersonaRepo("user-2")` are isolated

## Out of Scope

- LinkedIn API ingestion (deferred — manual JSON export only in v1)
- Job hunting (SP-2)
- Persona graph visualization (uses simple list view; rich graph viz is SP-10)
- Re-ingestion / merge conflict resolution beyond MERGE semantics
- Resume PDF that's purely scanned images (OCR is post-v1)
