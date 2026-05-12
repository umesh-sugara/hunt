# Vendor Pull + HUNT Quality Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish a passing test baseline for HUNT's existing SP-12 submit/ code, then clone the 5 global OSS job-application repos (+ India-specific search) into `D:/hunt/vendor/<repo>/` individual folders with per-repo audit notes — setting the stage for a later hybrid build (SP-12.2 port phase, separate plan).

**Architecture:** Two parallel tracks. Track 1 (Phase A) runs the existing pytest suite under `backend/tests/test_submit_*.py` to surface what actually works vs. what was written-but-never-executed; failures get triaged into fix-now (small) vs. defer-to-followup (large). Track 2 (Phases B–C) clones each OSS repo into its own gitignored folder under `D:/hunt/vendor/`, then produces a one-page `AUDIT_<repo>.md` per repo identifying high-value surface code (selectors, prompts, form-flow heuristics) for the future port. Phase D is an explicit handoff to a separate hybrid-port plan — no implementation in this plan.

**Tech Stack:** Python 3.13 + pytest 8.x (HUNT backend), git CLI (clone --depth 1), Bash/PowerShell. No new runtime dependencies — vendor/ is read-only inspection only; nothing gets pip-installed from it in this plan.

---

## File Structure

**New files (created by this plan):**

```
D:/hunt/
├── .gitignore                                 # Modified: add /vendor/
├── vendor/                                    # NEW directory (gitignored)
│   ├── ApplyPilot/                            # git clone target
│   ├── Jobs_Applier_AI_Agent_AIHawk/          # git clone target
│   ├── career-ops/                            # git clone target
│   ├── ResumeFlow/                            # git clone target
│   ├── linkedin-mcp-server/                   # git clone target
│   ├── india/                                 # Tier-2 search results land here
│   │   └── INDIA_SEARCH.md                    # NEW: search log + decisions
│   ├── AUDIT_ApplyPilot.md                    # NEW
│   ├── AUDIT_Jobs_Applier_AI_Agent_AIHawk.md  # NEW
│   ├── AUDIT_career-ops.md                    # NEW
│   ├── AUDIT_ResumeFlow.md                    # NEW
│   ├── AUDIT_linkedin-mcp-server.md           # NEW
│   └── README.md                              # NEW: vendor/ purpose + rules
├── docs/superpowers/baselines/
│   └── 2026-05-12-submit-test-baseline.md     # NEW: Phase A test report
└── LICENSE-NOTICES.md                         # NEW: attribution stub (filled in port phase)
```

**Existing files (read-only here, may be referenced):**

- `D:/hunt/backend/tests/test_submit_*.py` — 11 SP-12 test modules; Phase A runs these
- `D:/hunt/backend/src/hunt/submit/` — 22 SP-12 source files; Phase A may patch obvious failures
- `D:/hunt/docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md` — the future hybrid-build plan; this plan feeds it

---

## Task 1: Add `vendor/` to .gitignore (prevents huge clones from polluting HUNT git status)

**Files:**
- Modify: `D:/hunt/.gitignore`

- [ ] **Step 1: Read current .gitignore Python section to find insertion point**

Run: `grep -n "Python" D:/hunt/.gitignore`
Expected: line number of the `# ── Python ──` section header.

- [ ] **Step 2: Add the `vendor/` rule under a new section**

Edit `D:/hunt/.gitignore`. Add a new section directly above the `# ── Python ──` section header:

```gitignore
# ── Vendor (OSS clones for audit, never pip-installed from here) ──
/vendor/
!/vendor/AUDIT_*.md
!/vendor/INDIA_*.md
!/vendor/README.md
```

The `!/vendor/AUDIT_*.md` re-includes our audit notes (they DO belong in git); `/vendor/` itself excludes the clones.

- [ ] **Step 3: Verify the ignore rule works**

Run: `git -C D:/hunt check-ignore -v vendor/ApplyPilot/README.md vendor/AUDIT_ApplyPilot.md`
Expected output: first path is ignored (matches `/vendor/`), second is NOT ignored (matches `!/vendor/AUDIT_*.md`).

- [ ] **Step 4: Commit**

```bash
cd /d/hunt && git add .gitignore && git commit -m "chore(vendor): gitignore /vendor/ clones, keep AUDIT_*.md tracked"
```

---

## Task 2: Phase A — run the existing submit/ test suite and capture a baseline

**Files:**
- Create: `D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md`

- [ ] **Step 1: Make sure the baselines directory exists**

Run: `mkdir -p D:/hunt/docs/superpowers/baselines`
Expected: silent success (or "already exists" — fine).

- [ ] **Step 2: Run the full submit/ test slice and capture output**

Run from `D:/hunt/backend`:

```bash
cd /d/hunt/backend && python -m pytest tests/test_submit_*.py -v --tb=short 2>&1 | tee ../docs/superpowers/baselines/2026-05-12-submit-pytest-raw.txt
```

Expected: pytest output for all 11 `test_submit_*.py` modules. **Do not panic at failures — capturing them is the goal of this phase.**

- [ ] **Step 3: Tally pass/fail per module**

Run:
```bash
grep -E "^(PASSED|FAILED|ERROR|tests/test_submit)" D:/hunt/docs/superpowers/baselines/2026-05-12-submit-pytest-raw.txt | head -100
```

Note the totals at the bottom of the pytest summary line (e.g., `X passed, Y failed in Zs`). Write these down — they go into the report.

- [ ] **Step 4: Write the baseline report**

Create `D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` with this exact structure (fill in the actual numbers and per-module names from step 3):

```markdown
# SP-12 submit/ test baseline — 2026-05-12

**Status:** First-ever full run of the submit/ test slice. Code was written across SP-12 and SP-12.1 but never executed end-to-end as a suite.

## Headline

- Total tests collected: <N>
- Passed: <P>
- Failed: <F>
- Errors (collection-time): <E>
- Skipped: <S>
- Wall time: <T>s

## Per-module result

| Module | Pass | Fail | Error | Notes |
|---|---|---|---|---|
| test_submit_api.py | | | | |
| test_submit_blacklist.py | | | | |
| test_submit_kill_switch.py | | | | |
| test_submit_orchestrator.py | | | | |
| test_submit_platforms.py | | | | |
| test_submit_playwright_session.py | | | | |
| test_submit_rate_limiter.py | | | | |
| test_submit_scheduler.py | | | | |
| test_submit_screening_qa.py | | | | |
| test_submit_style_guard.py | | | | |
| test_submit_tier_router.py | | | | |

## Failures — triage

For each FAIL/ERROR, one row:

| Test | Failure summary (first line of traceback) | Triage |
|---|---|---|

Triage values:
- `fix-now-small` — clear typo / import / fixture bug, fix in Task 3 below
- `defer-followup` — needs design change or real network; file as a separate plan
- `expected-no-creds` — needs Mongo/Playwright that isn't running locally; not a real failure

## Conclusion

One-paragraph honest answer to: "Is the SP-12 submit/ slice trustworthy enough to layer vendor ports on top of?"
```

- [ ] **Step 5: Commit**

```bash
cd /d/hunt && git add docs/superpowers/baselines/ && git commit -m "test(submit): baseline of SP-12 submit/ test slice as of 2026-05-12"
```

---

## Task 3: Phase A — fix the `fix-now-small` failures (and only those)

**Files:**
- Modify: whichever `D:/hunt/backend/src/hunt/submit/**.py` or `D:/hunt/backend/tests/test_submit_*.py` files the triage in Task 2 surfaced

This task is intentionally bounded. Only fix failures Task 2 marked `fix-now-small` (typos, imports, fixture wiring). Anything bigger is deferred — write a one-line note in the baseline file's "Conclusion" section instead and move on. The goal of Phase A is a clear-eyed snapshot, not a rewrite.

- [ ] **Step 1: List the `fix-now-small` failures from the baseline**

Re-read `D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` and write the list of tests marked `fix-now-small` here as todos. If there are zero, skip to step 4.

- [ ] **Step 2: For each test, re-run it in isolation to see the full traceback**

Run (substituting the failing test name):
```bash
cd /d/hunt/backend && python -m pytest tests/test_submit_<module>.py::<test_name> -v --tb=long
```
Expected: full traceback. Make the minimal change that fixes it. **Do not refactor surrounding code.** Do not "while I'm here" anything.

- [ ] **Step 3: Verify the fix is local — re-run the whole submit slice**

Run:
```bash
cd /d/hunt/backend && python -m pytest tests/test_submit_*.py 2>&1 | tail -20
```
Expected: the previously-failing `fix-now-small` tests now pass, AND no previously-passing test went red. If a previously-passing test went red, REVERT your change and re-triage the failure as `defer-followup`.

- [ ] **Step 4: Update the baseline file's headline numbers + Conclusion**

Edit `D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` so the Headline section now reflects the post-fix totals. Append a "Fixed in Task 3" subsection listing each fix in one line:

```markdown
## Fixed in Task 3 (small fixes only)

- `test_submit_blacklist.py::test_seed_loads` — import path was `hunt.submit.blacklist_seed` should be `hunt.submit.safety.blacklist_seed`. Fixed.
- ...
```

If nothing was fixable, write: "No `fix-now-small` failures — all failures triaged to follow-up."

- [ ] **Step 5: Commit**

```bash
cd /d/hunt && git add backend/ docs/ && git commit -m "fix(submit): small typo/import fixes surfaced by 2026-05-12 baseline"
```

If nothing was fixable, skip the commit (no empty commits).

---

## Task 4: Create `vendor/` directory with a README explaining its rules

**Files:**
- Create: `D:/hunt/vendor/README.md`

- [ ] **Step 1: Create the vendor directory**

Run: `mkdir -p D:/hunt/vendor/india`
Expected: silent success.

- [ ] **Step 2: Write the README**

Create `D:/hunt/vendor/README.md` with this exact content:

```markdown
# vendor/

OSS repositories cloned for **inspection and audit**, not for runtime import.

## Rules

1. **Read-only.** Nothing in `vendor/<repo>/` is pip-installed, imported, or modified.
   We extract specific files (selectors, prompts, adapters) and PORT them into
   `backend/src/hunt/` under our own module tree, attributed via `LICENSE-NOTICES.md`.

2. **Gitignored.** The clones themselves are gitignored (see root `.gitignore`).
   Only `AUDIT_*.md`, `INDIA_*.md`, and this README are tracked. This keeps `git status`
   readable and prevents accidentally committing huge upstream histories.

3. **Pinned by clone.** All clones use `--depth 1`. If we need a specific commit later,
   record it in the corresponding `AUDIT_*.md`.

4. **License compatibility.** All Tier-1 repos are MIT. India-specific clones must have
   their license checked and recorded in `INDIA_SEARCH.md` before any porting.

## Layout

- `<RepoName>/` — `git clone --depth 1` of an upstream OSS repo
- `AUDIT_<RepoName>.md` — our one-page audit: what's there, what's high-value, what to port
- `india/` — Tier-2 India-platform repos and the search log
- `LICENSE-NOTICES.md` lives at the repo root and aggregates attribution across all ports

## Related plans

- `docs/superpowers/plans/2026-05-12-vendor-pull-and-quality-baseline.md` (this plan)
- `docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md` (the port that consumes this)
- `docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` (the test baseline that justifies it)
```

- [ ] **Step 3: Commit**

```bash
cd /d/hunt && git add vendor/README.md && git commit -m "docs(vendor): add vendor/ README with read-only inspection rules"
```

---

## Task 5: Phase B — clone the 5 Tier-1 global OSS repos

**Files:**
- Create: `D:/hunt/vendor/ApplyPilot/` (clone)
- Create: `D:/hunt/vendor/Jobs_Applier_AI_Agent_AIHawk/` (clone)
- Create: `D:/hunt/vendor/career-ops/` (clone)
- Create: `D:/hunt/vendor/ResumeFlow/` (clone)
- Create: `D:/hunt/vendor/linkedin-mcp-server/` (clone)

Each clone is one step so the next step can react to its failure. `--depth 1` keeps each clone small (~10-50MB instead of GB). If a clone 404s (e.g., AIHawk DMCA), fall through to the documented fork.

- [ ] **Step 1: Clone ApplyPilot**

Run:
```bash
cd /d/hunt/vendor && git clone --depth 1 https://github.com/Pickle-Pixel/ApplyPilot.git
```
Expected: `Receiving objects: 100%... done.` and `D:/hunt/vendor/ApplyPilot/` exists.
On 404: try `https://github.com/PicklePixel/ApplyPilot.git` (no hyphen) as fallback. If still 404, note it in INDIA_SEARCH.md-style log and continue.

- [ ] **Step 2: Clone Jobs_Applier_AI_Agent_AIHawk**

Run:
```bash
cd /d/hunt/vendor && git clone --depth 1 https://github.com/feder-cr/Jobs_Applier_AI_Agent_AIHawk.git
```
Expected: clone succeeds.
On 404 (DMCA): try the known fork `https://github.com/feder-cr-Jobs/Auto_Jobs_Applier_AIHawk.git`. Document which one actually worked in the corresponding AUDIT file.

- [ ] **Step 3: Clone career-ops**

Run:
```bash
cd /d/hunt/vendor && git clone --depth 1 https://github.com/santifer/career-ops.git
```
Expected: clone succeeds.

- [ ] **Step 4: Clone ResumeFlow**

Run:
```bash
cd /d/hunt/vendor && git clone --depth 1 https://github.com/Ztrimus/ResumeFlow.git
```
Expected: clone succeeds. (If repo was renamed to `job-llm`, try that as fallback.)

- [ ] **Step 5: Clone linkedin-mcp-server**

Run:
```bash
cd /d/hunt/vendor && git clone --depth 1 https://github.com/stickerdaniel/linkedin-mcp-server.git
```
Expected: clone succeeds.

- [ ] **Step 6: Verify all 5 clones exist and confirm none were accidentally git-added**

Run:
```bash
ls D:/hunt/vendor/ && echo "---" && cd /d/hunt && git status --short | grep -E "vendor/" || echo "GOOD: vendor/ properly gitignored"
```
Expected: 5 directories listed, plus `india/` and `README.md`. The git status check must print `GOOD: vendor/ properly gitignored` (i.e., no `??` entries inside vendor/ except the AUDIT/README files).

If anything inside vendor/ shows up in `git status` other than `vendor/AUDIT_*.md` or `vendor/README.md`, revisit Task 1 — the gitignore rule is wrong.

- [ ] **Step 7: Commit (this is just the lockfile-style record that step 6 passed; no code changes)**

No commit needed — clones are gitignored. Just confirm via:
```bash
cd /d/hunt && git status --short
```
Expected: clean working tree (other than the AUDIT files we'll create in Task 7).

---

## Task 6: Phase B — Tier-2 India-platform search

**Files:**
- Create: `D:/hunt/vendor/india/INDIA_SEARCH.md`

Tier-1 global repos are US/global-first and cover LinkedIn / Indeed / Wellfound / Glassdoor / Workday. The NCR job hunt also needs Naukri / Foundit / Cutshort / Instahyre / Hirect. Expected outcome: most have no usable OSS; we document the search itself so future-us doesn't redo it.

- [ ] **Step 1: Create the search log file with the queries we'll run**

Create `D:/hunt/vendor/india/INDIA_SEARCH.md`:

```markdown
# India-platform OSS search log — 2026-05-12

Tier-1 global repos don't cover Indian job platforms. This file logs the search itself
so it's auditable and not redone.

## Search queries

Run each at https://github.com/search?type=repositories and record the top result(s):

| Query | Top result (URL) | Stars | Last updated | Verdict |
|---|---|---|---|---|
| `naukri auto apply` | | | | |
| `naukri easy apply` | | | | |
| `naukri bot python` | | | | |
| `naukri bot playwright` | | | | |
| `foundit auto apply` | | | | |
| `monster india apply bot` | | | | |
| `hirect auto apply` | | | | |
| `cutshort apply` | | | | |
| `instahyre apply` | | | | |

Verdict values:
- `clone` — usable quality, MIT/Apache, cloned to `vendor/india/<repo>/`
- `note-only` — exists but stale/unmaintained; URL recorded, not cloned
- `none` — no usable result; build from scratch when we tackle this platform

## Per-platform decision

| Platform | Decision | Reason |
|---|---|---|
| Naukri | | |
| Foundit | | |
| Cutshort | | |
| Instahyre | | |
| Hirect | | |
```

- [ ] **Step 2: Actually run the searches via WebSearch (or the user's browser)**

For each query in the table, search and fill in the row. Five-minute scan per platform; don't go deep. If a top result has >50 stars AND was updated in the last 18 months AND has a permissive license, mark `clone`. Otherwise `note-only` or `none`.

- [ ] **Step 3: Clone any `clone`-verdict repos**

For each row marked `clone`, run:
```bash
cd /d/hunt/vendor/india && git clone --depth 1 <URL>
```
Record the resolved directory name in the per-platform decision table.

- [ ] **Step 4: Commit the search log (it's tracked, see Task 1 gitignore allowlist)**

```bash
cd /d/hunt && git add vendor/india/INDIA_SEARCH.md && git commit -m "docs(vendor): India-platform OSS search log + decisions (2026-05-12)"
```

---

## Task 7: Phase C — write one AUDIT file per cloned repo

**Files:**
- Create: `D:/hunt/vendor/AUDIT_ApplyPilot.md`
- Create: `D:/hunt/vendor/AUDIT_Jobs_Applier_AI_Agent_AIHawk.md`
- Create: `D:/hunt/vendor/AUDIT_career-ops.md`
- Create: `D:/hunt/vendor/AUDIT_ResumeFlow.md`
- Create: `D:/hunt/vendor/AUDIT_linkedin-mcp-server.md`

Each audit is intentionally short (1 page). It answers: what's there, what's high-value, what's NOT applicable, what's the license, what should we port. The future hybrid-port plan reads these to decide ordering.

The template is identical across repos. Do each repo as its own step so we can pause and review between them.

- [ ] **Step 1: Read the AUDIT template once and pin it**

Template (copy this verbatim for each repo, replacing `<RepoName>` and filling in the body):

```markdown
# AUDIT — <RepoName>

**Date:** 2026-05-12
**Upstream:** <full clone URL>
**Resolved commit:** <output of `git -C vendor/<RepoName> rev-parse HEAD`>
**License:** <from LICENSE file>
**Star count at clone time:** <approx>
**Last commit on default branch:** <date>

## What's there

Three- to five-line summary of the repo's purpose and top-level layout.
Run `ls vendor/<RepoName>/` and `tree -L 2 vendor/<RepoName>/ | head -40` to inform this.

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `<path>` | selector-config / prompt / adapter / config | <one sentence> |

Aim for 3-8 rows. If fewer than 3, the repo isn't worth porting from — say so in Conclusion.

## What's NOT applicable

Bulleted list of subsystems we will NOT port (their UI, their orchestrator, their auth,
their DB schema, etc.). This is as important as the high-value list — it prevents scope creep
in the port phase.

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| `<vendor path>` | `backend/src/hunt/<our path>` | S / M / L |

## Risks

- 1-3 bullets: upstream maintenance health, license edge cases (e.g., screenshots/binaries
  in a repo with a permissive code license), known DMCA/legal history, anything else.

## Conclusion

One paragraph: is this worth porting from? If yes, what's the single highest-leverage piece?
```

- [ ] **Step 2: Write AUDIT_ApplyPilot.md**

Inspect:
```bash
ls D:/hunt/vendor/ApplyPilot/ && cat D:/hunt/vendor/ApplyPilot/README.md 2>&1 | head -60 && cat D:/hunt/vendor/ApplyPilot/LICENSE 2>&1 | head -5
```
Then write `D:/hunt/vendor/AUDIT_ApplyPilot.md` per template. Specifically look for:
- Workday portal selector configs (any file with `workday` in its name, especially `.json` or `.yaml`)
- JobSpy wrapper / scrapers
- Career-site adapters (one file per company)

- [ ] **Step 3: Write AUDIT_Jobs_Applier_AI_Agent_AIHawk.md**

Inspect:
```bash
ls D:/hunt/vendor/Jobs_Applier_AI_Agent_AIHawk/ && cat D:/hunt/vendor/Jobs_Applier_AI_Agent_AIHawk/README.md 2>&1 | head -60
```
Then write the audit. Specifically look for:
- LinkedIn Easy Apply flow file
- Screening-question answer prompts / templates
- Field detection heuristics (how they identify "Years of experience?", "Are you authorized?", etc.)
- Indeed Easy Apply flow

- [ ] **Step 4: Write AUDIT_career-ops.md**

Inspect:
```bash
ls D:/hunt/vendor/career-ops/ && cat D:/hunt/vendor/career-ops/README.md 2>&1 | head -60
```
Then write the audit. Specifically look for:
- Claude Code skill files (any `.md` under a `skills/` directory)
- A-F rubric files
- Playwright orchestration patterns

- [ ] **Step 5: Write AUDIT_ResumeFlow.md**

Inspect:
```bash
ls D:/hunt/vendor/ResumeFlow/ && cat D:/hunt/vendor/ResumeFlow/README.md 2>&1 | head -60
```
Then write the audit. Specifically look for:
- `.docx` generation patterns (any python-docx usage)
- Cover letter Jinja2 templates
- LaTeX/YAML resume engines they wrap (RenderCV? rendercv-yaml?)

- [ ] **Step 6: Write AUDIT_linkedin-mcp-server.md**

Inspect:
```bash
ls D:/hunt/vendor/linkedin-mcp-server/ && cat D:/hunt/vendor/linkedin-mcp-server/README.md 2>&1 | head -60
```
Then write the audit. Specifically look for:
- Auth flow (cookie / OAuth / scraping)
- Which read APIs are exposed (profiles, search, messaging)
- Compare-and-contrast vs the Claude-in-Chrome path we already use

- [ ] **Step 7: If Task 6 cloned India-platform repos, write one AUDIT file each**

For each clone under `vendor/india/`, create `vendor/AUDIT_<repo>.md` per the same template.
If zero India repos were clone-grade, skip this step.

- [ ] **Step 8: Commit all audit files in one commit**

```bash
cd /d/hunt && git add vendor/AUDIT_*.md vendor/india/AUDIT_*.md 2>/dev/null; git commit -m "docs(vendor): per-repo AUDIT files for 5 Tier-1 + India clones"
```

---

## Task 8: Create stub LICENSE-NOTICES.md (filled in during the port phase)

**Files:**
- Create: `D:/hunt/LICENSE-NOTICES.md`

This file gets fleshed out when we actually port code in SP-12.2. We create the stub now so the file exists at a stable path and the port phase doesn't need to invent a location.

- [ ] **Step 1: Write the stub**

Create `D:/hunt/LICENSE-NOTICES.md`:

```markdown
# Third-Party Attribution

HUNT ports specific files from the OSS repos listed below. Each entry lists the
upstream repo, its license, the resolved commit hash at port time, and the
specific files in `backend/src/hunt/` that contain ported code.

This file is updated during port operations, NOT during inspection-only clones.
For the inspection clones themselves, see `vendor/AUDIT_*.md`.

## Ports

_None yet — port phase begins in SP-12.2 (see `docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md`)._

<!-- Template for future entries:

### <RepoName>

- Upstream: <URL>
- License: MIT (see `vendor/<RepoName>/LICENSE`)
- Resolved commit: <SHA>
- Ported files:
  - `vendor/<RepoName>/<path>` → `backend/src/hunt/<destination>` (Task <N> of SP-12.2)

-->
```

- [ ] **Step 2: Commit**

```bash
cd /d/hunt && git add LICENSE-NOTICES.md && git commit -m "docs: add LICENSE-NOTICES.md stub for SP-12.2 port-phase attribution"
```

---

## Task 9: Phase D handoff — update the SP-12.2 plan to reference this baseline

**Files:**
- Modify: `D:/hunt/docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md`

The existing SP-12.2 plan assumes "clone then port." This plan splits "clone" off into its own phase (now done) and creates the test baseline that justifies the port. SP-12.2's "Phase A — Clone + isolate" is now redundant; we link to this plan instead so an executor doesn't double-clone.

- [ ] **Step 1: Read the current SP-12.2 plan's "Phase A — Clone + isolate" section**

Read `D:/hunt/docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md` and locate the `### Phase A — Clone + isolate (30 min)` heading.

- [ ] **Step 2: Replace that section's body with a backlink**

Replace the body of `### Phase A — Clone + isolate (30 min)` (everything between that heading and the next `### Phase B` heading) with:

```markdown
**Status:** ✅ Done in `docs/superpowers/plans/2026-05-12-vendor-pull-and-quality-baseline.md` (Tasks 5–6).
Clones live at `D:/hunt/vendor/<repo>/` and are gitignored. Per-repo audits are in
`vendor/AUDIT_*.md`. The HUNT-side test baseline (justifying why we're porting at all)
is in `docs/superpowers/baselines/2026-05-12-submit-test-baseline.md`.

Resume reading at Phase B below — the clones are already on disk.
```

Keep the `### Phase A — Clone + isolate (30 min)` heading line as-is (the link from the SP-12.2 intro still resolves).

- [ ] **Step 3: Commit**

```bash
cd /d/hunt && git add docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md && git commit -m "docs(sp12.2): point Phase A at the completed vendor-pull baseline plan"
```

---

## Task 10: Final verification — everything this plan promised is on disk and tracked correctly

- [ ] **Step 1: Verify tracked files**

Run:
```bash
cd /d/hunt && git log --oneline -10 && echo "---" && git ls-files | grep -E "(vendor/|baselines/|LICENSE-NOTICES)" | sort
```
Expected:
- Recent commits include: gitignore vendor rule, baseline report, vendor README, India search log, audit files, LICENSE-NOTICES stub, SP-12.2 plan backlink.
- `git ls-files` shows: `LICENSE-NOTICES.md`, `vendor/README.md`, `vendor/AUDIT_*.md`, `vendor/india/INDIA_SEARCH.md`, `docs/superpowers/baselines/2026-05-12-submit-test-baseline.md`.
- `git ls-files` does NOT show anything under `vendor/<RepoName>/` (e.g., `vendor/ApplyPilot/README.md` must NOT appear).

- [ ] **Step 2: Verify untracked-but-on-disk clones**

Run:
```bash
ls D:/hunt/vendor/ && echo "---" && du -sh D:/hunt/vendor/*/ 2>&1 | head -10
```
Expected: 5 Tier-1 directories (plus any India clones), plus `india/`, `README.md`, and the `AUDIT_*.md` files. Sizes should be 5MB–200MB per clone.

- [ ] **Step 3: Verify the test baseline file is non-empty and has numbers**

Run:
```bash
grep -E "(Total tests|Passed:|Failed:)" D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md
```
Expected: three lines printed with actual numbers, not placeholders.

- [ ] **Step 4: Tag this milestone**

Run:
```bash
cd /d/hunt && git tag -a sp12.2-vendor-pull-done -m "Vendor clones + AUDIT files on disk; SP-12 test baseline captured (2026-05-12)"
```
Expected: tag created. (Do not push — local-only milestone marker.)

---

## Anti-goals (what this plan does NOT do)

- ❌ Port any code from `vendor/` into `backend/src/hunt/` — that's the SP-12.2 port phase, separate plan.
- ❌ Rewrite or restructure the existing SP-12 `submit/` code beyond `fix-now-small` typo/import fixes.
- ❌ Pip-install anything from `vendor/`. The clones are inspection-only.
- ❌ Push the milestone tag, commit secrets, or commit anything large from `vendor/`.
- ❌ Decide between RenderCV vs. python-docx for the resume engine — that's a separate decision driven by the ResumeFlow audit's findings.

## Success criteria

- [ ] `D:/hunt/.gitignore` has the `/vendor/` rule and re-include rules for `AUDIT_*.md` etc.
- [ ] `D:/hunt/vendor/README.md` exists and explains the read-only-inspection rule.
- [ ] All 5 Tier-1 repos are cloned under `D:/hunt/vendor/<RepoName>/` (or documented if upstream is dead).
- [ ] `D:/hunt/vendor/india/INDIA_SEARCH.md` exists with filled-in search rows + per-platform decision.
- [ ] One `AUDIT_<RepoName>.md` exists per cloned repo (5+ files).
- [ ] `D:/hunt/docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` has real pass/fail numbers, per-module table, and a Conclusion paragraph.
- [ ] `D:/hunt/LICENSE-NOTICES.md` stub exists at repo root.
- [ ] SP-12.2 plan's Phase A points at this plan's outputs (no double-cloning later).
- [ ] `git status` is clean after Task 10; vendor clones are correctly gitignored.
- [ ] Tag `sp12.2-vendor-pull-done` exists locally.

## Risks

- **Upstream 404/DMCA.** AIHawk's original was DMCA'd; fork URLs are listed in Task 5. ApplyPilot may have moved orgs. Plan handles this inline (fallback URL + AUDIT note) rather than failing.
- **Disk usage.** Five clones at `--depth 1` typically total 100-500MB. Not large by 2026 standards but check `du -sh vendor/` if disk is tight.
- **`fix-now-small` scope creep.** Task 3 is intentionally bounded; do NOT refactor `submit/` while there. Defer big fixes to a separate followup plan.
- **Test baseline reveals a deep problem.** If Phase A shows the SP-12 `submit/` code is fundamentally broken (>50% fail, structural), pause Phase B–C and surface this to the user. Don't pile vendor work on a broken foundation. The baseline file's Conclusion section is where this is judged.
- **License surprise on an India clone.** If a Tier-2 India repo turns out to be GPL or unlicensed, mark it `note-only` in INDIA_SEARCH.md and DO NOT clone (or `git rm -r vendor/india/<repo>` if already cloned). Only MIT/Apache/BSD permissive licenses are usable for porting.

## Quoted user direction (2026-05-12)

> "point ye hai ki jo hume bnaya hai. uski quality testing nhi hui hai. issi directory k andar individual folder bnaa dete hai aur saare pull le lete hai. aur firr later ek hybrid one bnaaynge jo ki hmari problem ko aur better way mai solve krr de"

Translation: HUNT's quality hasn't been tested. Inside this same (HUNT) directory, create individual folders and pull all the repos. Later we'll build a hybrid that solves our problem better. This plan covers the "test + pull + audit" half. The hybrid-port half is SP-12.2.
