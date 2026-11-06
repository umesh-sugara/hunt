# Verdict — ledger-scout-digest
Date: 2026-11-06 · Cycle checked: 0 · Mode A · Policy-Version: proportional-verification/2026-10-19.17 · Tier M · one checker, no dual check
Checked state: ed55b4a, `selfhunt/` and `tests/` clean (tests/test_daily_digest.py blob 9bb1ed8 = the maker's Pre-check identity)

Check plan: (1) run full suite on the bound tree; (2) read all 14 source files against C1-C7; (3) review test selection per criterion; (4) one falsifying edit per criterion in a scratch copy (`C:/Users/Lenovo/AppData/Local/Temp/claude/.../scratchpad/chk`), each run before / after / restored; (5) no live network, no `--open-issue`.

VERDICT: PASS
SCOREBOARD: 7/7 criteria met, 0/0 invariants hold
TIER: M (new multi-file stdlib CLI; no auth, migration, hooks/config/CI, or dependency added)

| Criterion | Independent evidence | Falsifying edit (scratch copy) | before / after / restored |
|---|---|---|---|
| C1 | `pytest -k test_c1`: 6 passed (matches maker Pre-check, same blob). Code read: models.py:64 id = sha1(source\|url)[:12]; pipeline.py:48 filters `led.seen_ids() - today_ids` | models.py id now hashes `source\|url\|title` | green / red (test_c1_lead_id_is_stable) / green |
| C2 | `-k test_c2`: 18 passed. filters.py:35-45 blocklist, gig signal (title/type/tags), salary, floors $100 / $25h | filters.py `HOURLY_FLOOR_USD` 25 -> 5 | green / red (test_c2_hourly_floor) / green |
| C3 | `-k test_c3`: 2 passed. rank.py:40-54 clamp 0-100, why, red_flags, MIN_SCORE, top N | rank.py sort key `-r.score` -> `r.score` | green / red (test_c3_rank_scores...) / green |
| C4 | `-k test_c4`: 5 passed. digest.py:54-55 zero state, :68 status line, :73-76 repo guard; pipeline.py:56-58 file = returned markdown; __main__.py:36 passes `res.markdown` as body | digest.py `ISSUE_REPO` -> `umeshsugara-ai/hunt` | green / red (test_c4_open_issue_refuses...) / green |
| C5 | `-k test_c5`: 8 passed. ledger.py:23-29 append-only, :58-65 summary + kill switch (revenue<=0 and (spend>=1000 or days>=60)) | ledger.py `ZERO_REVENUE_DAYS` 60 -> 600 | green / red (test_c5_kill_switch parametrize) / green |
| C6 | `-k test_c6`: 2 passed. pipeline.py:64-71 one trace line per run; rank.py:30-37 TokenBudget, :66-67 partial | pipeline.py trace `"sources": status` -> `{}` | green / red (test_c6_each_run_appends...) / green |
| C7 | `-k test_c7`: 3 passed. net.py:25-28 https + host allowlist, :34-39 redirect hops, :47 `method="GET"`; scan finds no urllib/socket outside net.py and no POST/smtplib | net.py `method="GET"` -> `"POST"` (no network opened) | green / red (test_c7_no_module_outside_net...) / green |

Full suite: bound tree `python -m pytest -q tests` -> 44 passed (0.25 s); scratch copy baseline 44 passed; after restoring all 7 edits 44 passed. Per-criterion counts 6+18+2+5+8+2+3 = 44, so no test is unclaimed. Every mutation left exactly 1 failure, in the cited test, so each criterion has a test that is sensitive to the behaviour (not only to the maker's own mutants; mine differ from the manifest's).

Test selection review: adequate for every changed behaviour (review-fix and re-review-fix paths each have a named test). Two small coverage notes, neither a contract gap: no test drives the CLI `--open-issue` path to show the body equals the digest (read confirms __main__.py:36); gambling/adult blocklist keys are only covered through the same loop as the edtech case.

FAILURES: none
CAPABILITY-COVERAGE: 7/7 rows reproduced (floor falsification, one per criterion); the maker's 15-row table not re-run row by row (floor only, .10 floor-only rule)
LIVE-BROWSER: not-applicable (CLI and markdown only; no UI paths changed)
ISSUES-WRITTEN: none

PROPOSED-ISSUE: {"sev":"low","criterion":"C5","summary":"Ledger.summary raises KeyError('ts') when any event line has a type but no ts (a hand-edited revenue/cost line), so `summary` and the kill-switch check crash; events() only requires 'type' (ledger.py:40) while summary reads e['ts'] (ledger.py:55). Reproduced in scratch copy: line {\"type\":\"revenue\",\"amount_inr\":5} -> KeyError 'ts'. Same class as the corrupt-line fix; direction: skip events without a parseable ts in summary, or require ts in events().","file":"selfhunt/ledger.py:55"}
PROPOSED-ISSUE: {"sev":"low","criterion":"C4","summary":"_cell does not neutralise backticks, '<' or '*'/'_' from feed text; GitHub sanitises raw HTML so this is cosmetic, but a title with an unmatched backtick can swallow the checklist code span. Add a test for the CLI --open-issue body equals digest file.","file":"selfhunt/digest.py:21"}

Over-cap note (lint WARN): mutations=7 is the floor of one per criterion, covered by the manifest's `mutant-cap-raise` line. suite_runs=10 is my own excess (1 bound-tree run + 9 in the scratch copy, full suite after each mutation, 0.3-0.8 s each); the -k run alone was enough. Process defect of the checker, no product impact.
EXECUTOR: claude-opus-5-5 (maker, inline) (checker: claude-sonnet-subagent)
EXPLANATION: All seven criteria are evidenced by the maker's offline tests, which I re-ran, and by one new falsifying edit each that turned exactly the covering test red and went green on restore. The two findings are outside the contract and non-blocking. The verdict file is written but not committed (the caller did not authorise a commit).
Metrics: start=2026-11-06T07:03:00+05:30 end=2026-11-06T07:15:00+05:30 wall_min=12 agent_min=unavailable blocked_min=0 suite_runs=10 repeat_runs=0 mutations=7 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=720 mutants=0 defects_unit=0 defects_6c=0
