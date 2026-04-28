# SP-11 — Corsair MCP Integration Layer

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Add a generic MCP client layer to HUNT that connects to **Corsair** (open-source MCP server bundling 100+ integrations: Slack, Google Calendar, Linear, Notion, etc.). After this sub-project, HUNT agents can call any Corsair-supported tool through one Python interface, and the first three high-value integrations are wired: **Slack notifications, Google Calendar sync, Linear ticket creation**. Existing Gmail (SP-4) and GitHub (SP-1B) integrations are NOT touched — Corsair is for *new* capabilities only.

**Architecture:**
- Corsair MCP server runs as its own container in `docker-compose.yml`, exposing port 3939 internally
- HUNT backend gains `hunt/mcp/corsair_client.py` — async wrapper around the Anthropic Python SDK's MCP client (or the official `mcp` package if simpler)
- Three new emitters in HUNT subscribe to `event_bus` and call Corsair tools when relevant events fire:
  - `interview_detected` → calendar.create_event + slack.send_message (configurable per user)
  - `tailor_completed` (verdict=pass) → linear.create_issue (optional, for tracking)
- Per-user enablement via `User.integrations` dict (e.g., `{"slack": {"enabled": true, "channel": "#jobs"}}`)
- New `/integrations` API endpoints + frontend settings page

**Tech Stack:** Anthropic SDK MCP client (or `mcp` Python package), Corsair MCP server (Docker image), existing Beanie/FastAPI/Next.js stack.

---

## File Structure

**New backend:**
- `backend/src/hunt/mcp/__init__.py`
- `backend/src/hunt/mcp/corsair_client.py` — async client + retry/timeout
- `backend/src/hunt/mcp/integrations.py` — `User.integrations` schema + helpers
- `backend/src/hunt/mcp/emitters.py` — event_bus subscribers that call Corsair on relevant events
- `backend/src/hunt/mcp/router.py` — `/integrations` REST API
- `backend/tests/test_mcp_client.py`
- `backend/tests/test_mcp_emitters.py`

**Backend modified:**
- `backend/pyproject.toml` — add `mcp>=1.0` (Python MCP client)
- `backend/src/hunt/auth/models.py` — add `integrations: dict = {}` to `User`
- `backend/src/hunt/main.py` — start emitters as a lifespan task, include `/integrations` router
- `backend/src/hunt/cockpit/bus.py` — extend `subscribe()` so the emitter task can listen across users (or use a fan-out pattern)
- `docker-compose.yml` — add `corsair-mcp` service

**New frontend:**
- `frontend/lib/integrations.ts`
- `frontend/app/(app)/integrations/page.tsx` — settings page (enable/disable each integration, paste API keys / channel IDs)

**Frontend modified:**
- `frontend/app/(app)/dashboard/page.tsx` — Integrations tile

---

## Pre-requisite: One-time Corsair setup

1. Create Corsair account → https://corsair.dev (or self-host the OSS server from https://github.com/corsairdev/corsair)
2. For each integration the user wants:
   - **Slack:** create a Slack app, install to workspace, copy bot token
   - **Google Calendar:** reuse the same Google OAuth client we already configured for Gmail (SP-4) — just add scope `https://www.googleapis.com/auth/calendar.events`
   - **Linear:** create personal API key in Linear settings
3. Configure these in Corsair's setup UI (or pass via env vars)
4. Corsair returns **one MCP endpoint URL + auth token** to HUNT

`.env` additions:
```
CORSAIR_MCP_URL="http://corsair-mcp:3939"
CORSAIR_AUTH_TOKEN=""
```

---

## Phase A — MCP client + integration schema

### Task A1: Corsair container + dependency

**Files:** `backend/pyproject.toml`, `docker-compose.yml`, `.env.example`

- [ ] Add to `pyproject.toml` deps:
  ```
  "mcp>=1.0",
  ```
- [ ] In `docker-compose.yml`, add a new service:
  ```yaml
    corsair-mcp:
      image: ghcr.io/corsairdev/corsair-mcp:latest
      env_file: .env
      environment:
        CORSAIR_AUTH_TOKEN: ${CORSAIR_AUTH_TOKEN}
      expose: ["3939"]
      restart: unless-stopped
  ```
  Add `corsair-mcp` to backend's `depends_on`.
- [ ] `.env.example` — append a `# ── Corsair MCP ──` section with `CORSAIR_MCP_URL` + `CORSAIR_AUTH_TOKEN`.
- [ ] Rebuild: `docker compose build backend && docker compose pull corsair-mcp`
- [ ] Commit:
```
git add backend/pyproject.toml docker-compose.yml .env.example
git commit -m "chore(deps): add mcp client; add Corsair MCP container"
```

---

### Task A2: Async Corsair client — TDD

**Files:** `backend/src/hunt/mcp/__init__.py`, `mcp/corsair_client.py`, `tests/test_mcp_client.py`

- [ ] Write `__init__.py`: `"""MCP integration layer (Corsair)."""`

- [ ] Write failing test (mocks the underlying MCP transport):

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("CORSAIR_MCP_URL", "http://localhost:3939")
os.environ.setdefault("CORSAIR_AUTH_TOKEN", "fake-token")

from hunt.mcp.corsair_client import CorsairClient


@pytest.mark.asyncio
async def test_call_tool_returns_result():
    client = CorsairClient()
    fake_response = {"ok": True, "data": {"channel": "C123", "ts": "1234.5678"}}
    with patch.object(client, "_request", new=AsyncMock(return_value=fake_response)):
        result = await client.call_tool(
            "slack.send_message",
            {"channel": "#jobs", "text": "Interview detected"},
        )
    assert result["ok"] is True


@pytest.mark.asyncio
async def test_call_tool_raises_on_error():
    client = CorsairClient()
    with patch.object(client, "_request", new=AsyncMock(side_effect=RuntimeError("503"))):
        with pytest.raises(RuntimeError):
            await client.call_tool("slack.send_message", {})
```

- [ ] Run failing.

- [ ] Implement `corsair_client.py`:

```python
from __future__ import annotations

import asyncio
from typing import Any

import httpx

from hunt.config import get_settings
from hunt.logging import log


class CorsairClient:
    """Thin async wrapper around the Corsair MCP server.

    Uses HTTP+JSON instead of stdio MCP for simplicity of the docker-compose
    deployment. If Corsair adds a stricter MCP-only mode, swap _request for
    the official `mcp` package's stdio client.
    """

    def __init__(self, *, timeout: float = 30.0) -> None:
        s = get_settings()
        self.base_url = s.corsair_mcp_url
        self.token = s.corsair_auth_token
        self.timeout = timeout

    async def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        body = {"name": name, "arguments": args}
        return await self._request("POST", "/v1/tools/call", json=body)

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._request("GET", "/v1/tools")
        return result.get("tools", [])

    async def _request(self, method: str, path: str, *, json: dict | None = None) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            for attempt in range(3):
                try:
                    r = await client.request(method, path, headers=headers, json=json)
                    r.raise_for_status()
                    return r.json()
                except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                    if attempt == 2:
                        log.error("corsair_call_failed", path=path, error=str(exc))
                        raise
                    await asyncio.sleep(0.5 * (2 ** attempt))
        raise RuntimeError("unreachable")


_client: CorsairClient | None = None


def get_corsair() -> CorsairClient:
    global _client
    if _client is None:
        _client = CorsairClient()
    return _client
```

- [ ] Add to `config.py`:
  ```python
      corsair_mcp_url: str = Field("http://corsair-mcp:3939", alias="CORSAIR_MCP_URL")
      corsair_auth_token: str = Field("", alias="CORSAIR_AUTH_TOKEN")
  ```

- [ ] Run, expect 2 passed.

- [ ] Commit:
```
git add backend/src/hunt/mcp/__init__.py backend/src/hunt/mcp/corsair_client.py backend/src/hunt/config.py backend/tests/test_mcp_client.py
git commit -m "feat(mcp): async Corsair client with retry"
```

---

### Task A3: Per-user integrations schema

**Files:** modify `backend/src/hunt/auth/models.py`, new `backend/src/hunt/mcp/integrations.py`

- [ ] In `auth/models.py`, add to `User`:
  ```python
      integrations: dict[str, dict] = Field(default_factory=dict)
      # Shape:
      # {
      #   "slack": {"enabled": True, "channel": "#jobs"},
      #   "calendar": {"enabled": True, "calendar_id": "primary"},
      #   "linear": {"enabled": False, "team_id": "ENG"},
      # }
  ```

- [ ] Write `integrations.py` (helpers + schemas):

```python
from __future__ import annotations

from pydantic import BaseModel, Field


class SlackConfig(BaseModel):
    enabled: bool = False
    channel: str | None = None  # e.g. "#jobs" or user DM ID


class CalendarConfig(BaseModel):
    enabled: bool = False
    calendar_id: str = "primary"


class LinearConfig(BaseModel):
    enabled: bool = False
    team_id: str | None = None


class IntegrationsConfig(BaseModel):
    slack: SlackConfig = Field(default_factory=SlackConfig)
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    linear: LinearConfig = Field(default_factory=LinearConfig)


def parse(raw: dict) -> IntegrationsConfig:
    return IntegrationsConfig(**raw)


def is_enabled(raw: dict, key: str) -> bool:
    return bool(raw.get(key, {}).get("enabled"))
```

- [ ] Commit:
```
git add backend/src/hunt/auth/models.py backend/src/hunt/mcp/integrations.py
git commit -m "feat(mcp): per-user integrations config schema"
```

---

## Phase B — Emitters + API + Frontend

### Task B1: Event-driven emitters

**Files:** `backend/src/hunt/mcp/emitters.py`, modify `main.py`

- [ ] Write `emitters.py`:

```python
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from beanie import PydanticObjectId

from hunt.auth.models import User
from hunt.cockpit.bus import event_bus
from hunt.cockpit.models import AgentEvent
from hunt.logging import log
from hunt.mcp.corsair_client import get_corsair
from hunt.mcp.integrations import is_enabled


async def _on_interview_detected(evt: AgentEvent) -> None:
    user = await User.get(PydanticObjectId(evt.user_id))
    if user is None:
        return
    payload = evt.payload or {}
    company = payload.get("company", "Unknown company")
    when = payload.get("scheduled_at")
    text = f"📅 Interview: {company}" + (f" · {when}" if when else "")

    if is_enabled(user.integrations, "slack"):
        channel = user.integrations["slack"].get("channel")
        if channel:
            try:
                await get_corsair().call_tool(
                    "slack.send_message", {"channel": channel, "text": text},
                )
            except Exception as exc:
                log.warning("slack_emit_failed", error=str(exc))

    if is_enabled(user.integrations, "calendar"):
        try:
            await get_corsair().call_tool(
                "calendar.create_event",
                {
                    "calendar_id": user.integrations["calendar"].get("calendar_id", "primary"),
                    "summary": f"Interview: {company}",
                    "start": when,  # ISO string from the email classifier
                    "duration_minutes": 60,
                },
            )
        except Exception as exc:
            log.warning("calendar_emit_failed", error=str(exc))


async def _on_tailor_completed(evt: AgentEvent) -> None:
    payload = evt.payload or {}
    if payload.get("verdict") != "pass":
        return  # Only ticket good tailors

    user = await User.get(PydanticObjectId(evt.user_id))
    if user is None or not is_enabled(user.integrations, "linear"):
        return

    team = user.integrations["linear"].get("team_id")
    if not team:
        return

    try:
        await get_corsair().call_tool(
            "linear.create_issue",
            {
                "team_id": team,
                "title": evt.summary,
                "description": f"Job: {payload.get('job_id')}\nVerdict: {payload.get('verdict')}",
            },
        )
    except Exception as exc:
        log.warning("linear_emit_failed", error=str(exc))


_HANDLERS: dict[str, callable] = {
    "interview_detected": _on_interview_detected,
    "tailor_completed": _on_tailor_completed,
}


async def run_emitter_loop() -> None:
    """Long-running task: subscribe to all users' events and dispatch to handlers."""
    # Simplified: scan event_bus subscribers globally. The current EventBus is per-user,
    # so we subscribe to a special wildcard "_" user_id that emit() also broadcasts to.
    # NOTE: requires extending EventBus.emit() to also push to "_" subscribers.
    async for evt in event_bus.subscribe("_"):
        handler = _HANDLERS.get(evt.kind)
        if handler:
            try:
                await handler(evt)
            except Exception as exc:
                log.warning("emitter_handler_failed", kind=evt.kind, error=str(exc))
```

- [ ] In `cockpit/bus.py`, extend `emit()` to also push to the `"_"` global subscriber set (one-line addition after the per-user fan-out):
  ```python
          for q in list(self._subscribers.get("_", set())):
              try:
                  q.put_nowait(evt)
              except asyncio.QueueFull:
                  pass
  ```

- [ ] In `main.py` lifespan, start the emitter task:
  ```python
      from hunt.mcp.emitters import run_emitter_loop
      emitter_task = asyncio.create_task(run_emitter_loop())
      try:
          yield
      finally:
          emitter_task.cancel()
  ```

- [ ] Commit:
```
git add backend/src/hunt/mcp/emitters.py backend/src/hunt/cockpit/bus.py backend/src/hunt/main.py
git commit -m "feat(mcp): event_bus emitters dispatch to Corsair on interview/tailor"
```

---

### Task B2: `/integrations` REST API

**Files:** `backend/src/hunt/mcp/router.py`, modify `main.py`

- [ ] Write `router.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.mcp.integrations import IntegrationsConfig


router = APIRouter()


@router.get("", response_model=IntegrationsConfig)
async def get_integrations(user: User = Depends(get_current_user)) -> IntegrationsConfig:
    return IntegrationsConfig(**user.integrations)


@router.put("", response_model=IntegrationsConfig)
async def set_integrations(
    cfg: IntegrationsConfig,
    user: User = Depends(get_current_user),
) -> IntegrationsConfig:
    user.integrations = cfg.model_dump()
    await user.save()
    return cfg
```

- [ ] Modify `main.py`:
  ```python
      from hunt.mcp.router import router as integrations_router
      app.include_router(integrations_router, prefix="/integrations", tags=["integrations"])
  ```
- [ ] Commit:
```
git add backend/src/hunt/mcp/router.py backend/src/hunt/main.py
git commit -m "feat(mcp): /integrations API to read/write per-user config"
```

---

### Task B3: Emitter test (mocked Corsair)

**Files:** `backend/tests/test_mcp_emitters.py`

- [ ] Write test:

```python
import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")
os.environ.setdefault("CORSAIR_MCP_URL", "http://fake")
os.environ.setdefault("CORSAIR_AUTH_TOKEN", "fake")


@pytest.mark.asyncio
async def test_slack_emitter_sends_when_enabled(client):
    await client.post("/auth/signup", json={"email": "i@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()

    # Enable Slack via the API
    await client.put("/integrations", json={
        "slack": {"enabled": True, "channel": "#jobs"},
        "calendar": {"enabled": False},
        "linear": {"enabled": False},
    })

    from beanie import PydanticObjectId
    from hunt.auth.models import User
    from hunt.cockpit.models import AgentEvent
    from hunt.mcp.emitters import _on_interview_detected

    evt = AgentEvent(
        user_id=me["id"], kind="interview_detected", agent="email",
        summary="Interview at Acme", payload={"company": "Acme", "scheduled_at": "2026-05-05T15:00:00Z"},
    )

    fake_call = AsyncMock(return_value={"ok": True})
    with patch("hunt.mcp.emitters.get_corsair") as fake_get:
        fake_get.return_value.call_tool = fake_call
        await _on_interview_detected(evt)

    assert fake_call.called
    args = fake_call.call_args.args
    assert args[0] == "slack.send_message"
    assert "Acme" in args[1]["text"]


@pytest.mark.asyncio
async def test_emitter_silent_when_integration_disabled(client):
    await client.post("/auth/signup", json={"email": "j@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    # Default integrations dict is empty → all disabled

    from hunt.cockpit.models import AgentEvent
    from hunt.mcp.emitters import _on_interview_detected

    evt = AgentEvent(
        user_id=me["id"], kind="interview_detected", agent="email",
        summary="x", payload={"company": "Acme"},
    )

    fake_call = AsyncMock()
    with patch("hunt.mcp.emitters.get_corsair") as fake_get:
        fake_get.return_value.call_tool = fake_call
        await _on_interview_detected(evt)

    assert not fake_call.called
```

- [ ] Run, expect 2 passed.

- [ ] Commit:
```
git add backend/tests/test_mcp_emitters.py
git commit -m "test(mcp): emitter dispatch + disabled-integration silence"
```

---

### Task B4: Frontend integrations page

**Files:** `frontend/lib/integrations.ts`, `frontend/app/(app)/integrations/page.tsx`, modify `dashboard/page.tsx`

- [ ] Write `integrations.ts`:

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type IntegrationsConfig = {
  slack: { enabled: boolean; channel?: string | null };
  calendar: { enabled: boolean; calendar_id?: string };
  linear: { enabled: boolean; team_id?: string | null };
};

export function useIntegrations() {
  return useQuery<IntegrationsConfig>({
    queryKey: ["integrations"],
    queryFn: () => api<IntegrationsConfig>("/integrations"),
  });
}

export function useSaveIntegrations() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (cfg: IntegrationsConfig) =>
      api<IntegrationsConfig>("/integrations", { method: "PUT", body: JSON.stringify(cfg) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["integrations"] }),
  });
}
```

- [ ] Write `frontend/app/(app)/integrations/page.tsx`:

```tsx
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useMe } from "../../../lib/auth";
import { useIntegrations, useSaveIntegrations, type IntegrationsConfig } from "../../../lib/integrations";

const DEFAULT: IntegrationsConfig = {
  slack: { enabled: false, channel: "" },
  calendar: { enabled: false, calendar_id: "primary" },
  linear: { enabled: false, team_id: "" },
};

export default function IntegrationsPage() {
  const { data: user, isLoading } = useMe();
  const { data: cfg } = useIntegrations();
  const save = useSaveIntegrations();
  const router = useRouter();
  const [draft, setDraft] = useState<IntegrationsConfig>(DEFAULT);

  useEffect(() => { if (cfg) setDraft(cfg); }, [cfg]);
  useEffect(() => { if (!isLoading && !user) router.replace("/auth"); }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Integrations</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>
      <p className="text-muted">Pipe agent events to your tools. Powered by Corsair MCP.</p>

      <Section
        title="Slack"
        description="Send a message when an interview is detected."
        enabled={draft.slack.enabled}
        onToggle={(b) => setDraft({ ...draft, slack: { ...draft.slack, enabled: b } })}
      >
        <Field label="Channel">
          <input value={draft.slack.channel ?? ""} onChange={(e) => setDraft({ ...draft, slack: { ...draft.slack, channel: e.target.value } })}
                 placeholder="#jobs or U123456" className="border-b border-rule bg-transparent py-1 w-full" />
        </Field>
      </Section>

      <Section
        title="Google Calendar"
        description="Auto-create calendar event when an interview is scheduled."
        enabled={draft.calendar.enabled}
        onToggle={(b) => setDraft({ ...draft, calendar: { ...draft.calendar, enabled: b } })}
      >
        <Field label="Calendar ID">
          <input value={draft.calendar.calendar_id ?? "primary"} onChange={(e) => setDraft({ ...draft, calendar: { ...draft.calendar, calendar_id: e.target.value } })}
                 className="border-b border-rule bg-transparent py-1 w-full" />
        </Field>
      </Section>

      <Section
        title="Linear"
        description="Create a ticket for each tailored application that passes the critic."
        enabled={draft.linear.enabled}
        onToggle={(b) => setDraft({ ...draft, linear: { ...draft.linear, enabled: b } })}
      >
        <Field label="Team ID">
          <input value={draft.linear.team_id ?? ""} onChange={(e) => setDraft({ ...draft, linear: { ...draft.linear, team_id: e.target.value } })}
                 placeholder="ENG" className="border-b border-rule bg-transparent py-1 w-full" />
        </Field>
      </Section>

      <button onClick={() => save.mutate(draft)} disabled={save.isPending}
              className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
        {save.isPending ? "Saving…" : "Save"}
      </button>
    </main>
  );
}

function Section({ title, description, enabled, onToggle, children }: {
  title: string; description: string; enabled: boolean;
  onToggle: (b: boolean) => void; children: React.ReactNode;
}) {
  return (
    <section className="border border-rule p-6 space-y-3">
      <div className="flex items-baseline justify-between">
        <h2 className="font-serif text-2xl">{title}</h2>
        <label className="text-sm">
          <input type="checkbox" checked={enabled} onChange={(e) => onToggle(e.target.checked)} className="mr-2" />
          Enabled
        </label>
      </div>
      <p className="text-muted text-sm">{description}</p>
      {enabled && <div className="pt-2 space-y-3">{children}</div>}
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="text-xs uppercase tracking-wider text-muted">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  );
}
```

- [ ] In `dashboard/page.tsx`, add an Integrations tile inside `{hasPersona && (...)}` after the Cockpit tile:

```tsx
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Integrations</h2>
          <p className="text-muted mt-2">Pipe events to Slack, Calendar, Linear via Corsair.</p>
          <button onClick={() => router.push("/integrations")} className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">Configure</button>
        </section>
```

- [ ] Commit:
```
git add frontend/lib/integrations.ts "frontend/app/(app)/integrations/page.tsx" "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): /integrations settings + dashboard tile"
```

---

### Task B5: Run all tests + tag

- [ ] Full suite expected ≥ 87 passed (83 prior + 2 mcp client + 2 mcp emitter).
- [ ] Tag:
  ```
  git tag -a sp11-corsair-mcp -m "SP-11 complete: Corsair MCP integration layer"
  ```
- [ ] README — SP-11 ✅, only SP-7 + SP-8 + SP-9-finish deferred. Commit.

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 87 passed
- [ ] `corsair-mcp` container starts cleanly via `docker compose up`
- [ ] `GET /integrations` and `PUT /integrations` round-trip a per-user config
- [ ] When `interview_detected` event fires, the Slack emitter calls Corsair (verified live with a test Slack workspace)
- [ ] When `tailor_completed` (verdict=pass) fires and Linear is enabled, a Linear ticket is created (verified live)
- [ ] Frontend `/integrations` page allows toggling each integration

## Out of Scope

- Auth flows for each individual integration (Corsair handles them)
- Two-way sync (e.g., closing a Linear ticket when status changes) — one-way write only for v1
- Webhook receivers FROM external tools (one-way HUNT → external for v1)
- More than 3 integrations — Slack, Calendar, Linear cover the highest-value cases

---

## When to execute

Pre-requisites:
1. Anthropic API usage limit must be reset (current blocker)
2. Stand up a Corsair instance (cloud signup or self-host docker-compose)
3. Set up Slack app + Calendar scope + Linear key in Corsair

Once those are in place, this plan is ~3 hours of subagent dispatches.
