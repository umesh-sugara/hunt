# SP-6 — Reflection + Adaptive Loop Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Aggregate every outcome (Job statuses, EmailMessages, CoachSessions) and produce LLM-generated insights + threshold suggestions. After this sub-project, an authenticated user can hit `/reflections/digest` to get an editorial summary of what's been learned ("you got 3x more responses on Python+remote roles than ML roles") and `/reflections/thresholds` to see suggested adjustments to legitimacy/match cutoffs based on outcome correlation.

**Architecture:** A `ReflectionGenerator` reads traces from MongoDB, computes simple aggregates (response rate per source, conversion by match-score bucket, ghost rate), then calls Gemini DEEP to produce a markdown digest with actionable insights. Threshold suggestions are computed deterministically from outcome buckets (no LLM needed).

**Tech Stack:** Existing — Gemini DEEP via `hunt.llm.extract_json`, Beanie aggregations, FastAPI, Next.js.

---

## File Structure

**Backend new:**
- `backend/src/hunt/reflect/__init__.py`
- `backend/src/hunt/reflect/aggregator.py` — pure-data outcome stats
- `backend/src/hunt/reflect/digest.py` — Gemini-based markdown digest
- `backend/src/hunt/reflect/thresholds.py` — deterministic threshold suggester
- `backend/src/hunt/reflect/router.py` — `/reflections/*` REST
- `backend/tests/test_reflect_aggregator.py`
- `backend/tests/test_reflect_thresholds.py`
- `backend/tests/test_reflect_api.py`

**Backend modified:**
- `backend/src/hunt/main.py` — include `/reflections` router

**Frontend new:**
- `frontend/lib/reflections.ts`
- `frontend/app/(app)/reflections/page.tsx`

**Frontend modified:**
- `frontend/app/(app)/dashboard/page.tsx` — Reflections tile

---

## Phase A — Aggregator + Thresholds (no LLM)

### Task A1: `__init__.py` + `aggregator.py` — TDD

**Files:** `backend/src/hunt/reflect/__init__.py`, `aggregator.py`, `tests/test_reflect_aggregator.py`

- [ ] Write `__init__.py`: `"""Reflection: aggregate outcomes, generate digest, suggest thresholds."""`

- [ ] Write failing test:

```python
import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes


@pytest.mark.asyncio
async def test_aggregate_returns_stats(client):
    await client.post("/auth/signup", json={"email": "agg@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    # Insert 3 jobs with mixed statuses
    for i, status in enumerate(["shortlisted", "rejected", "interview"]):
        j = Job(
            user_id=user_id, source="remotive", external_id=f"a{i}",
            title=f"Eng {i}", company=f"Co {i}", url=f"https://x.co/{i}",
            description="…", legitimacy_score=0.9, legitimacy_reasons=["ok"],
            match_score=0.8, rank_score=0.85, status=status,
        )
        await j.insert()

    stats = await aggregate_outcomes(user_id=user_id)
    assert isinstance(stats, OutcomeStats)
    assert stats.total_jobs == 3
    assert stats.by_status["shortlisted"] == 1
    assert stats.by_status["rejected"] == 1
    assert stats.by_status["interview"] == 1
    assert stats.response_rate >= 0
```

- [ ] Run failing.

- [ ] Implement `aggregator.py`:

```python
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from hunt.jobs.models import Job


class OutcomeStats(BaseModel):
    user_id: str
    total_jobs: int
    by_status: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)
    response_rate: float  # interviews + offers / applied
    avg_match_score: float
    avg_legitimacy_score: float
    avg_rank_score: float
    interview_count: int
    offer_count: int
    rejection_count: int
    ghost_count: int  # status == shortlisted but >14 days old


async def aggregate_outcomes(*, user_id: str) -> OutcomeStats:
    jobs = await Job.find(Job.user_id == user_id).to_list()

    by_status = Counter(j.status for j in jobs)
    by_source = Counter(j.source for j in jobs)

    interview = by_status.get("interview", 0)
    offer = by_status.get("offer", 0)
    rejection = by_status.get("rejected", 0)
    applied = interview + offer + rejection
    response_rate = (interview + offer) / applied if applied > 0 else 0.0

    now = datetime.now(timezone.utc)
    ghost = sum(
        1 for j in jobs
        if j.status == "shortlisted" and (now - j.discovered_at).days > 14
    )

    return OutcomeStats(
        user_id=user_id,
        total_jobs=len(jobs),
        by_status=dict(by_status),
        by_source=dict(by_source),
        response_rate=response_rate,
        avg_match_score=sum(j.match_score for j in jobs) / len(jobs) if jobs else 0.0,
        avg_legitimacy_score=sum(j.legitimacy_score for j in jobs) / len(jobs) if jobs else 0.0,
        avg_rank_score=sum(j.rank_score for j in jobs) / len(jobs) if jobs else 0.0,
        interview_count=interview,
        offer_count=offer,
        rejection_count=rejection,
        ghost_count=ghost,
    )
```

- [ ] Run, expect 1 passed.

- [ ] Commit:
```
git add backend/src/hunt/reflect/__init__.py backend/src/hunt/reflect/aggregator.py backend/tests/test_reflect_aggregator.py
git commit -m "feat(reflect): outcome aggregator with status/source/score stats"
```

---

### Task A2: Threshold suggester — TDD (deterministic, no LLM)

**Files:** `backend/src/hunt/reflect/thresholds.py`, `backend/tests/test_reflect_thresholds.py`

- [ ] Write failing test:

```python
import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


def test_suggest_with_no_jobs_returns_defaults():
    s = suggest_thresholds(jobs=[])
    assert isinstance(s, ThresholdSuggestion)
    assert s.match_threshold == 0.70
    assert s.legitimacy_threshold == 0.85


def test_suggest_raises_match_threshold_when_low_match_jobs_dont_convert():
    # Jobs with match < 0.7 all rejected; jobs >= 0.7 converted
    jobs = []
    for i in range(20):
        if i < 10:
            jobs.append({"match_score": 0.5, "status": "rejected"})
        else:
            jobs.append({"match_score": 0.85, "status": "interview"})
    s = suggest_thresholds(jobs=jobs)
    assert s.match_threshold > 0.70
    assert s.notes  # has explanatory notes


def test_suggest_lowers_legitimacy_when_no_correlation():
    # No correlation between legitimacy and outcome → can lower threshold
    jobs = []
    for i in range(20):
        jobs.append({"legitimacy_score": 0.7, "status": "interview" if i % 2 == 0 else "rejected"})
    s = suggest_thresholds(jobs=jobs)
    # With both outcomes evenly split below 0.85, threshold may be relaxed
    assert s.legitimacy_threshold <= 0.85
```

- [ ] Run failing.

- [ ] Implement `thresholds.py`:

```python
from __future__ import annotations

from pydantic import BaseModel, Field


DEFAULT_MATCH_THRESHOLD = 0.70
DEFAULT_LEGITIMACY_THRESHOLD = 0.85
MIN_SAMPLES = 10


class ThresholdSuggestion(BaseModel):
    match_threshold: float
    legitimacy_threshold: float
    notes: list[str] = Field(default_factory=list)


def _conversion_above(jobs: list[dict], field: str, threshold: float) -> tuple[int, int]:
    """Return (above_threshold_converted, above_threshold_total) for jobs with terminal status."""
    above = [j for j in jobs if j.get(field, 0.0) >= threshold and j.get("status") in {"interview", "offer", "rejected"}]
    converted = sum(1 for j in above if j.get("status") in {"interview", "offer"})
    return converted, len(above)


def _conversion_below(jobs: list[dict], field: str, threshold: float) -> tuple[int, int]:
    below = [j for j in jobs if j.get(field, 0.0) < threshold and j.get("status") in {"interview", "offer", "rejected"}]
    converted = sum(1 for j in below if j.get("status") in {"interview", "offer"})
    return converted, len(below)


def suggest_thresholds(*, jobs: list[dict]) -> ThresholdSuggestion:
    """Deterministic threshold suggester based on conversion rate by score bucket.

    Heuristics:
    - If jobs below match_threshold convert significantly less than above → keep or raise.
    - If jobs above and below convert similarly → safe to lower (cast a wider net).
    - Same logic for legitimacy.
    - Always return MIN/MAX-bounded values.
    """
    notes: list[str] = []
    match_t = DEFAULT_MATCH_THRESHOLD
    legit_t = DEFAULT_LEGITIMACY_THRESHOLD

    if len(jobs) < MIN_SAMPLES:
        notes.append(f"only {len(jobs)} samples; thresholds remain at defaults until {MIN_SAMPLES}+ outcomes accumulate")
        return ThresholdSuggestion(match_threshold=match_t, legitimacy_threshold=legit_t, notes=notes)

    # Match threshold tuning
    above_c, above_n = _conversion_above(jobs, "match_score", DEFAULT_MATCH_THRESHOLD)
    below_c, below_n = _conversion_below(jobs, "match_score", DEFAULT_MATCH_THRESHOLD)
    above_rate = above_c / above_n if above_n > 0 else 0
    below_rate = below_c / below_n if below_n > 0 else 0

    if below_n >= 5 and above_rate > below_rate * 1.5:
        match_t = min(0.85, DEFAULT_MATCH_THRESHOLD + 0.05)
        notes.append(
            f"low-match jobs converted {below_rate:.0%} vs {above_rate:.0%} for high-match → "
            f"raising match threshold to {match_t:.2f}"
        )
    elif below_n >= 5 and abs(above_rate - below_rate) < 0.05:
        match_t = max(0.50, DEFAULT_MATCH_THRESHOLD - 0.05)
        notes.append(
            f"match score not predictive of conversion ({above_rate:.0%} vs {below_rate:.0%}) → "
            f"lowering threshold to {match_t:.2f} to widen the net"
        )

    # Legitimacy threshold tuning (similar logic)
    above_c, above_n = _conversion_above(jobs, "legitimacy_score", DEFAULT_LEGITIMACY_THRESHOLD)
    below_c, below_n = _conversion_below(jobs, "legitimacy_score", DEFAULT_LEGITIMACY_THRESHOLD)
    above_rate = above_c / above_n if above_n > 0 else 0
    below_rate = below_c / below_n if below_n > 0 else 0

    if below_n >= 5 and above_rate > below_rate * 1.5:
        legit_t = min(0.95, DEFAULT_LEGITIMACY_THRESHOLD + 0.05)
        notes.append(f"raising legitimacy threshold to {legit_t:.2f} (low-legitimacy jobs underperformed)")
    elif below_n >= 5 and abs(above_rate - below_rate) < 0.05:
        legit_t = max(0.60, DEFAULT_LEGITIMACY_THRESHOLD - 0.05)
        notes.append(f"lowering legitimacy threshold to {legit_t:.2f} (no signal in current data)")

    return ThresholdSuggestion(
        match_threshold=round(match_t, 2),
        legitimacy_threshold=round(legit_t, 2),
        notes=notes,
    )
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
```
git add backend/src/hunt/reflect/thresholds.py backend/tests/test_reflect_thresholds.py
git commit -m "feat(reflect): deterministic threshold suggester from outcome buckets"
```

---

## Phase B — Digest + API + Frontend

### Task B1: Digest generator

**Files:** `backend/src/hunt/reflect/digest.py`

- [ ] Write `digest.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from hunt.coach.models import CoachSession
from hunt.email.models import EmailMessage, Interview
from hunt.llm import extract_json
from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes
from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


_SYSTEM = """You are an analyst writing a weekly job-hunt reflection digest for the candidate.

Given outcome stats, surface 3-5 specific, actionable insights they wouldn't notice
on their own. Be concrete (cite numbers, sources, companies). Avoid empty
encouragement. End with a 1-sentence "next-week focus" recommendation.

Return ONLY this JSON:
{
  "headline": string (one sentence summary of the week),
  "insights": [string, ...],   // 3-5 specific findings
  "next_focus": string         // single sentence
}

No markdown, no JSON in prose, JSON only.
"""


class Digest(BaseModel):
    headline: str
    insights: list[str] = Field(default_factory=list)
    next_focus: str
    stats: OutcomeStats
    threshold_suggestion: ThresholdSuggestion
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


async def generate_digest(*, user_id: str) -> Digest:
    stats = await aggregate_outcomes(user_id=user_id)

    # Pull supporting data for the LLM
    from hunt.jobs.models import Job
    jobs = await Job.find(Job.user_id == user_id).to_list()
    job_dicts = [
        {"match_score": j.match_score, "legitimacy_score": j.legitimacy_score, "status": j.status}
        for j in jobs
    ]
    threshold_suggestion = suggest_thresholds(jobs=job_dicts)

    interviews = await Interview.find(Interview.user_id == user_id).to_list()
    invites_count = len(interviews)
    coach_count = await CoachSession.find(CoachSession.user_id == user_id).count()

    user_content = (
        "=== STATS ===\n"
        f"Total jobs tracked: {stats.total_jobs}\n"
        f"By status: {stats.by_status}\n"
        f"By source: {stats.by_source}\n"
        f"Response rate: {stats.response_rate:.0%}\n"
        f"Avg match: {stats.avg_match_score:.2f} · Avg legitimacy: {stats.avg_legitimacy_score:.2f}\n"
        f"Interviews scheduled: {invites_count}\n"
        f"Coach sessions: {coach_count}\n"
        f"Ghost (>14d shortlisted): {stats.ghost_count}\n"
    )

    if stats.total_jobs == 0:
        return Digest(
            headline="No outcomes tracked yet — start hunting and applying to begin learning.",
            insights=[],
            next_focus="Run a hunt and tailor at least one application this week.",
            stats=stats,
            threshold_suggestion=threshold_suggestion,
        )

    data = await extract_json(system_prompt=_SYSTEM, user_content=user_content, max_tokens=3000)
    return Digest(
        headline=data.get("headline", "Weekly digest"),
        insights=list(data.get("insights") or []),
        next_focus=data.get("next_focus", ""),
        stats=stats,
        threshold_suggestion=threshold_suggestion,
    )
```

- [ ] Commit:
```
git add backend/src/hunt/reflect/digest.py
git commit -m "feat(reflect): LLM-based weekly digest generator"
```

---

### Task B2: Reflections API + main.py

**Files:** `backend/src/hunt/reflect/router.py`, modify `main.py`

- [ ] Write `router.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes
from hunt.reflect.digest import Digest, generate_digest
from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


router = APIRouter()


@router.get("/stats", response_model=OutcomeStats)
async def stats(user: User = Depends(get_current_user)) -> OutcomeStats:
    return await aggregate_outcomes(user_id=str(user.id))


@router.get("/thresholds", response_model=ThresholdSuggestion)
async def thresholds(user: User = Depends(get_current_user)) -> ThresholdSuggestion:
    from hunt.jobs.models import Job
    jobs = await Job.find(Job.user_id == str(user.id)).to_list()
    job_dicts = [
        {"match_score": j.match_score, "legitimacy_score": j.legitimacy_score, "status": j.status}
        for j in jobs
    ]
    return suggest_thresholds(jobs=job_dicts)


@router.get("/digest", response_model=Digest)
async def digest(user: User = Depends(get_current_user)) -> Digest:
    return await generate_digest(user_id=str(user.id))
```

- [ ] Modify `main.py`:
```python
    from hunt.reflect.router import router as reflect_router
    app.include_router(reflect_router, prefix="/reflections", tags=["reflections"])
```

- [ ] Commit:
```
git add backend/src/hunt/reflect/router.py backend/src/hunt/main.py
git commit -m "feat(reflect): /reflections API (stats, thresholds, digest)"
```

---

### Task B3: Reflections API E2E test

**Files:** `backend/tests/test_reflect_api.py`

- [ ] Write test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_reflections_require_auth(client):
    r = await client.get("/reflections/stats")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_stats_returns_zero_for_new_user(client):
    await client.post("/auth/signup", json={"email": "r@b.co", "password": "hunter2!"})
    r = await client.get("/reflections/stats")
    assert r.status_code == 200
    assert r.json()["total_jobs"] == 0


@pytest.mark.asyncio
async def test_digest_with_jobs(client):
    await client.post("/auth/signup", json={"email": "rd@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    for i in range(3):
        await Job(
            user_id=user_id, source="remotive", external_id=f"r{i}",
            title=f"Eng {i}", company=f"Co{i}", url=f"https://x.co/{i}",
            description="…", legitimacy_score=0.9, legitimacy_reasons=["ok"],
            match_score=0.8, rank_score=0.85,
            status=["interview", "rejected", "shortlisted"][i],
        ).insert()

    fake_digest = {
        "headline": "You have 1 interview from 2 applications.",
        "insights": ["Remote roles are converting better than onsite."],
        "next_focus": "Tailor 3 more applications this week."
    }

    with patch("hunt.reflect.digest.extract_json", new=AsyncMock(return_value=fake_digest)):
        r = await client.get("/reflections/digest")

    assert r.status_code == 200
    body = r.json()
    assert body["headline"] == "You have 1 interview from 2 applications."
    assert body["stats"]["total_jobs"] == 3
    assert body["threshold_suggestion"]["match_threshold"] >= 0.5
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
```
git add backend/tests/test_reflect_api.py
git commit -m "test(reflect): API E2E for stats/thresholds/digest"
```

---

### Task B4: Frontend reflections

**Files:** `frontend/lib/reflections.ts`, `frontend/app/(app)/reflections/page.tsx`, modify `dashboard/page.tsx`

- [ ] Write `frontend/lib/reflections.ts`:

```ts
"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type Stats = {
  user_id: string; total_jobs: number;
  by_status: Record<string, number>; by_source: Record<string, number>;
  response_rate: number; avg_match_score: number; avg_legitimacy_score: number;
  avg_rank_score: number; interview_count: number; offer_count: number;
  rejection_count: number; ghost_count: number;
};
export type ThresholdSuggestion = { match_threshold: number; legitimacy_threshold: number; notes: string[] };
export type Digest = {
  headline: string; insights: string[]; next_focus: string;
  stats: Stats; threshold_suggestion: ThresholdSuggestion; generated_at: string;
};

export function useStats() {
  return useQuery<Stats>({ queryKey: ["reflect_stats"], queryFn: () => api<Stats>("/reflections/stats") });
}
export function useDigest() {
  return useQuery<Digest>({ queryKey: ["reflect_digest"], queryFn: () => api<Digest>("/reflections/digest") });
}
```

- [ ] Write `frontend/app/(app)/reflections/page.tsx`:

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { useDigest } from "../../../lib/reflections";

export default function ReflectionsPage() {
  const { data: user, isLoading } = useMe();
  const { data: digest, isLoading: digestLoading, refetch, isFetching } = useDigest();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Reflections</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>

      {digestLoading && <p className="text-muted">Generating digest…</p>}

      {digest && (
        <>
          <section className="space-y-3">
            <h2 className="font-serif text-2xl">{digest.headline}</h2>
            <p className="text-muted text-sm">Generated {new Date(digest.generated_at).toLocaleString()}</p>
          </section>

          <section className="space-y-4">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted">Insights</h3>
            <ul className="space-y-3">
              {digest.insights.map((s, i) => <li key={i} className="border-l-2 border-rule pl-4">{s}</li>)}
            </ul>
          </section>

          <section className="border border-rule p-6">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted mb-2">Next-week focus</h3>
            <p className="font-serif text-lg">{digest.next_focus}</p>
          </section>

          <section className="grid grid-cols-2 gap-6">
            <Stat label="Total jobs" value={digest.stats.total_jobs} />
            <Stat label="Response rate" value={`${(digest.stats.response_rate * 100).toFixed(0)}%`} />
            <Stat label="Interviews" value={digest.stats.interview_count} />
            <Stat label="Offers" value={digest.stats.offer_count} />
            <Stat label="Rejections" value={digest.stats.rejection_count} />
            <Stat label="Ghosted (>14d)" value={digest.stats.ghost_count} />
          </section>

          <section className="border border-rule p-6">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted mb-2">Suggested thresholds</h3>
            <p>Match: <strong>{digest.threshold_suggestion.match_threshold.toFixed(2)}</strong> · Legitimacy: <strong>{digest.threshold_suggestion.legitimacy_threshold.toFixed(2)}</strong></p>
            {digest.threshold_suggestion.notes.length > 0 && (
              <ul className="mt-3 space-y-2 text-sm text-muted">
                {digest.threshold_suggestion.notes.map((n, i) => <li key={i}>· {n}</li>)}
              </ul>
            )}
          </section>

          <button onClick={() => refetch()} disabled={isFetching} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
            {isFetching ? "Regenerating…" : "Regenerate digest"}
          </button>
        </>
      )}
    </main>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wider text-muted">{label}</div>
      <div className="font-serif text-3xl mt-1">{value}</div>
    </div>
  );
}
```

- [ ] Add a Reflections tile to `frontend/app/(app)/dashboard/page.tsx` — inside the `{hasPersona && (...)}` block. After the `<EmailTile />`, add:

```tsx
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Reflections</h2>
          <p className="text-muted mt-2">What HUNT learned about your hunt.</p>
          <button onClick={() => router.push("/reflections")} className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">Open reflections</button>
        </section>
```

- [ ] Commit:
```
git add frontend/lib/reflections.ts "frontend/app/(app)/reflections/page.tsx" "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): /reflections page + dashboard tile"
```

---

### Task C: Run all tests + tag

- [ ] Full backend suite:
```
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```
Expect ≥ 77 passed (70 prior + 1 aggregator + 3 thresholds + 3 reflect api).

- [ ] Tag:
```
git tag -a sp6-reflection-loop -m "SP-6 complete: reflection digest + threshold suggester"
```

- [ ] Update README — SP-6 ✅, SP-7 ⏳ Next. Commit.

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 77 passed
- [ ] `GET /reflections/stats` returns aggregated stats per user
- [ ] `GET /reflections/thresholds` returns deterministic suggestions
- [ ] `GET /reflections/digest` returns LLM-generated insights + threshold suggestion
- [ ] Frontend `/reflections` page renders headline + insights + stats + suggestion
- [ ] Tag `sp6-reflection-loop` created

## Out of Scope

- Persistent digest archive (just generated on-demand for v1)
- Auto-applying suggested thresholds (user reviews; explicit apply happens in SP-9 settings)
- Pattern semantic memory in Kuzu (deferred to SP-6.5 or never if not needed)
