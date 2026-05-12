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

4. **License compatibility — not uniform.** Tier-1 clones use a mix:
   - MIT: career-ops, ResumeFlow
   - Apache-2.0: linkedin-mcp-server
   - **AGPL-3.0: ApplyPilot, Jobs_Applier_AI_Agent_AIHawk** (copyleft — derived works inherit AGPL)

   Per-repo license is recorded in each `AUDIT_<RepoName>.md`. Before porting code from
   any AGPL-3.0 clone, decide: (a) inspiration-only (read patterns, write fresh in HUNT),
   (b) extract non-code data (e.g., a JSON config of selectors with no creative threshold),
   or (c) accept HUNT becoming AGPL. India-specific clones must have their license
   recorded in `INDIA_SEARCH.md` before any porting.

## Layout

- `<RepoName>/` — `git clone --depth 1` of an upstream OSS repo
- `AUDIT_<RepoName>.md` — our one-page audit: what's there, what's high-value, what to port
- `india/` — Tier-2 India-platform repos and the search log
- `LICENSE-NOTICES.md` lives at the repo root and aggregates attribution across all ports

## Related plans

- `docs/superpowers/plans/2026-05-12-vendor-pull-and-quality-baseline.md` (this plan)
- `docs/superpowers/plans/2026-05-12-sp12.2-vendor-port-hybrid.md` (the port that consumes this)
- `docs/superpowers/baselines/2026-05-12-submit-test-baseline.md` (the test baseline that justifies it)
