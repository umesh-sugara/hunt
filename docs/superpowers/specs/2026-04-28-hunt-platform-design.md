# HUNT — Autonomous Job Hunting Platform — Design Spec

**Date:** 2026-04-28
**Status:** Pending user review
**Owner:** pathlynksofficial@gmail.com

---

## Context

The user wants an end-to-end agentic platform that runs the full job-hunting lifecycle autonomously: ingest the user's profile (LinkedIn, GitHub, resume), discover relevant jobs across reputed portals, critically vet each opening, tailor a resume per JD, auto-apply, monitor email for interview invitations, coach the user through interview prep, and learn from every outcome to improve over time. Built on **Python + LangGraph**, using **MCP** for all external integrations, with a **template-agent pattern** so all five agent roles share one base class. Designed to run locally first, but Docker-containerized so cloud deployment (Ubuntu/Windows server) is config-only later.

A separate, project-agnostic `skills` repository holds all reusable skills, prompts, and agent configs — so future projects can install it as a Claude Code plugin and/or pip package.

---

## Core Decisions Locked In

| Decision | Choice | Rationale |
|---|---|---|
| Language / runtime | Python + LangGraph | Most mature SDK, best AI ecosystem, Playwright Python, MCP support |
| Architecture | LangGraph multi-agent supervisor | Native LangGraph pattern; isolated, testable, parallelizable agents |
| Agent style | Single `BaseWorkerAgent` template, configured per role | Add capabilities via config not new classes |
| External integrations | All via MCP servers | Pluggable; new portal = new MCP server |
| Apply mode | Fully autonomous | User reviews outcomes async, not approvals |
| Role detection | AI-driven from persona graph | Discovers hybrid/cross-domain roles |
| Portal selection | AI-curated whitelist (LinkedIn, Naukri, Wellfound, Indeed, Glassdoor, company career pages) + legitimacy scorer | User does not pre-select; agent never touches unknown sites |
| Storage | Kuzu (graph, per-user local file) + MongoDB (everything else, hosted) | User has hosted MongoDB; works for multi-tenancy from day 1 |
| Auth (v1) | Email + password via Better-Auth, bcrypt, httpOnly session cookies | Simple now; upgrade path to OAuth/magic link without rewrite |
| Hosting | Local first, Docker-containerized day one | Same image deploys to any server later |
| Skills library | Standalone `skills` repo, semver-versioned, project-agnostic name | Reusable across all future projects |

---

## Section 1 — Overall Architecture

```
┌─────────────────────────────────────────────────────────┐
│                  HUNT Platform                          │
│                                                         │
│   ┌─────────────┐     ┌──────────────────────────────┐  │
│   │  FastAPI    │────▶│    LangGraph Supervisor      │  │
│   │  (REST API) │     │    (Orchestrator Agent)      │  │
│   └─────────────┘     └──────────┬───────────────────┘  │
│                                  │ spawns/routes        │
│              ┌───────────────────┼───────────────────┐  │
│              ▼                   ▼                   ▼  │
│   ┌──────────────────┐  ┌──────────────┐  ┌─────────────┐│
│   │  BaseWorkerAgent │  │BaseWorkerAgent│  │BaseWorkerAgent│
│   │  role=persona    │  │ role=hunter  │  │ role=apply  ││
│   └────────┬─────────┘  └──────┬───────┘  └──────┬──────┘│
│            │                   │                  │      │
│   ┌────────▼───────────────────▼──────────────────▼────┐ │
│   │              MCP Tool Layer                        │ │
│   │  linkedin-mcp │ github-mcp │ gmail-mcp │ playwright│ │
│   └────────────────────────────────────────────────────┘ │
│                                                         │
│   ┌─────────────────────────────────────────────────┐   │
│   │  Kuzu (persona graph) + MongoDB (jobs/emails)    │   │
│   └─────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

Five agent roles, all instances of `BaseWorkerAgent`:
- **PersonaAgent** — ingest LinkedIn/GitHub/resume, build persona graph
- **HunterAgent** — discover jobs across whitelisted portals, score legitimacy + fit
- **ApplicationAgent** — tailor resume per JD, fill + submit via Playwright
- **EmailAgent** — monitor inbox, classify, route interview invites
- **CoachAgent** — interview prep, mock interviews, post-interview reflection

Plus two cross-cutting agents:
- **CriticAgent** — adversarial reviewer, gates every irreversible action
- **ReflectionAgent** — observes all traces, distills lessons, updates thresholds and skills

---

## Section 2 — Skills Library Architecture

A separate, generically-named `skills` repo published independently. HUNT references it as a versioned dependency.

```
skills/                           ← standalone repo, project-agnostic
├── skills/                       ← Claude Code .md skill files
│   ├── persona-builder.md
│   ├── job-legitimacy-scorer.md
│   ├── resume-tailor.md
│   ├── interview-coach.md
│   └── ...
├── agents/                       ← Python agent role configs
│   ├── base_worker.py            ← BaseWorkerAgent class
│   ├── persona_config.py
│   ├── hunter_config.py
│   ├── application_config.py
│   ├── email_config.py
│   ├── coach_config.py
│   ├── critic_config.py
│   └── reflection_config.py
├── prompts/                      ← Jinja2 prompt templates
│   ├── resume_tailor.j2
│   ├── cover_letter.j2
│   └── ...
├── VERSION                       ← semver
└── plugin.json                   ← Claude Code plugin manifest
```

Consumers:
- HUNT installs as Claude Code plugin: `claude plugins install github:user/skills@1.0.0`
- HUNT imports as Python package: `from skills.agents import HunterConfig`
- Future projects do the same — zero project-specific naming

Versioning contract: semver. Major bump for breaking prompt or config changes. HUNT pins to a specific version.

---

## Section 3 — Persona Graph Schema (Kuzu)

```
PersonaNode
├── Identity: name, email, location, timezone, contact
├── Experience[] → {title, company, duration, achievements[], tech_stack[]}
├── Skills[] → {name, level, years, source}            ← inferred, not self-reported
├── Projects[] → {name, repo_url, description, tech[], impact}
├── Education[] → {degree, institution, year}
├── Extracurriculars[] → {activity, role, year_range}  ← surfaceable for soft-skill JDs
├── Certifications[] → {name, issuer, year}
├── Publications[] → {title, venue, year}
├── Preferences → {remote_priority, min_package, locations[], avoid_companies[],
│                  preferred_company_size, target_industries[]}
└── JobHistory[] → {applied_to, outcome, feedback, dates}  ← grows over time

Relationships (graph edges):
  (Skill)-[USED_IN]->(Project)
  (Skill)-[DEMONSTRATED_AT]->(Experience)
  (Experience)-[OVERLAPS_WITH]->(JobRequirement)   ← live, populated by HunterAgent
  (PersonaNode)-[APPLIED_TO]->(JobPosting)
  (JobPosting)-[REQUIRED_SKILL]->(Skill)
  (Pattern)-[LEADS_TO]->(Outcome)                  ← semantic memory edges
```

**Storage layout:**

| Store | What lives there | Hosting |
|---|---|---|
| **Kuzu** (`data/persona/{user_id}.db`) | Persona graph per user — skills, experience, projects, semantic memory edges | Local file (per-user, file-isolated) |
| **MongoDB** (hosted) | Users, sessions, jobs, applications, emails, interviews, outcomes, audit logs, learning records, reflections | User's existing hosted MongoDB Atlas / cluster |

**Cloud migration path:** Kuzu → Neo4j AuraDB (connection string swap, Cypher unchanged). MongoDB stays MongoDB.

---

## Section 4 — Agent Workflow & State Machine

```
Supervisor
    │
    ├──[onboarding]──▶ PersonaAgent
    │                      ├── ingest LinkedIn (linkedin-mcp)
    │                      ├── ingest GitHub (github-mcp)
    │                      ├── parse resume
    │                      └── build Kuzu persona graph
    │
    ├──[hunt loop, scheduled]──▶ HunterAgent
    │                      ├── query portals (playwright-mcp + portal MCPs)
    │                      ├── legitimacy score each listing
    │                      ├── match against persona graph
    │                      ├── rank by: package > remote > fit%
    │                      └── write shortlist → MongoDB
    │
    ├──[apply loop, after hunt]──▶ ApplicationAgent
    │                      ├── read shortlist
    │                      ├── FOR EACH JOB:
    │                      │     ├── tailor resume per JD (unique per application)
    │                      │     ├── tailor cover letter per JD
    │                      │     ├── archive both to data/resumes/{job_id}.pdf
    │                      │     ├── CriticAgent gate (semantic review)
    │                      │     └── fill + submit form (playwright-mcp)
    │                      └── log outcome → MongoDB
    │
    ├──[always-on]──▶ EmailAgent
    │                      ├── poll inbox every 120 min (gmail-mcp)
    │                      ├── classify: invite / rejection / offer / spam
    │                      └── route accordingly
    │
    └──[on interview invite]──▶ CoachAgent
                           ├── prep mode → question bank
                           ├── mock interview mode (interactive)
                           └── post-interview reflection mode
```

Shared LangGraph state:
```python
class HuntState(TypedDict):
    persona_graph_ready: bool
    active_job_shortlist: list[JobPosting]
    applications_in_flight: list[Application]
    pending_interviews: list[Interview]
    coach_session: CoachSession | None
    errors: list[AgentError]
    feedback_log: list[Feedback]
    task_contract: TaskContract  # current goal + success criteria + forbidden actions
```

LangGraph's MongoDB checkpointer saves state after every node. Crashes resume from last checkpoint, never from scratch.

---

## Section 5 — Guardrails & Anti-Drift

### Layer 1 — Structural (deterministic)

| Guardrail | Behavior |
|---|---|
| Pydantic schema validation on every agent I/O | Schema mismatch → reject + retry, never silent corruption |
| Action budget | Max 50 applications/day, max 30 tool calls per agent invocation, max 10s per Playwright action |
| Tool allowlist per role | Code-enforced, not prompt-enforced |
| Idempotency keys | `hash(company + job_id + date)` prevents duplicate applications |
| Loop limits | LangGraph node max 5 iterations before forced exit |

### Layer 2 — Semantic (CriticAgent)

CriticAgent runs before every irreversible action: submit application, send email reply, schedule interview. Uses a different prompt (and optionally model) than the worker — adversarial, not aligned.

```
Worker proposes ──▶ Critic reviews ──▶ Decision
                       ├─ ✅ Pass: action proceeds
                       ├─ 🔁 Revise: send back to worker (max 2 revisions)
                       └─ ❌ Block: log to errors[] + escalate to user
```

### Layer 3 — Threshold gates

| Gate | Threshold | Below threshold |
|---|---|---|
| Job legitimacy score | ≥ 0.85 | Skip silently, log as `suspicious_listing` |
| Persona ↔ JD match | ≥ 0.70 | Skip, log as `weak_match` |
| Resume tailor coherence | ≥ 0.80 | Re-tailor once; if still below, skip |
| Email classification confidence | ≥ 0.90 | Mark as `needs_human_review` |

### Anti-drift

- Deterministic conditional edges in supervisor for critical paths (no LLM-routing)
- Each agent receives explicit `task_contract: {goal, success_criteria, forbidden_actions}`
- No-progress detector aborts and re-plans if state hasn't advanced in N steps
- Full audit log in MongoDB with reasoning per decision

---

## Section 6 — Self-Learning & Adaptive Loop

ReflectionAgent observes, learns, and updates the system. Three memory layers:

```
Episodic Memory (raw)
  MongoDB traces: persona snapshot, JD, resume used, critic decisions, outcome
        │
        ▼ (ReflectionAgent distills)
Semantic Memory (lessons)
  Kuzu: (Pattern)-[LEADS_TO]->(Outcome)
        │
        ▼ (writes back)
Procedural Memory (versioned skills)
  skills/ repo: skills/resume-tailor v1.0 → v1.1 with updated guidance
```

### What gets adapted

| What | How |
|---|---|
| Match thresholds | Thompson sampling bandit per role+industry |
| Resume style | Selected per company tier from past success |
| Application timing | Learned from outcome timestamps |
| Cover letter tone | A/B-tested across applications |
| Skills emphasis (graph weights) | Reweighted per outcome |
| Portal selection | Convert-rate-tracked per portal for this user |
| Interview question bank | Questions that predicted real interviews weighted higher |

### Reflection cadence

- **Per outcome:** update episodic + semantic memory, adjust bandit
- **Daily:** aggregate yesterday's traces, surface patterns, write `data/reflections/YYYY-MM-DD.md`
- **Weekly:** meta-reflection — feedback consistency check, threshold convergence check, user-facing digest

### Mistake learning

Tracked failure types: rejection, ghost (>14d), critic-blocked actions. Each produces a `learning_record` consumed in the daily reflection cycle.

### Claude Code's role

- ReflectionAgent generates *proposed* skill updates (new prompts, new thresholds)
- A Claude Code session reviews proposals, runs tests, commits a new version of the `skills` repo
- Agents pick up the new version on the next run
- The agents propose; Claude Code reviews + commits

### Explicit user feedback

After every interview (mock or real), CoachAgent collects:
- Actual questions asked → updates question bank weights
- Subjective rating → confidence calibration
- Would-you-take-it signal → preference graph update

User feedback is the strongest signal — overrides bandit decisions.

---

## Section 7 — Email & Interview Flow

EmailAgent polls inbox every 120 minutes via Gmail MCP / IMAP. (Configurable in `.env`.)

| Email type | Action |
|---|---|
| Interview invite | Extract `{company, role, datetime, format, link}`, create Interview record, trigger CoachAgent prep |
| Rejection | Mark `JobHistory.outcome=rejected`, feed ReflectionAgent |
| Ghost (>14d no reply) | Cron-marked `outcome=ghosted` |
| Offer | Halt all hunting, alert user immediately |
| Spam / unrelated | Skip |

**Email replies to humans are HITL** even though apply mode is fully autonomous. Drafts produced; user one-tap approves.

---

## Section 8 — Interview Coach

CoachAgent has three modes:

**Prep mode** (triggered by interview invite)
- Pull JD + company context (Glassdoor reviews, recent news via web search MCP)
- Generate 30-question bank stratified: behavioral / technical / system-design / company-fit
- User picks readiness window: "2hrs / 1day / 3days" → schedules sessions

**Mock interview mode** (interactive)
- Ask question (text; voice via TTS in later phase)
- User responds
- Evaluate: STAR coverage, technical depth, clarity, conciseness
- Score 1–5 + concrete suggestions
- Track weak areas → next session focuses there

**Post-interview reflection mode**
- "What questions did they actually ask?"
- "How did you answer?"
- "What felt hard?"
- Feeds ReflectionAgent + question bank weights

---

## Section 9 — E2E Testing with Playwright

Every sub-project ships with Playwright E2E tests. **Done = tests pass.**

```
tests/
├── e2e/
│   ├── persona/   — ingestion tests
│   ├── hunt/      — legitimacy, match, portal search
│   ├── apply/     — resume tailor, form submit (Playwright on local mock site)
│   ├── email/     — classification accuracy
│   ├── coach/     — mock interview flow
│   └── full_journey.py  — weekly E2E smoke test
└── fixtures/
    ├── sample_resume.pdf
    ├── sample_linkedin_export.json
    ├── mock_jobs/
    └── mock_emails/
```

**Test environment strategy:**
- Real portal scraping uses recorded **HAR files** (Playwright record/replay) — fragile + rate-limit risk for live tests
- Real browser only for the weekly smoke test
- Form submission tested against a **local mock job site** exercising every form variant
- Each test asserts: action happened AND state was updated correctly

**CI:** unit + integration on every commit. E2E nightly + on release.

---

## Section 10 — Sub-Project Build Order

| # | Sub-project | Inputs | Outputs | Done when |
|---|---|---|---|---|
| 1 | **Foundation + Auth + Persona Graph** | MongoDB URI, LinkedIn URL, GitHub user, resume file | Auth screen working with sessions; Kuzu graph populated per user; REST endpoints scoped by user_id | Sign up + log in works; persona queries return correct data; ingestion E2E passes |
| 2 | **Job Hunter** | Persona graph (read), portal whitelist | Scored shortlist in MongoDB | Daily run discovers + scores jobs; legitimacy filter works |
| 3 | **Application Engine** | Shortlist | Submitted applications, resume artifacts saved, JobHistory updated | Successfully applies to 5 jobs on mock portal |
| 4 | **Email + Status Tracker** | Gmail OAuth | Interview invites detected, outcomes tracked | Classifies test mailbox ≥ 95% |
| 5 | **Interview Coach** | JobHistory + Persona graph | Coaching sessions, feedback logs | Mock interview produces useful feedback; user satisfaction ≥ 4/5 |
| 6 | **Reflection + Adaptive Loop** | All of the above | Updated thresholds, new skills versions, weekly digest | After 30 traces, thresholds measurably improve match→interview rate |
| 7 | **Skills repo extraction** | All learned configs | Standalone `skills` repo, versioned + published | Plugin installable in a fresh project |
| 8 | **Frontend MVP** | All backend APIs | Next.js app: landing + onboarding + dashboard + jobs + interviews | Editorial-quality landing page; full user journey works end-to-end |
| 9 | **Billing + premium auth** | Frontend MVP | Stripe subscription, OAuth providers (Google/GitHub), MFA | Paywall gates apply loop; OAuth login works; MFA optional |
| 10 | **Cockpit polish + time travel** | All agent traces | Polished CEO command center with replay mode | Live updates < 200ms latency; time travel reproduces any past state |

Each sub-project ships: code + tests + skills updates + docs. Sub-project N+1 starts only after N's tests pass and the contract handoff is verified by Claude Code review.

---

## Section 11 — Tech Stack Summary

| Layer | Choice |
|---|---|
| Language | Python 3.11+ |
| Agent framework | LangGraph |
| API layer | FastAPI |
| Tool integration | MCP (Model Context Protocol) |
| Browser automation | Playwright (Python) |
| Graph DB | Kuzu local file (per user) → Neo4j AuraDB later |
| Document DB | MongoDB (self-hosted on user's own server) via Motor (async) + Beanie ODM |
| Embeddings | **fastembed + BGE-small** (local, free, CPU-only ONNX, ~30MB model) — no API needed |
| Auth (v1) | Better-Auth (email/password, sessions, MongoDB-native) |
| Frontend session | httpOnly secure cookies, JWT signed |
| Containerization | Docker + docker-compose |
| LLM | Claude (Sonnet 4.6 / Opus 4.7) via Anthropic SDK with prompt caching |
| Observability | Langfuse (OSS, self-hostable; cloud free tier initially) + structured JSON logs |
| Secondary LLM | Gemini Flash for cheap classification + fallback when Anthropic rate-limits |
| Templating | Jinja2 (resumes, cover letters, prompts) |
| Testing | pytest + Playwright |

---

## Section 12 — Frontend & UX (Sellable Product Layer)

The platform must be polished enough to sell. Frontend follows the **`huashu-design`** philosophy (referenced repo): anti-AI-slop, typography-forward, magazine-quality. Installed as a Claude Code skill alongside `skills/`.

### Design principles (non-negotiable)

| Anti-pattern (avoid) | Replacement (use) |
|---|---|
| Purple gradients | oklch-derived palette, brand-extracted |
| Emoji icons in UI | Heroicons / Lucide line icons |
| Excessive border-radius | Restrained — 4px/8px max for most surfaces |
| Hand-drawn SVG mascots | Real photography / abstract illustration |
| Generic Inter-as-display | Serif display (e.g., Tiempos / Spectral / Playfair) + clean sans body |
| Stock SaaS hero with "Get Started" button | Editorial-style landing — typography drives, not buttons |
| Purple/blue accent everywhere | Single restrained accent, monochrome elsewhere |

### Tech stack

| Layer | Choice |
|---|---|
| Framework | Next.js 15 (App Router) + React Server Components |
| Styling | Tailwind CSS + custom oklch palette config |
| Components | shadcn/ui as base, *heavily restyled*; custom for hero & editorial layouts |
| Type | Variable serif (Spectral / Tiempos via Adobe or self-hosted) for display, Inter / Geist for body — never Inter for display |
| Icons | Lucide (line) — never emoji |
| Animation | Framer Motion (sparingly, content-led not decoration) |
| Data viz | Visx + custom; no Chart.js defaults |
| Auth | Better-Auth or NextAuth with email + magic link |
| API client | TanStack Query against the FastAPI backend |
| Deployment | Vercel (frontend) + Docker backend on VPS |

### Screens

| Screen | Purpose | Design notes |
|---|---|---|
| `/` Landing | Sell the product | Editorial hero — single sentence + serif headline, no carousel, single CTA |
| `/auth` | Sign in / sign up (email + password) | Editorial single-page, toggle between modes, magazine-quality typography |
| `/onboard` | Connect LinkedIn, GitHub, upload resume (post-auth) | Single-column wizard, generous whitespace, one question per screen |
| `/dashboard` | Daily snapshot — applications, interviews, learning | Data-dense but typographically calm; print-quality tables |
| `/cockpit` | **CEO command center — live view of all agents working in real-time** | Animated agent graph (active nodes glowing), live action feed, inter-agent message log, current LangGraph state, token/cost meter. Think NASA mission control crossed with a magazine layout. |
| `/jobs` | Shortlisted + applied jobs | List view with rich metadata; legitimacy + match scores prominent |
| `/interviews` | Upcoming + history | Calendar-like; each interview links to coach session |
| `/coach` | Mock interview interface | Clean Q&A layout, scoring rubric visible, post-session report |
| `/persona` | View your persona graph | Interactive graph viz — Visx + custom; not a generic d3 force layout |
| `/reflections` | Weekly digest of what the system learned | Long-form essay layout, magazine-style |
| `/settings` | Preferences, thresholds, portal whitelist | Form-heavy but typographically careful |

### Auth screen (v1 — simple, ships in Sub-project 1)

A single page at `/auth` — minimal, editorial, type-driven. Same screen handles both sign-in and sign-up via toggle.

```
┌────────────────────────────────────────────┐
│                                            │
│              HUNT                          │
│              ────                          │
│       Your AI workforce.                   │
│                                            │
│       [ Email                          ]   │
│       [ Password                       ]   │
│                                            │
│       [ Continue ]                         │
│                                            │
│       New here? Create account →           │
│                                            │
└────────────────────────────────────────────┘
```

**Implementation (as built in SP-1A):**
- **Auth lives in FastAPI**, not Next.js. Originally specced as Better-Auth on the Next.js side; revised to FastAPI-native because the backend already owns MongoDB and a single auth subsystem is simpler than coordinating two. The cookie / JWT / Mongo-session model below is unchanged from the spec.
- **Password hashing:** bcrypt with cost 12
- **Session token:** PyJWT HS256, 30-day expiry, `jti` random per login
- **Session storage:** MongoDB `sessions` collection — only the **HMAC-SHA256 (peppered with `AUTH_SECRET`)** of the JWT is stored, never the raw token. TTL index on `expires_at` for auto-cleanup.
- **Cookie:** httpOnly, SameSite=lax, Secure env-driven via `AUTH_COOKIE_SECURE` (default `false` for local dev, set `true` in any HTTPS environment)
- **Validation:** email format + lowercase normalization, password 8–128 chars (Pydantic v2 schemas)
- **Rate limiting:** 5 attempts per `(IP, lowercased_email)` per 5 min — keyed jointly so reverse-proxy NAT can't lock out all users
- **Frontend route protection:** v1 client-side via `useEffect` redirect; switch to `middleware.ts` when first server-rendered protected route appears (planned in SP-1B)

**Backend endpoints (FastAPI):**
- `POST /auth/signup` — `{email, password}` → creates user, returns session cookie
- `POST /auth/login` — `{email, password}` → returns session cookie
- `POST /auth/logout` — clears session
- `GET /auth/me` — returns current user from session

**MongoDB schema (Beanie):**
```python
class User(Document):
    email: EmailStr  # indexed, unique
    password_hash: str
    created_at: datetime
    last_login: datetime | None
    settings: UserSettings  # preferences, threshold overrides

class Session(Document):
    user_id: PydanticObjectId  # indexed
    token_hash: str
    expires_at: datetime  # TTL index for auto-cleanup
    created_at: datetime
    user_agent: str | None
    ip: str | None
```

**Upgrade path (v1.5+, no rewrite needed):**
- OAuth (Google, GitHub, LinkedIn) — Better-Auth adds providers in config
- Magic link — Better-Auth supports out of the box
- MFA / TOTP — Better-Auth has it
- Password reset via email — drop in resend/postmark

### Multi-tenancy (for selling)

- v1 multi-user from day 1 (auth required, hosted MongoDB makes this trivial)
- Multi-tenant isolation: every MongoDB document carries `user_id`; all queries scoped by user. Kuzu graph is per-user file: `data/persona/{user_id}.db`. Resume artifacts stored in `data/resumes/{user_id}/{job_id}.pdf`
- Billing: Stripe subscription, gates the apply loop (free tier = persona graph only, paid tier = full automation)
- Privacy: row-level isolation, encrypted-at-rest user data, never share LLM context across users

### Use huashu-design for visuals

Install as Claude Code skill: `npx skills add alchaincyf/huashu-design`
Use for: landing-page hero variations, dashboard mockups, marketing materials, animated explainer slides, infographic-style "what HUNT did this week" digest emails.

---

### The Cockpit (CEO command center) — detailed

The marquee screen of the product. A single page where you see *everything* happening across all agents in real time — like a CEO watching their entire org work.

**Layout (single page, no scroll for the primary view):**

```
┌──────────────────────────────────────────────────────────────────┐
│  HUNT · COCKPIT                  [token meter] [day stats]       │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│   [LIVE AGENT GRAPH — animated]      [LIVE ACTION FEED]          │
│                                                                  │
│       Supervisor                      14:32  HunterAgent          │
│         │  ↘ ↙                              found 7 new jobs      │
│      ┌──┴──┴──┐                       14:31  ApplicationAgent     │
│      │   │    │                             tailored resume for   │
│   Hunter Apply Email                        Stripe SWE role       │
│      ●     ⚪    ⚪                          → Critic: Pass        │
│      (active)                          14:30  EmailAgent          │
│                                              classified 2 mails   │
│   ─── Critic ●(reviewing)              14:28  CriticAgent         │
│                                              blocked apply to     │
│                                              Acme Corp            │
│                                              (legitimacy 0.71)    │
│                                                                   │
├──────────────────────────────────────────────────────────────────┤
│  [INTER-AGENT MESSAGES — last 10]                                │
│  Supervisor → HunterAgent: "scan portals"  14:25                 │
│  HunterAgent → Critic: "review job#1247"  14:30                  │
│  Critic → ApplicationAgent: "approved"  14:31                    │
├──────────────────────────────────────────────────────────────────┤
│  [GUARDRAIL EVENTS]      [REFLECTION INSIGHTS]                   │
│  3 blocks today          "Morning applies +2.3x reply rate"      │
│  0 budget hits           Threshold tuned: legit ≥0.85→0.87      │
└──────────────────────────────────────────────────────────────────┘
```

**Sections:**

1. **Live agent graph** — visual node graph of supervisor + workers. Active nodes glow/pulse. Edges animate when messages flow. Hover any node → mini-card with current task, last action, status.
2. **Live action feed** — timestamped event stream. Color-coded per agent. Expandable rows show full reasoning trace (links to Langfuse).
3. **Inter-agent messages** — last 10 messages flowing between agents in plain English ("Hunter → Critic: review job#1247"). Click to see full payload.
4. **Guardrail events** — counts and last few critic blocks, threshold violations, budget hits.
5. **Reflection insights** — latest patterns the ReflectionAgent has surfaced. Updates in real time as new traces arrive.
6. **Cost meter** — daily token spend, API calls, prorated runway.
7. **Day stats** — applications today, interviews scheduled, response rate.

**Tech:**
- WebSocket connection from frontend to FastAPI for real-time updates
- FastAPI publishes events from the LangGraph stream to a Redis pub/sub (or asyncio queue locally)
- Agent graph visualization: custom React + Visx (no generic d3 force layout)
- Action feed: virtualized list (handle thousands of events without lag)
- Embeds Langfuse trace links for deep-dive debugging

**Two viewing modes:**
- **Live mode** — real-time, follows the head of the event stream
- **Time travel mode** — scrub the timeline to replay any moment of the day. Reproduces exact agent state at that instant. Critical for debugging mistakes.

This is the "wow" screen — the demo screen — the screen that closes sales. Sub-project #8 (Frontend MVP) ships a baseline cockpit; sub-project #10 polishes it.

---

## Section 13 — Repo Structure (HUNT)

```
hunt/
├── docker-compose.yml
├── Dockerfile.backend
├── Dockerfile.frontend
├── pyproject.toml
├── .env.example
├── docs/
│   └── superpowers/specs/2026-04-28-hunt-platform-design.md
├── backend/                 ← Python service
│   └── src/hunt/
│       ├── __init__.py
│       ├── api/             ← FastAPI routes
│       ├── agents/          ← BaseWorkerAgent + role configs (uses skills/ pkg)
│       ├── graph/           ← LangGraph supervisor + state
│       ├── persona/         ← Kuzu graph operations
│       ├── store/           ← MongoDB models
│       ├── mcp/             ← MCP client wiring
│       ├── critic/          ← CriticAgent
│       ├── reflection/      ← ReflectionAgent
│       └── guardrails/      ← Pydantic schemas, validators, allowlists
├── frontend/                ← Next.js app
│   ├── app/
│   │   ├── (marketing)/     ← landing, pricing
│   │   ├── (auth)/          ← onboarding, settings
│   │   └── (app)/           ← dashboard, jobs, interviews, coach, persona, reflections
│   ├── components/
│   ├── lib/                 ← TanStack Query client
│   └── styles/              ← oklch palette, typography
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── data/                    ← gitignored: persona.db, hunt.db, resumes/, reflections/
└── .claude/
    └── settings.json        ← references skills plugin + huashu-design
```

`skills/` lives in a separate repo, not under `hunt/`.

---

## Open Questions (resolve during sub-project 1)

- Email provider: Gmail (OAuth) confirmed default. Outlook/IMAP support deferred to post-v1.
- MongoDB URI: user provides via `MONGODB_URI` env var. Used for users, sessions, jobs, applications, emails, audit, learning records.
- LLM token budget: monitored via Langfuse; soft limit per day configurable in `.env`.
- Cloud target: Ubuntu VPS preferred when migrating; Docker image is target-agnostic.

---

## Success Criteria for v1

1. Persona graph successfully ingests LinkedIn, GitHub, and resume — verified by ingestion E2E test
2. Hunt loop discovers ≥ 20 legitimate, ranked jobs/day from at least 3 whitelisted portals
3. Application engine submits ≥ 5 applications/day with tailored resumes; CriticAgent block rate < 20%
4. Email classification accuracy ≥ 95% on test mailbox
5. Interview coach produces ≥ 4/5 user satisfaction on mock interviews
6. After 30 application traces, ReflectionAgent measurably improves match→interview conversion (vs baseline thresholds)
7. Full Docker image runs unchanged on local Windows + Ubuntu server
8. `skills` repo is independently installable in a separate test project
9. Frontend lands on `/` with editorial-quality hero; passes a "would I trust this with my career?" gut-check from a non-technical viewer
10. Onboarding flow is completable in under 5 minutes by a first-time user
11. Multi-tenant isolation verified — two test users cannot see each other's data
12. Cockpit shows live agent activity with < 200ms event latency; time travel mode reproduces any past minute exactly
13. Auth (email + password) works end-to-end: signup, login, logout, session persists across reloads, sessions revocable from MongoDB
