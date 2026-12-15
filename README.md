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

## Run on a server (always-on auto-apply)

The repo is private (`umesh-sugara/hunt`). Secrets, cookies, the ledger and generated resumes are
gitignored, so they are copied to the server by hand, never through git.

```bash
git clone https://github.com/umesh-sugara/hunt.git && cd hunt
cp .env.example .env            # then paste the real values from the laptop .env
```

Set these in the server `.env` on top of the usual `MONGODB_URI`, `AUTH_SECRET` and LLM keys:

```bash
DAILY_WORKER_ENABLED=true       # start the background worker
DAILY_CONTINUOUS=true           # a new cycle every DAILY_POLL_SECONDS, not one run a day
DAILY_CYCLE_TIMEOUT_SECONDS=3600  # upper bound per cycle; unfinished work carries to the next cycle
SUBMIT_MODE=auto_submit         # each cycle shortlists the best new jobs and submits them
ATS_AUTO_SUBMIT=true            # Greenhouse/Lever/Ashby: press the final Submit, answer required free text
REVIEW_THRESHOLD=0              # no "approve 10 packets first" ramp per platform
DAILY_PER_SOURCE_LIMIT=2000     # jobs taken per source per run (ATS boards return thousands)
LEVEL_GATE_ENABLED=false        # above-level roles are ranked lower, not held for a person
```

Each cycle: retire any expired cycle, shortlist the top-ranked new jobs, submit them (within the
per-platform caps and active hours), then discover more. A job is attempted at most once. A form that
needs a fact HUNT does not have (phone, ID numbers, an unanswerable question) or shows a CAPTCHA/OTP is
left unsubmitted and recorded as failed/captcha for the blocker list; the cycle moves on.

Copy the logged-in browser state from the laptop (it is not in git): `data/cookies/` (refresh it first with
`backend/scripts/refresh_cookies.py`), `data/resume/` and `data/outreach/screening-answers-umesh.json`.
A new server IP can trigger a login check on LinkedIn or Naukri; those jobs are parked as `pending-*`
for the daily blocker list.

Start it so it restarts on crash and reboot:

```bash
docker compose up -d --build    # restart policy keeps backend + frontend running
docker compose logs -f backend  # watch discovery / submit cycles
```

In the app, Submit -> schedule: enable the daily run, pick sources (Greenhouse, Ashby and Lever boards are
on by default) and raise the prepare limit. Per-platform daily caps (`submit/safety/rate_limiter.py`)
still protect the accounts (LinkedIn Easy Apply 25/day).

## Run from Claude Code cloud (scheduled, data in a Google Sheet)

A scheduled Claude Code cloud session runs one HUNT cycle and shuts down. No laptop, server or hosted database
is needed, and the **Google Sheet is the only saved copy of the data**. `backend/scripts/cloud_cycle.sh` starts a
temporary MongoDB on the cloud machine as a working engine, and `backend/scripts/run_cycle.py --sheet` loads every
Sheet tab into it, runs the cycle, and writes every collection back (one tab per collection, readable columns
first, the full document in `doc`). The temporary database is deleted with the machine. The Sheet holds personal
data: share it only with the service account.

Google access (service account, no weekly re-login):

1. Google Cloud Console: create a project, enable the Google Sheets API, create a service account, download its JSON key.
2. Create a blank Sheet and share it with the service account email as Editor.
3. Cloud environment variables: `GOOGLE_SERVICE_ACCOUNT_JSON` (the key file's contents) and `HUNT_SHEET_ID`.

Other cloud environment settings:

- Environment variables: `HUNT_USER_EMAIL`, `AUTH_SECRET`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`.
- Network: allow `greenhouse.io`, `lever.co`, `ashbyhq.com`, `remotive.com`, `huggingface.co` (embedding
  model download) and `api.anthropic.com`, or use full access. Google APIs and Docker Hub are already allowed.
- Setup: `cd backend && pip install -e .` (Chromium for Playwright is already on the machine).

One-time move of the laptop's existing data into the Sheet (backend stopped, from `backend/`):

```bash
python scripts/cloud_state.py push --email you@example.com   # persona graph + ledger into the database
python scripts/sheet_state.py export                          # every collection into the Sheet
```

Behaviour per cycle:

- Default is fill-only: discover jobs and prepare review packets; nothing is submitted.
- `SUBMIT_MODE=auto_submit` and `ATS_AUTO_SUBMIT=true` submit real applications to Greenhouse, Lever and
  Ashby, within the daily caps. Forms are filled by headless Chromium; these boards need no login or cookies.
- `SUBMIT_DISABLED_PLATFORMS` (cloud default `naukri,foundit,linkedin,indeed,wellfound`) keeps sites that
  need a personal login off: cloud IPs trigger their login checks, and cookies expire.

## Development

### Run tests

Run database-backed tests only against a fresh disposable database whose name ends in `_test`. The test fixture **drops that database before and after each test**. Generate a unique name and verify it does not already exist; never point tests at production or a shared test database. Run from `backend/` so fixture paths resolve correctly.

```bash
# Replace the example with a freshly generated, absence-checked UUID name.
docker compose run --rm -e MONGODB_DB_NAME=hunt_REPLACE_WITH_VERIFIED_UNUSED_UUID_test backend pytest -v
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

### Current operational evidence — 2026-10-01

This checkout includes the platform code and personal job-search material. The tagged milestones and test totals below are historical build evidence; they do not prove today's complete live workflow.

- Configured Mongo was reachable during the October 1 read-only audit. Inventory snapshot: 62 jobs, 4 tailored artifacts, 0 application records, 0 packet reviews, 0 connected email accounts and 0 daily runs.
- Manual September ledger records 12 submitted applications, 8 messages and 3 invites. None of the 12 submitted identifiers exactly matches the saved job external IDs/URLs; reconciliation remains pending. Preserve historical evidence and prevent duplicate applications.
- The personal job-hunt Gmail account is absent in the configured backend. Existing persona/cookies belong to another backend identity; owner confirmation is pending before reassignment. LinkedIn/Indeed auth cookies are present and unexpired; Naukri auth is expired. Live account/login state is unverified.
- Google access (2026-10-04): a read-only token for the personal Gmail (`credentials/gmail-token-personal.json`, gitignored) holds `gmail.readonly`, `drive.readonly`, `documents.readonly`, `spreadsheets.readonly` and `presentations.readonly`. It was verified with Gmail `getProfile` = umeshratansinghsugara@gmail.com. The backend's own `/email/connect` flow still requests `gmail.readonly` only and has not been run against it. The OAuth app is in Testing mode, so the refresh token expires after 7 days.
- Exact packet review/PDF identity, duplicate admission, bounded browser handoff, explicit shortlist and daily preparation scheduling/recovery have targeted checks. Final scheduler checks: 30 pure tests and 3 isolated Mongo tests passed; provider paths were mocked. The isolated browser previously proved an idle worker was running, not personal daily execution.
- Greenhouse, Lever, Ashby and Workday adapters have controlled Chromium tests, anonymous sessions and mandatory human final submission. Workday wizard acceptance passed 40 targeted checks; the latest complete platform regression passed 127 with 12 skips. Real authenticated employer layouts, uploads and confirmations remain unverified. Current daily worker prepares review packets; the personal discover → shortlist → tailor → review → apply → track loop is not proven operational.

Remaining before the personal workflow can be called operational:

| Requirement | Current evidence / next required proof |
|---|---|
| Personal identity and portal sessions | Confirm the existing backend profile owner; verify portal login identities and refresh expired Naukri auth. |
| Target-company policy | OpenAI, Google and Microsoft are blocked before preparation by the global blacklist. User policy decision pending; blocks remain. |
| Daily end-to-end run | One continuous isolated API/Mongo/Chromium flow passed: discovery → explicit shortlist → tailoring/review → exact PDF upload → human fixture submission → linked receipt/replay. External transports/model outputs mocked. Real personal daily execution remains unproven; current worker prepares review packets. |
| Hosted ATS / Workday | Latest platform regression: 127 passed, 12 skips. Workday controlled wizard, exact PDF, history/date mapping, human checkpoints and adversarial navigation passed; authenticated live compatibility and employer confirmation remain pending. |
| Gmail tracking | Ambiguous replies stay unlinked; unsubmitted jobs excluded and conditional status updates verified. Application receipts now require explicit posting evidence and preserve job status without creating interviews: 35 pure checks and one isolated Mongo eight-message/replay case passed. Model classification quality and real Gmail sync remain unverified. |
| Interview preparation | Six coaching checks passed with mocked LLMs. Isolated browser verified the linked interview opens its coach page and an unlinked interview has no coach link. Real question quality and full coaching session remain pending. |
| History and follow-ups | Reconcile twelve manual submissions with backend records; preserve provenance and resume caveats. Follow-up draft exists but replies and sends require review. |
| Profile and repository | LinkedIn draft matches v18 metrics; published profiles remain unverified. Preserve/review dirty changes before a scoped commit. |
| Full regression | Corrected pre-receipt/pre-continuous-E2E baseline finished: 467 passed, 12 skipped. Later receipt checks: 35 passed; isolated receipt sync and continuous API/Mongo/Chromium workflow each passed. Latest platform regression including Workday: 127 passed, 12 skipped. This is not a latest-worktree whole-suite claim. |
| Progress heartbeat | Existing tracker reconnected to this current HUNT chat after its old target could not be read. ACTIVE configuration and target were read back; actual scheduled wake delivery remains unverified. |
| Later scope | Portfolio evaluation project, billing, UI polish and Slack/Calendar/Linear integrations remain. |

Detailed commands, limitations and historical caveats: [progress evidence](docs/superpowers/apply-progress-2026-05-31.md). Outbound actions retain the platform/batch approval rules in `CLAUDE.md`.

### Historical milestones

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
| **SP-13** T2 form-fill + T3 warm-DM | Partial | Greenhouse / Lever / Ashby adapters under controlled verification; Workday / YC WaaS and live employer flows pending; concise DM drafts prepared |

## Consider: calibrated decision models (2026-09-26)
`backend/src/hunt/jobs/legitimacy.py:23` (`score_legitimacy`, public job posts → hosted Jev OK) and `backend/src/hunt/email/classifier.py:57` (`classify`, the inbox = PII → self-hosted LAYA only) are fixed-option decisions.

A suggestion to **evaluate**, not an instruction to switch. Benchmark on a labelled set against the current method (accuracy, ECE, p50 latency, cost/1k, share auto-accepted at the target precision). Data rule: public data → hosted Jev OK; PII → self-hosted LAYA only. Full audit: run `/rlcd` here. Theory + evidence: `D:/ai_os/umesh/operating-brain/wiki/patterns/calibrated-decision-routing.md`.
