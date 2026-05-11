# SP-12 — Multi-Platform Discovery + Tier-Routed Auto-Submit

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Take HUNT from "discover + tailor + render PDF" → **fully autonomous daily loop submitting ~100 applications/day across 5 platforms** with risk-tiered routing, per-platform safety rails, and a hard blacklist preventing auto-submit to ToS-fragile companies (FAANG, Anthropic, OpenAI, Stripe, etc.).

**Picks up where SP-3 explicitly deferred:** "Auto-apply via Playwright is deferred to SP-3.5 — too risky to auto-submit before user trust is earned."

**What SP-12 ships:**
- **5 new auto-submit platforms** (T1): Naukri Quick Apply, Indeed Easy Apply, Wellfound 1-click, Foundit, LinkedIn Easy Apply (extends existing `linkedin_public.py`)
- **Tier router** decides per-job: T1 auto-submit / T2 form-fill (deferred to SP-13) / T3 warm-DM draft (deferred to SP-13) / skip
- **Top-50 blacklist** (seeded list + admin endpoint to edit)
- **Safety rails**: per-platform rate limiter (Mongo-backed), active-hours scheduler, kill-switch (file + Mongo flag), humanlike delays, headed browser, real session cookies
- **Daily orchestrator**: cron-triggered, distributes the 100/day cap across platforms by configured shares, runs discover → score → tailor (critic-gated, existing SP-3 flow) → tier-route → submit
- **Cockpit instrumentation** for each new step (existing AgentEvent bus)
- **CriticAgent extended** with a `submit_gate` check (block auto-submit if critic verdict < 0.80)

**Explicitly OUT of scope (own future SPs):**
- T2 form-fill for Workday/Greenhouse/Lever/Ashby/YC WaaS → **SP-13**
- T3 warm-DM via linkedin-mcp (recruiter extract + DM draft to Notion-equivalent table) → **SP-13**
- Niche platforms (Cutshort, Instahyre, AI-Jobs, HF Jobs, BuiltIn, Turing, Hirect chat) → **SP-14**
- Adaptive tier-threshold tuning via ReflectionAgent → **SP-15**
- Master-resume YAML — **not needed**: HUNT already has Kuzu persona graph. We'll add Vidysea/AIOS/project-hunt entries via existing `/persona` endpoints.

**Architecture:** Add `backend/src/hunt/submit/` package alongside existing `apply/`. New `submit.tier_router` decides routing; new `submit.platforms.*` implement per-platform Playwright auto-submit; new `submit.safety.*` enforces caps + windows + kill-switch; new `submit.orchestrator` runs the daily loop. Reuses existing `apply.orchestrator.tailor_with_critic` to produce the artifact before any submission.

**Tech stack:** existing (Python 3.11, FastAPI, Beanie, Playwright, Anthropic, Gemini) + nothing new at runtime. Adds dev dep: `freezegun` for testing time-windows.

---

## File Structure

**Backend new:**
- `backend/src/hunt/submit/__init__.py`
- `backend/src/hunt/submit/models.py` — `Application`, `CompanyBlacklist`, `RateLimitState`, `KillSwitch` Beanie documents
- `backend/src/hunt/submit/tier_router.py` — decides T1/T2/T3/skip per (job, persona, blacklist, critic verdict)
- `backend/src/hunt/submit/safety/__init__.py`
- `backend/src/hunt/submit/safety/rate_limiter.py` — per-platform daily caps, Mongo-backed
- `backend/src/hunt/submit/safety/scheduler.py` — active-hours per platform, timezone aware
- `backend/src/hunt/submit/safety/kill_switch.py` — file + Mongo flag check
- `backend/src/hunt/submit/safety/style_guard.py` — banned-phrase regex on any free-text answer
- `backend/src/hunt/submit/playwright_session.py` — headed browser + cookie load + humanlike delays
- `backend/src/hunt/submit/screening_qa.py` — Claude answers JD screening questions from persona + tailored artifact
- `backend/src/hunt/submit/platforms/__init__.py`
- `backend/src/hunt/submit/platforms/base.py` — `PlatformSubmitter` ABC + shared helpers
- `backend/src/hunt/submit/platforms/naukri.py`
- `backend/src/hunt/submit/platforms/indeed.py`
- `backend/src/hunt/submit/platforms/wellfound.py`
- `backend/src/hunt/submit/platforms/foundit.py`
- `backend/src/hunt/submit/platforms/linkedin.py`
- `backend/src/hunt/submit/orchestrator.py` — daily loop runner
- `backend/src/hunt/submit/blacklist_seed.py` — top-50 companies seed data
- `backend/src/hunt/submit/router.py` — `/submit` endpoints (status, history, kill-switch toggle, blacklist edit)
- `backend/tests/test_submit_tier_router.py`
- `backend/tests/test_submit_rate_limiter.py`
- `backend/tests/test_submit_scheduler.py`
- `backend/tests/test_submit_kill_switch.py`
- `backend/tests/test_submit_style_guard.py`
- `backend/tests/test_submit_screening_qa.py`
- `backend/tests/test_submit_platforms_<platform>.py` × 5 (with HAR fixtures + MockTransport / Playwright route stubs)
- `backend/tests/test_submit_orchestrator.py`
- `backend/tests/test_submit_api.py`
- `backend/tests/fixtures/har/naukri_form.har` (and one per platform — recorded, gitignored if large; stubs ok for tests)

**Backend modified:**
- `backend/pyproject.toml` — add `freezegun>=1.5` to `[project.optional-dependencies].dev`
- `backend/src/hunt/main.py` — register new Beanie models, include `/submit` router
- `backend/src/hunt/apply/orchestrator.py` — accept optional `submit_after_pass: bool = False` flag; on `True` and verdict==pass, call `submit.orchestrator.attempt_submit(...)`
- `backend/src/hunt/cockpit/events.py` — add event kinds `submit_attempt`, `submit_success`, `submit_blocked`, `submit_rate_limited`, `submit_blacklisted`, `submit_killed`

**Frontend new:**
- `frontend/app/(app)/submit/page.tsx` — submit status + rate-limit state + kill-switch toggle + blacklist editor
- `frontend/lib/submit.ts` — TanStack Query hooks

**Frontend modified:**
- `frontend/app/(app)/jobs/page.tsx` — show per-job submission status badge alongside critic verdict
- `frontend/app/(app)/dashboard/page.tsx` — add "Daily submit" tile

---

## Phase A — Foundations: models + tier router + safety rails

### Task A1: Add dev dep + scaffold `submit` package

**Files:** `backend/pyproject.toml`, `backend/src/hunt/submit/__init__.py`

- [ ] **Step 1:** Add `"freezegun>=1.5"` to `[project.optional-dependencies].dev` in `pyproject.toml`.
- [ ] **Step 2:** Create `backend/src/hunt/submit/__init__.py`:
  ```python
  """Submit subsystem: tier routing, safety rails, per-platform auto-submit."""
  ```
- [ ] **Step 3:** Rebuild backend: `docker compose build backend`.
- [ ] **Step 4:** Commit:
  ```
  git add backend/pyproject.toml backend/src/hunt/submit/__init__.py
  git commit -m "chore(deps): add freezegun; scaffold submit package"
  ```

---

### Task A2: Submit models (Beanie)

**Files:** `backend/src/hunt/submit/models.py`

`Application` document represents one submission attempt. `CompanyBlacklist` is per-user and global-fallback. `RateLimitState` is per-(user_id, platform, date) counter. `KillSwitchFlag` is a singleton-per-user toggle.

- [ ] **Step 1:** Write `models.py`:
  - `SubmitTier` enum: `T1_AUTO | T2_FORM | T3_WARM_DM | SKIP`
  - `SubmitStatus` enum: `pending | submitted | failed | rate_limited | blocked_by_critic | blacklisted | kill_switched | outside_hours | captcha`
  - `Application(Document)`: `user_id` (indexed), `job_id` (indexed), `tailored_artifact_id`, `tier`, `status`, `platform`, `attempted_at`, `submitted_at` (nullable), `error` (nullable), `screening_answers` (dict, nullable), `confirmation_url` (nullable), `confirmation_screenshot_path` (nullable)
    - compound index `(user_id, status)` for dashboard
    - compound unique index `(user_id, job_id)` — one attempt per job (re-submit creates new record by hard delete + create)
  - `CompanyBlacklist(Document)`: `user_id` (indexed, nullable for global), `company_name_normalized` (indexed), `reason`, `added_at`. Lookup is case-insensitive normalized.
  - `RateLimitState(Document)`: `user_id` (indexed), `platform`, `date_iso` (e.g. "2026-05-11"), `count`. Unique index `(user_id, platform, date_iso)`.
  - `KillSwitchFlag(Document)`: `user_id` (indexed, unique), `enabled` (bool), `reason`, `set_at`.
  - `ApplicationOut(BaseModel)`: API-facing projection.

- [ ] **Step 2:** Register in `main.py` lifespan `init_db([...])` list.

- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/submit/models.py backend/src/hunt/main.py
  git commit -m "feat(submit): Application, CompanyBlacklist, RateLimitState, KillSwitchFlag models"
  ```

---

### Task A3: Blacklist seed + lookup — TDD

**Files:** `backend/src/hunt/submit/blacklist_seed.py`, `backend/src/hunt/submit/safety/blacklist.py`, `backend/tests/test_submit_blacklist.py`

- [ ] **Step 1:** Author `blacklist_seed.py` with the canonical top-50 companies:
  - FAANG: Meta, Apple, Amazon, Netflix, Google (incl. Alphabet, DeepMind, Waymo, YouTube)
  - AI labs: Anthropic, OpenAI, Mistral, Cohere, Hugging Face, Inflection, xAI, Character AI
  - Tier-1 fintech: Stripe, Plaid, Brex, Ramp
  - Tier-1 dev tools: GitHub, Vercel, Linear, Notion, Figma, Loom, Retool
  - Indian tier-1: Razorpay, Cred, Postman, Hasura, Atlan
  - + ~20 more curated. Each entry: `company_name_normalized` (lowercased, alnum-only) + `reason` (always `"top-1 ToS-fragile: detection = permanent blacklist"`).
- [ ] **Step 2:** Implement `safety/blacklist.py`:
  - `normalize(company_name) -> str` — lowercase, strip non-alnum
  - `async def is_blacklisted(user_id: str, company_name: str) -> bool` — checks per-user override first, falls back to global seed
  - `async def seed_global_blacklist()` — idempotent insert of seed into `CompanyBlacklist` (with `user_id=None`)
- [ ] **Step 3:** Failing test cases:
  - normalized lookup is case-insensitive ("Anthropic", "anthropic", "Anthropic, PBC" all hit)
  - per-user override adds (e.g. "Acme Corp") works
  - per-user override does NOT shadow global (still blacklisted from global if global has it)
  - non-blacklisted company returns False
- [ ] **Step 4:** Run failing, implement, run pass.
- [ ] **Step 5:** Wire `seed_global_blacklist()` into `main.py` lifespan after `init_db()`.
- [ ] **Step 6:** Commit:
  ```
  git add backend/src/hunt/submit/blacklist_seed.py backend/src/hunt/submit/safety/blacklist.py backend/tests/test_submit_blacklist.py backend/src/hunt/main.py
  git commit -m "feat(submit/safety): top-50 blacklist seed + case-insensitive lookup"
  ```

---

### Task A4: Rate limiter — TDD with freezegun

**Files:** `backend/src/hunt/submit/safety/rate_limiter.py`, `backend/tests/test_submit_rate_limiter.py`

**Per-platform daily caps** (lives in code, not config — tunable but versioned):
- `naukri: 25`
- `indeed: 20`
- `wellfound: 10`
- `foundit: 10`
- `linkedin_easy_apply: 25`
- **Total T1 capacity: 90/day** (target 100 will rely on SP-13 adding T2 for the remaining ~10).

- [ ] **Step 1:** Failing tests:
  - `check_and_reserve(user_id, "naukri")` returns `Reservation` with `allowed=True` when under cap
  - exceeds cap → `allowed=False, reason="daily_cap_reached"`
  - counter resets at midnight UTC (freezegun)
  - per-user isolated (user A hitting cap doesn't block user B)
  - `release(reservation_id)` on failed submit decrements counter
  - concurrent reservations on same (user, platform) are serialized via Mongo `findOneAndUpdate($inc)` atomic
- [ ] **Step 2:** Implement `rate_limiter.py`:
  - `DAILY_CAPS: dict[str, int]` constant
  - `async def check_and_reserve(user_id, platform) -> Reservation`
  - `async def release(reservation)` — decrement
  - Atomic increment via Beanie's `inc` on `RateLimitState` keyed by `(user_id, platform, today_utc_iso)`
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/safety/rate_limiter.py backend/tests/test_submit_rate_limiter.py
  git commit -m "feat(submit/safety): per-platform daily rate limiter with atomic Mongo counter"
  ```

---

### Task A5: Active-hours scheduler — TDD with freezegun

**Files:** `backend/src/hunt/submit/safety/scheduler.py`, `backend/tests/test_submit_scheduler.py`

**Active-hours per platform** (IST = UTC+5:30):
- `linkedin_easy_apply`: IST 09:00–11:00 and 14:00–16:00 (4 hours total — humanlike)
- `naukri`: IST 09:00–21:00 (24/7-tolerant Indian platform)
- `foundit`: same as Naukri
- `indeed`: IST 08:00–22:00
- `wellfound`: any (global, 24/7-tolerant)

- [ ] **Step 1:** Failing tests using freezegun:
  - LinkedIn at 10:30 IST → allowed
  - LinkedIn at 12:30 IST (lunch gap) → blocked, reason `"outside_active_hours"`
  - Wellfound 03:00 IST → allowed (24/7)
  - cross-midnight handling
- [ ] **Step 2:** Implement `scheduler.py`:
  - `ACTIVE_HOURS: dict[str, list[tuple[time, time]]]` (timezone IST baked in for India platforms; UTC for global)
  - `is_active(platform, now_utc=None) -> tuple[bool, str]`
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/safety/scheduler.py backend/tests/test_submit_scheduler.py
  git commit -m "feat(submit/safety): per-platform active-hours scheduler (IST-aware)"
  ```

---

### Task A6: Kill-switch — TDD

**Files:** `backend/src/hunt/submit/safety/kill_switch.py`, `backend/tests/test_submit_kill_switch.py`

Two independent halt paths (both must be off to submit):
1. File presence: `data/STOP` (filesystem-level user override; rsync/edit-friendly)
2. Mongo flag: `KillSwitchFlag(user_id=...).enabled == True` (per-user from UI)

- [ ] **Step 1:** Failing tests:
  - Default state: `is_killed(user_id) == (False, "")`
  - Create `data/STOP` → killed with reason `"file_kill_switch"`
  - Set `KillSwitchFlag(enabled=True)` → killed with reason `"user_kill_switch"` (+ stored reason if any)
  - Both set → reason concatenated
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/safety/kill_switch.py backend/tests/test_submit_kill_switch.py
  git commit -m "feat(submit/safety): dual kill-switch (file + Mongo flag)"
  ```

---

### Task A7: Style guard (banned-phrase regex) — TDD

**Files:** `backend/src/hunt/submit/safety/style_guard.py`, `backend/tests/test_submit_style_guard.py`

Banned phrases (regex, case-insensitive). Surface-level guard against AI-tells in free-text answers; the deeper guard is the existing SP-3 CriticAgent.

```python
BANNED = [
    r"\bas an? AI\b",
    r"\bI'?m an? AI\b",
    r"\bI'?m passionate about\b",
    r"\bsynergize\b",
    r"\bsynergy\b",
    r"\bleverage(s|d)?\b",  # often AI-generated buzzword
    r"\bgame[- ]changer\b",
    r"\bcutting[- ]edge\b",  # overused
    r"\bI was created by\b",
    r"\bAI assistant\b",
    r"\bdelve into\b",
    r"\bin the realm of\b",
    r"\bnavigate the landscape\b",
    r"\bplethora of\b",
]
```

- [ ] **Step 1:** Failing tests for each banned phrase + clean text.
- [ ] **Step 2:** Implement `is_clean(text) -> tuple[bool, list[str]]` returning matched-phrases list.
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/safety/style_guard.py backend/tests/test_submit_style_guard.py
  git commit -m "feat(submit/safety): banned-phrase style guard"
  ```

---

### Task A8: Tier router — TDD

**Files:** `backend/src/hunt/submit/tier_router.py`, `backend/tests/test_submit_tier_router.py`

Decision tree (all checks gated; first match wins):

```
1. critic.verdict == "block"          → SKIP, reason="critic_block"
2. critic.verdict == "revise"         → SKIP, reason="critic_revise"
3. critic.score < 0.80                → SKIP, reason="critic_score_below_submit_gate"
4. is_blacklisted(company)            → T3_WARM_DM, reason="blacklisted_company"  (T3 deferred to SP-13 — for SP-12 this becomes SKIP with reason="blacklisted_pending_t3")
5. platform supports T1 auto-submit   → T1_AUTO
6. platform supports T2 form-fill     → T2_FORM (deferred → SKIP with reason="t2_pending")
7. else                                → SKIP, reason="no_submitter"
```

Platform → tier mapping (in code, source-of-truth):
- `naukri`, `indeed`, `wellfound`, `foundit`, `linkedin`, `linkedin_easy_apply` → T1
- `remotive`, `url` → SKIP (these are passive discovery, no native submit path)
- Future: `workday`, `greenhouse`, `lever`, `ashby`, `yc_waas` → T2

- [ ] **Step 1:** Failing tests for each decision branch.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/tier_router.py backend/tests/test_submit_tier_router.py
  git commit -m "feat(submit): tier router (T1/T2/T3/SKIP) with critic + blacklist gates"
  ```

---

## Phase B — Playwright session + screening-question answerer + platform base

### Task B1: Playwright session helper — TDD with route stubs

**Files:** `backend/src/hunt/submit/playwright_session.py`, `backend/tests/test_submit_playwright_session.py`

Cookie storage: `data/cookies/{user_id}/{platform}.json` (chmod 600). Loader checks file exists + not stale (max 30 days).

Humanlike delays: `await human_delay()` waits `random.uniform(8.0, 25.0)` seconds. **In tests, monkeypatched to `0.0`**.

Headed mode REQUIRED in production. Tests use `headless=True` for speed.

- [ ] **Step 1:** Failing tests:
  - Missing cookie file → raises `CookiesMissing`
  - Stale cookie file (>30d) → raises `CookiesStale`
  - `async with PlaywrightSession(user_id, "naukri") as page:` yields a configured Page
  - human_delay is called between actions when not patched
- [ ] **Step 2:** Implement using `async_playwright` + `context.add_cookies(...)` from JSON file.
- [ ] **Step 3:** Add `scripts/refresh_cookies.py` — interactive helper that opens a headed browser for a chosen platform, lets user log in manually, then dumps cookies to the right path.
- [ ] **Step 4:** Run failing → implement → run pass.
- [ ] **Step 5:** Commit:
  ```
  git add backend/src/hunt/submit/playwright_session.py backend/tests/test_submit_playwright_session.py backend/scripts/refresh_cookies.py
  git commit -m "feat(submit): Playwright session with user cookies + humanlike delays"
  ```

---

### Task B2: Screening-question answerer — TDD with mocked LLM

**Files:** `backend/src/hunt/submit/screening_qa.py`, `backend/tests/test_submit_screening_qa.py`

Many JD forms ask questions like:
- "Years of experience with Python?"
- "Current notice period?"
- "Current CTC?"
- "Are you authorized to work in India?"

Pipeline: extract questions from form (per-platform adapter does this) → pass questions + persona context + tailored artifact → Claude returns short structured answers → style-guard each answer.

- [ ] **Step 1:** Failing tests:
  - 5 questions in → 5 short answers out
  - YOE questions answered with persona's `total_experience_years`
  - Notice period → canned "30 days" from `persona.preferences.notice_period_days // 30`-ish (or hardcoded fallback)
  - Style guard catches "as an AI" → re-generate (max 1 retry); if still flagged, return canned `"I am keen on this role and meet the listed requirements."`
- [ ] **Step 2:** Implement `answer_questions(persona, tailored_artifact, jd, questions) -> dict[str, str]`.
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/screening_qa.py backend/tests/test_submit_screening_qa.py
  git commit -m "feat(submit): screening-question answerer with style-guarded retries"
  ```

---

### Task B3: `PlatformSubmitter` ABC + helpers

**Files:** `backend/src/hunt/submit/platforms/__init__.py`, `backend/src/hunt/submit/platforms/base.py`

```python
class PlatformSubmitter(ABC):
    platform_name: str

    @abstractmethod
    async def submit(
        self,
        *,
        user_id: str,
        job: Job,
        artifact: TailoredArtifact,
        page: Page,
    ) -> SubmitResult:
        ...
```

`SubmitResult` returns: `status`, `confirmation_url`, `screening_answers`, `screenshot_path`, `error`.

Shared helpers in `base.py`:
- `take_confirmation_screenshot(page, path)`
- `fill_with_humanlike_typing(page, selector, text)` — types char-by-char with random 30-80ms delays
- `wait_for_either(page, success_selector, failure_selector, timeout)` — common confirmation pattern

- [ ] **Step 1:** Implement (no separate test — exercised via concrete subclasses).
- [ ] **Step 2:** Commit:
  ```
  git add backend/src/hunt/submit/platforms/__init__.py backend/src/hunt/submit/platforms/base.py
  git commit -m "feat(submit/platforms): PlatformSubmitter ABC + shared helpers"
  ```

---

## Phase C — Per-platform submitters (T1, 5 platforms)

Each platform follows the same TDD pattern. For brevity, the per-platform tasks share this template; expand per platform during execution by reading the real DOM of each portal's Easy Apply / Quick Apply form.

**Per-platform TDD template:**
1. Record a sample `.html` of the platform's apply form into `backend/tests/fixtures/platforms/<platform>/apply_form.html` (manual capture, gitignore if large).
2. Failing test: feeds the static HTML into a Playwright route stub, runs `submitter.submit(...)`, asserts:
   - Form fields filled
   - Resume file uploaded
   - Screening questions answered if present
   - Submit button clicked
   - Confirmation selector visible → `SubmitResult.status == "submitted"`
3. Implement the selectors + fill order in `platforms/<platform>.py`.
4. Run failing → implement → run pass.
5. Commit.

**Per-platform notes (selectors will be confirmed during impl by reading actual DOM):**

### Task C1: Naukri Quick Apply (`submit/platforms/naukri.py`)
- URL pattern: `https://www.naukri.com/job-listings/...`
- "Quick Apply" button if profile auto-fill enabled
- Often single-click but may prompt for skill confirmation modal
- 25/day cap

### Task C2: Indeed Easy Apply (`submit/platforms/indeed.py`)
- URL pattern: `https://in.indeed.com/viewjob?jk=...` (India tld)
- Indeed Easy Apply iframe — must `frame_locator` into it
- Often 2-3 page wizard: resume upload → screening Qs → review → submit
- 20/day cap

### Task C3: Wellfound 1-click (`submit/platforms/wellfound.py`)
- URL: `https://wellfound.com/jobs/...`
- "Apply" → modal → cover-letter textarea (use artifact's cover_letter) → submit
- 10/day cap

### Task C4: Foundit Quick Apply (`submit/platforms/foundit.py`)
- URL: `https://www.foundit.in/job/...`
- "Apply Now" → may need to re-confirm phone OTP if cookie session expired (fail gracefully with `status="captcha"`)
- 10/day cap

### Task C5: LinkedIn Easy Apply (`submit/platforms/linkedin.py`)
- Extends existing `jobs/sources/linkedin_public.py` from the latest commit
- "Easy Apply" button → multi-step modal: resume select / phone / Qs / review / submit
- **Hardest platform** — LinkedIn changes selectors most aggressively
- Detect "Recruiter has additional questions" multi-page flow
- 25/day cap
- **Critical:** if at any step a captcha appears, take screenshot + return `status="captcha"` (do NOT retry; pause this platform 24h)

Each task: ~150-300 lines per platform + tests.

- [ ] Each task gets its own TDD pass + commit (5 total commits in this phase).

---

## Phase D — Orchestrator + API + Cockpit + Frontend

### Task D1: Submit orchestrator — TDD

**Files:** `backend/src/hunt/submit/orchestrator.py`, `backend/tests/test_submit_orchestrator.py`

Inputs: `user_id`, optional `target_total_today: int = 100`.

Algorithm:
1. `is_killed(user_id)` → return early, emit `submit_killed` event
2. Fetch persona
3. Fetch top-ranked Jobs (`status="shortlisted"`) for user, ORDER BY `rank_score DESC`, LIMIT `target_total_today × 3` (over-fetch for filtering)
4. For each job (sequentially per platform to honor rate-limits + delays):
   - Check `is_active(platform)` → if not, skip with `outside_active_hours`
   - Check rate-limit reservation → if denied, skip with `daily_cap_reached`
   - Check blacklist → if hit, skip with `blacklisted_pending_t3`
   - `tailor_with_critic(user_id, job_id)` (existing SP-3 flow)
   - `tier_router.route(job, persona, verdict)` → if SKIP, log + continue
   - If T1: open `PlaywrightSession(user_id, platform)`, run platform submitter
   - Persist `Application` row with result; update `Job.status` to `applied` on success
   - Emit cockpit events per step
   - Sleep humanlike between submissions
5. Stop when `target_total_today` successful submits hit OR all candidates exhausted

- [ ] **Step 1:** Failing test with mocked submitters + freezegun:
  - 5 shortlisted jobs, all T1-eligible Naukri → 5 Application docs created, rate limit incremented to 5/25
  - Mid-loop kill-switch flip → orchestrator exits cleanly, partial Applications persist
  - Captcha from one submitter → that platform paused for rest of run, others continue
- [ ] **Step 2:** Implement orchestrator.
- [ ] **Step 3:** Run failing → implement → run pass.
- [ ] **Step 4:** Commit:
  ```
  git add backend/src/hunt/submit/orchestrator.py backend/tests/test_submit_orchestrator.py
  git commit -m "feat(submit): daily orchestrator with rate-limit + tier-route + safety gates"
  ```

---

### Task D2: Cockpit instrumentation

**Files:** `backend/src/hunt/cockpit/events.py` (extend)

Add event kinds:
- `submit_attempt` — entering a platform submit
- `submit_success`
- `submit_blocked_by_critic`
- `submit_rate_limited`
- `submit_blacklisted`
- `submit_outside_hours`
- `submit_killed`
- `submit_captcha`

Emit from `submit/orchestrator.py` at each branch.

- [ ] **Step 1:** Extend event union with new kinds.
- [ ] **Step 2:** Add emissions in orchestrator (no separate test — existing cockpit E2E test extended in D5).
- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/cockpit/events.py backend/src/hunt/submit/orchestrator.py
  git commit -m "feat(cockpit): instrument submit pipeline with 8 new event kinds"
  ```

---

### Task D3: `/submit` API router

**Files:** `backend/src/hunt/submit/router.py`, modify `main.py`

Endpoints:
- `POST /submit/run` — body `{target_total_today: int = 100}` → triggers orchestrator inline (returns summary). 200 on completion.
- `GET /submit/applications?limit=100&status=...` → list user's Applications.
- `GET /submit/rate-limits` → today's per-platform counters vs caps.
- `GET /submit/kill-switch` → `{enabled, reason}` for current user.
- `POST /submit/kill-switch` → body `{enabled, reason?}` → set flag.
- `GET /submit/blacklist` → per-user + global blacklist entries (read-only on global).
- `POST /submit/blacklist` → body `{company_name, reason?}` → add per-user entry.
- `DELETE /submit/blacklist/{id}` → delete per-user entry.

- [ ] **Step 1:** Implement endpoints.
- [ ] **Step 2:** Wire into `main.py` (`app.include_router(router, prefix="/submit", tags=["submit"])`).
- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/submit/router.py backend/src/hunt/main.py
  git commit -m "feat(submit): /submit API (run, applications, rate-limits, kill-switch, blacklist)"
  ```

---

### Task D4: Submit API E2E test

**Files:** `backend/tests/test_submit_api.py`

- [ ] **Step 1:** Test cases:
  - `POST /submit/run` requires auth
  - `POST /submit/run` with mocked submitters + 2 fixture jobs → returns summary, 2 Applications persisted
  - `POST /submit/kill-switch {enabled: true}` then `POST /submit/run` → no submissions, killed event emitted
  - `POST /submit/blacklist {company_name: "Anthropic"}` is a no-op (already global)
  - `GET /submit/rate-limits` returns 5 platform entries with `(used, cap)`
- [ ] **Step 2:** Run, expect ≥5 passed.
- [ ] **Step 3:** Commit:
  ```
  git add backend/tests/test_submit_api.py
  git commit -m "test(submit): API E2E (run, kill-switch, blacklist, rate-limits)"
  ```

---

### Task D5: Apply orchestrator auto-submit hookup (optional inline mode)

**Files:** `backend/src/hunt/apply/orchestrator.py` (modify)

Add `submit_after_pass: bool = False` parameter. If True and `critic_verdict.verdict == "pass"` and `critic_verdict.score >= 0.80`, immediately call `submit.orchestrator.attempt_single(user_id, job_id, artifact)`. Lets the existing Tailor button optionally chain into submit.

- [ ] **Step 1:** Add param, wire to submit's `attempt_single(...)` helper (single-job entry point).
- [ ] **Step 2:** Default frontend Tailor button stays manual (auto-submit only via daily run).
- [ ] **Step 3:** Commit:
  ```
  git add backend/src/hunt/apply/orchestrator.py
  git commit -m "feat(apply): optional auto-submit on critic pass"
  ```

---

### Task D6: Frontend submit page + dashboard tile

**Files:** `frontend/lib/submit.ts`, `frontend/app/(app)/submit/page.tsx`, modify `frontend/app/(app)/dashboard/page.tsx`, modify `frontend/app/(app)/jobs/page.tsx`

`/submit` page sections:
- **Today's run status**: button "Run now", shows rate-limit table (5 rows × `used/cap`), last run summary
- **Kill switch toggle**: big red toggle with reason input
- **Application history**: paginated table — date, platform, company, title, status badge, link to job, link to confirmation screenshot
- **Blacklist editor**: per-user add/remove (global shown read-only)

Dashboard tile: "Daily submit" → links to `/submit`, shows today's `submitted_count / cap` mini stat.

Jobs page: per-job badge showing latest Application status if any.

- [ ] **Step 1:** Build `lib/submit.ts` hooks (TanStack Query mirroring the API).
- [ ] **Step 2:** Build `/submit` page.
- [ ] **Step 3:** Wire dashboard tile + jobs page badge.
- [ ] **Step 4:** Commit:
  ```
  git add frontend/lib/submit.ts "frontend/app/(app)/submit/page.tsx" "frontend/app/(app)/dashboard/page.tsx" "frontend/app/(app)/jobs/page.tsx"
  git commit -m "feat(frontend): /submit page + dashboard tile + per-job submit-status badge"
  ```

---

## Phase E — Persona enrichment + smoke + tag

### Task E1: Enrich persona with Vidysea + AIOS + project-hunt projects

**Files:** none code-side (data only); use existing `/persona` endpoints

Run a small interactive script `backend/scripts/enrich_persona.py` (or manual `curl` against `/persona/projects`) to add the following entries to Umesh's persona:

1. **Vidysea AIOS + /brain**
   - role: "Designer / Author"
   - tech: Claude Code, MCP, agent orchestration, custom skills
   - description: "Personal Agentic Operating System on top of Claude Code — 107 curated concept pages, 19 skills, brain-router for context-grounded reasoning"

2. **Vidysea V3.3 Country Dedup**
   - role: "Tech lead"
   - tech: Python, multi-agent, PageIndex, vectorless RAG, MongoDB
   - description: "Multi-agent extraction pipeline for university data across USA/Japan/UK/NZ — 46 portals, schema-conformance, citation-grounded outputs"

3. **Pathlynks Voice AI**
   - role: "AI engineer"
   - tech: real-time voice, Gemini, Claude, MongoDB
   - description: "Voice-based career counseling for grade 6-12 students at Vidysea"

4. **Career Library 59K KB**
   - role: "Architect"
   - tech: RAG, embeddings, MongoDB, schema-versioned ingestion
   - description: "Self-healing knowledge base of 59,000 career entries with semantic dedup"

5. **HUNT (this platform)**
   - role: "Designer / Builder"
   - tech: Python, LangGraph (planned), FastAPI, MongoDB, Kuzu, Claude, Gemini, Playwright, Next.js
   - description: "End-to-end autonomous job-hunt platform — persona graph, multi-source discovery, tailor + critic, tiered auto-submit, daily 100-app cap with safety rails"

- [ ] **Step 1:** Write script.
- [ ] **Step 2:** Run against local dev environment.
- [ ] **Step 3:** Commit the script:
  ```
  git add backend/scripts/enrich_persona.py
  git commit -m "chore(persona): script to enrich persona with Vidysea/AIOS/HUNT projects"
  ```

---

### Task E2: Full test suite + smoke

- [ ] **Step 1:** Full backend suite:
  ```
  docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
  ```
  Expect ≥ **83 prior + ~30 new = 113 passed** (counts may vary ±3).

- [ ] **Step 2:** Live smoke with real Naukri test (after manually refreshing cookies via `scripts/refresh_cookies.py naukri`):
  ```
  docker compose up -d
  # Manually post a dummy job listing OR use a real low-priority one
  curl -X POST http://localhost:8005/submit/run \
    -H 'Content-Type: application/json' \
    -d '{"target_total_today": 3}' \
    -b cookies.txt
  ```
  Verify 1-3 Applications appear in `GET /submit/applications` with `status="submitted"` and a confirmation screenshot.

- [ ] **Step 3:** `docker compose down`.

---

### Task E3: README update + tag

- [ ] **Step 1:** Update `README.md` status table:
  ```
  | **SP-12** Multi-platform + Tier-routed submit | ✅ Tagged `sp12-multiplatform-submit` | 5 T1 platforms (Naukri/Indeed/Wellfound/Foundit/LinkedIn), tier router, top-50 blacklist, safety rails, daily orchestrator; 113/113 tests green |
  ```
- [ ] **Step 2:** Add SP-13 placeholder row: `📋 To plan — T2 form-fill (Workday/Greenhouse/Lever/Ashby/YC WaaS) + T3 warm-DM via linkedin-mcp`.
- [ ] **Step 3:** Tag:
  ```
  git tag -a sp12-multiplatform-submit -m "SP-12 complete: 5 T1 platforms + tier router + safety rails + daily orchestrator"
  git add README.md
  git commit -m "docs(readme): mark SP-12 complete, SP-13 next"
  ```

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 113 passed
- [ ] `POST /submit/run` submits 1-3 real applications successfully across at least 2 platforms in smoke test
- [ ] `data/STOP` file presence halts all submits within ≤30 seconds of detection
- [ ] Kill-switch via API halts submits for the affected user only
- [ ] Per-platform daily caps enforced atomically across concurrent runs (verified via stress test)
- [ ] Active-hours windowing respected (verified via freezegun unit tests + manual check)
- [ ] Blacklisted company (e.g. Anthropic) never reaches a T1 submitter — always SKIP with `blacklisted_pending_t3` reason
- [ ] Critic verdict < 0.80 always blocks submit; ≥ 0.80 + "pass" allows
- [ ] Style guard catches "as an AI"-class phrases in screening answers; retry once, fallback to canned answer
- [ ] Cockpit `/cockpit` page shows live submit events with 8 new kinds
- [ ] `/submit` page renders rate-limit table, kill-switch toggle, application history
- [ ] Persona enriched with Vidysea/AIOS/HUNT entries — verified via `GET /persona`

---

## Risks & mitigations (carry-over from spec section 12)

| Risk | Mitigation |
|---|---|
| LinkedIn account ban | 25/day hard cap, real cookies via `scripts/refresh_cookies.py`, humanlike delays, headed browser, captcha → 24h pause |
| Recruiters detect AI content | Existing CriticAgent + new style guard |
| Captcha lockout | Per-platform 24h auto-pause via rate-limit double-decrement on `status="captcha"` |
| Blacklist mistakenly auto-applied | Hardcoded seed + global override at tier router (gate before submitter is even loaded) |
| Stale cookies → silent failure | 30-day staleness check raises `CookiesStale` before any submission attempt |

---

## Open questions (resolve during implementation)

- **Naukri / Foundit single-vs-multi-page apply** — confirm during real DOM inspection in C1, C4
- **LinkedIn Recruiter-question multi-page** — Wikipedia of platform quirks; resolve in C5 by recording 3-5 sample flows
- **Confirmation screenshot storage** — local for v1 (`data/screenshots/{user_id}/{job_id}.png`); S3 later
- **Concurrency**: SP-12 runs sequentially per-user. Parallel users OK (per-user rate-limit isolation). Cross-user parallelism for the cron deferred to SP-15 ops hardening.
