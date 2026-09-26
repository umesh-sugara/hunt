# HUNT — Autonomous Job Hunting Platform

End-to-end agentic platform that ingests your profile, hunts jobs across reputed portals, applies with tailored resumes, monitors email for interview invites, and coaches you through interview prep.

## Quickstart

```bash
cp .env.example .env
# Fill in MONGODB_URI (required), AUTH_SECRET (required: `python -c "import secrets; print(secrets.token_hex(32))"`),
# and ANTHROPIC_API_KEY (required from SP-2 onwards).

docker compose up --build
```

- Backend: <http://localhost:8005> (FastAPI; OpenAPI docs at `/docs`)
- Frontend: <http://localhost:3000> (Next.js)

## Development

### Run tests

Run the full backend test suite in Docker against your live MongoDB (uses an isolated `hunt_test` database):

```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```

### Smoke test the auth flow

```bash
# Health
curl -i http://localhost:8005/health

# Sign up
curl -i -X POST http://localhost:8005/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"hunter2!"}' \
  -c /tmp/hunt-cookies.txt

# Get current user
curl -i http://localhost:8005/auth/me -b /tmp/hunt-cookies.txt

# Log out
curl -i -X POST http://localhost:8005/auth/logout -b /tmp/hunt-cookies.txt
```

### Why some dependencies are pinned

- `motor<4.0` and `beanie<2.0` — Beanie 2.x requires PyMongo's native `AsyncMongoClient` and is incompatible with Motor. Stay on the 1.x line until both libraries align.
- `pydantic[email]` + `email-validator` — required by Pydantic's `EmailStr` for signup/login validation.

### Project layout

```
backend/         Python 3.11 FastAPI service (Motor + Beanie + bcrypt + PyJWT)
frontend/        Next.js 15 + Tailwind (oklch palette, Spectral serif display)
docs/            Specs and implementation plans (see superpowers/)
data/            Local persistent state (gitignored)
```

See `docs/superpowers/specs/` for the platform design and `docs/superpowers/plans/` for implementation plans.

## Status

| Sub-project | Status | Notes |
|---|---|---|
| **SP-1A** Foundation + Auth | ✅ Tagged `sp1a-foundation-and-auth` | Sign-up, log-in, sessions; 26/26 tests green |
| **SP-1B** Persona Graph + Ingestion | ✅ Tagged `sp1b-persona-graph` | Kuzu graph, LinkedIn / GitHub / resume ingest, onboarding wizard; 36/36 tests green |
| **SP-2** Job Hunter | ✅ Tagged `sp2-job-hunter` | Remotive + URL-paste sources, fastembed match, Gemini legitimacy, ranked shortlist; 48/48 tests green |
| **SP-3** Application Engine | ✅ Tagged `sp3-application-engine` | Tailor (Anthropic) + critic loop + reportlab PDF; per-job Tailor button with verdict + PDF download; 55/55 tests green |
| **SP-4** Email + Status Tracker | ✅ Tagged `sp4-email-status-tracker` | Gmail OAuth + Gemini classifier (invite/rejection/offer/spam/unrelated) + reconciler updates Job.status; `/interviews` page; 64/64 tests green |
| **SP-5** Interview Coach | ✅ Tagged `sp5-interview-coach` | Stratified question bank + structured scorer + post-interview reflection; per-job Coach button; 70/70 tests green |
| **SP-6** Reflection + Adaptive Loop | ✅ Tagged `sp6-reflection-loop` | Outcome aggregator + deterministic threshold suggester + Gemini DEEP weekly digest; `/reflections` API + page; 77/77 tests green |
| **SP-7** Skills Repo Extraction | 📋 Plan written, deferred | Defer until 2nd consumer project exists |
| **SP-8** Frontend MVP polish | 📋 Plan to write, deferred | Cosmetic polish — `huashu-design` treatment |
| **SP-9** Billing + Premium Auth | 🚧 Partial | Google OAuth login + nullable password ✅ · Stripe checkout/paywall ⏸ (hit Anthropic usage limit mid-build) |
| **SP-10** Cockpit | ✅ Tagged `sp10-cockpit` | AgentEvent model + asyncio pub/sub bus; instrumented hunter/tailor/critic/email/coach; `/cockpit/events` history + `/cockpit/stream` SSE; live `/cockpit` page + dashboard tile; 83/83 tests green |
| **SP-11** Corsair MCP layer | 📋 Plan written, deferred | One MCP client, three new integrations: Slack, Calendar, Linear |
| **SP-12** Multi-platform + Tier-routed submit | ✅ Tagged `sp12-multiplatform-submit` | 5 T1 platforms (Naukri/Indeed/Wellfound/Foundit/LinkedIn), tier router, top-50 blacklist, per-platform rate limiter (atomic Mongo), IST-aware active-hours scheduler, dual kill-switch (file + Mongo), banned-phrase style guard, daily orchestrator with humanlike delays, `/submit` UI with rate-limit/kill-switch/blacklist controls. Selectors marked `TODO(SP-12-DOM)` need live verification via `scripts/refresh_cookies.py` before production use. |
| **SP-12.1** Form-fill default + auto-submit opt-in | ✅ Tagged `sp12.1-form-fill-mode` | `SUBMIT_MODE` env switches between `form_fill_only` (default, ToS-safe — fills form, highlights Submit button, stops) and `auto_submit` (opt-in, ToS-violating). RunSummary surfaces `prepared` vs `submitted` counts; orchestrator emits `submit_ready` events in form-fill mode. |
| **SP-13** T2 form-fill + T3 warm-DM | 📋 To plan | Workday / Greenhouse / Lever / Ashby / YC WaaS + linkedin-mcp recruiter extract + DM drafts |

## Consider: calibrated decision models (2026-09-26)
`backend/src/hunt/jobs/legitimacy.py:23` (`score_legitimacy`, public job posts → hosted Jev OK) and `backend/src/hunt/email/classifier.py:57` (`classify`, the inbox = PII → self-hosted LAYA only) are fixed-option decisions.

A suggestion to **evaluate**, not an instruction to switch. Benchmark on a labelled set against the current method (accuracy, ECE, p50 latency, cost/1k, share auto-accepted at the target precision). Data rule: public data → hosted Jev OK; PII → self-hosted LAYA only. Full audit: run `/rlcd` here. Theory + evidence: `D:/ai_os/umesh/operating-brain/wiki/patterns/calibrated-decision-routing.md`.
