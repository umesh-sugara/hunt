# Manifest — cloud-routine
**Contract:** none (docs-lane: markdown only, no behaviour change)
**Goal task:** plan unit 3 (R4, R6)
**Date:** 2026-11-06
**Persona walk:** skip (no UI)
**Executor:** claude-opus-5-5 (maker-builder subagent)

## What changed
- routine/PROMPT.md (new) — the prompt Umesh pastes into a claude.ai cloud routine: clone github.com/umesh-sugara/hunt branch self-hunt, cd self-hunt, run `python -m selfhunt daily --open-issue`, stop on any error and say which step failed, never sign in/send/post/submit anything else, never touch another repo. Nothing was created online.
- README.md — new "Run it daily" section: local run, Windows Task Scheduler fallback command, cloud-routine steps (human), kill switch via `python -m selfhunt summary`.

## Verification scope
Policy-Version: proportional-verification/2026-10-19.17
Tier: docs-lane (markdown only; no code, config, hook or dependency touched)
Status: merged-no-check (docs-lane)

## Dry run from a fresh clone of the local repo (daily NOT run)
Commands:
```
git clone --branch self-hunt D:/hunt C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-dryrun-cr
cd C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-dryrun-cr/self-hunt
python -m pytest -q tests
python -m selfhunt summary
```
Output (clone HEAD a4c8fe4):
```
............................................                             [100%]
44 passed in 0.42s
{
  "leads": 0,
  "spend_inr": 0,
  "revenue_inr": 0,
  "days_running": 0,
  "milestone": "M0 (₹0 so far; next ₹1)",
  "kill_switch": false
}
```
The temporary clone was deleted afterwards.

## Note for the human
The routine prompt does not commit or push (the brief allows only the command and its issue). A fresh cloud clone therefore dedups only against the ledger committed on the branch.
