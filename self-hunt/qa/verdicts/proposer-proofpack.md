# Verdict — proposer-proofpack
Date: 2026-11-06 · Cycle checked: 1 · Mode A (repair check) · Policy-Version: proportional-verification/2026-10-19.17 · Tier M · one checker, no dual check
Checked state: code 8bbc7f2 (manifest 1ee8c65; selfhunt/, skills/, tests/ identical at HEAD, bound tree clean before and after). Diff base 19f3c39 (cycle-0 PASS, verdict c06bd19, kept in git history; an earlier-cycle verdict, so replaced at this path, no .r rename).

Check plan: (1) `python -m pytest -q tests` on the bound tree; (2) CLI refusal run; (3) read the 19f3c39..8bbc7f2 diff of selfhunt/ and tests/ against the manifest; (4) judge the 3 changed assertions; (5) run the 14 new + 3 changed tests against the cycle-0 code (red-first); (6) my own probes in a scratch dir: fabricated-claim, lowercase-claim, company=None run_daily with sockets blocked, ledger and digest cases; (7) one falsifying edit per R-fix in a scratch copy under C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-chk1/; (8) no network, no `--open-issue`, no gh.

VERDICT: PASS
SCOREBOARD: 6/6 criteria met, 0/0 invariants hold; R1-R7 7/7 confirmed
TIER: M, unchanged (the 3 changed assertions are legitimate updates, not protected weakenings; no L trigger)

| Fix | Independent evidence | Falsifying edit (scratch copy) | before / after / restored |
|---|---|---|---|
| R1 (C2/C4) | `run_daily` with an ats lead `company=None`, sockets blocked: 1 lead, `<details>` present, no withheld; `propose()` on company=None returns an ok draft. pipeline.py `_draft` turns any exception into a withheld Draft naming the type only | pipeline.py `except Exception as exc` -> `except KeyboardInterrupt as exc` | green / red / green (test_c4_a_drafter_exception...) |
| R2 (C3) | guard allowed set is template + quoted title + cited facts; description/company gone. Probe: draft with " I led 250 engineers at Stripe, cutting cost 99.9%." -> unsupported number 250, number 99.9%, term stripe | proposer.py allowed list gains `ranked.lead.description` | green / red / green (test_c3_..._only_in_the_lead_description) |
| R3 (C3) | lowercase claim " i also shipped kubernetes clusters for netflix" -> "text differs from the template plus quoted title plus cited facts"; spelled-out " I have ten years of experience." also rejected (closes cycle-0 PROPOSED-ISSUE 1); mid-fact reword rejected; clean draft returns [] | proposer.py `if draft.text != _assemble(...)` -> `if False:` | green / red / green (test_c3_guard_rejects_lowercase...) |
| R4 (C5) | ledger with a title holding U+2028/U+2029/U+0085: `seen_ids()` still finds the lead | ledger.py `.split(chr(10))` -> `.splitlines()` | green / red / green (test_c5_ledger_finds_leads...) |
| R5 (C5) | won(500) -> lost -> won(500) and won(700): both refused "records revenue once", summary stays 500; won with no amount then `won --amount-inr 300` allowed once (total 800), a second refused | ledger.py `if amount_inr is not None and has_revenue:` -> `if False:` | green / red / green (test_c5_a_lead_records_revenue_once...) |
| R6 (C5) | won(500) appends exactly 1 line after the lead line (2 lines total); summary revenue 500 counted once; the old standalone `revenue` event shape still sums | ledger.py summary `e["type"] == "mark" and e.get("status") == "won"` -> `False` | green / red / green (test_c5_one_won_mark_with_an_amount...) |
| R7 (C4) | digest probe with title holding "````", "```", `<img onerror>`, @octo, #7: draft sits raw inside a 5-backtick fence (longer than the 4-run), mention and tag only inside the fence; table cell and the sources line show `&lt;img` / `&lt;a`; no truncation | digest.py `_fence(...)` -> fixed "```"; and `_cell` drops `_html_safe` | green / red / green for both (test_c4_digest_renders_each_draft_in_a_fence..., test_c4_digest_cells_and_status...) |
| C6 | grep: no network import outside net.py; `mark` CLI offline; unit-1 test_c7 stays green | proposer.py gains `import urllib.request` | green / red / green (test_c6_new_modules...) |

Red-first: 14 new tests plus the 3 changed ones, run against the cycle-0 selfhunt/ at 19f3c39 -> 17 failed, 24 passed; the 24 untouched cycle-0 tests stay green there. At 8bbc7f2: bound tree `python -m pytest -q tests` -> 85 passed in 0.74 s (matches the maker). `python -m selfhunt mark 000000000000 sent` -> exit 1, "never recorded as a lead".

Changed assertions (disclosure item, judged one by one): (a) test_c4_digest_shows_each_leads_draft_collapsed_and_neutralised: legitimate. R7 moves the draft from backslash-escaped text to a code fence; the new assertions still prove nothing live (@octocat, #7, <b>) exists outside the fence and the raw text is inside it; facts-used and template assertions untouched. (b) test_c5_mark_appends_one_event_...: legitimate. R6 defines the extra `revenue` event as the defect; the kinds list is shortened and a new assertion checks the won mark carries 4500; revenue and milestone assertions unchanged. (c) test_c5_mark_cli_writes_...: legitimate, same R6 reason; the 2500 revenue assertion unchanged. No test deleted, no tolerance loosened, no criterion weakened.

Diff scope (4c): 5 source files + the test file, all in the manifest's What changed. Removals: the standalone `revenue` append after a won mark, the `_cell(draft.text, 1500)` draft path, the lead description/company in the guard allow-list; each is declared as R2/R6/R7. Nothing else removed, no file outside scope.

Test selection: adequate. Every R-fix has a test that fails on the cycle-0 code and one falsifying edit that turns it red.

FAILURES: none
CAPABILITY-COVERAGE: 8/8 rows reproduced (R1-R7 plus C6; R7 has two edits; criteria changed this cycle C2, C3, C4, C5 each covered, C1 unchanged and still green)
LIVE-BROWSER: not-applicable (CLI and markdown only)
ISSUES-WRITTEN: none
EXECUTOR: claude-opus-5-5 (checker: claude-sonnet-5-5)
EXPLANATION: Each R-fix was confirmed by my own probes and by a scratch-copy edit that turned its test red and back to green; the three edited assertions are behaviour updates the review defined, so the tier stays M.

PROPOSED-ISSUE: {"sev":"low","criterion":"C2","summary":"The 150-word cap on a produced draft is still held indirectly (TITLE_WORDS plus the fact-fit loop in compose); no test drives compose to a near-150-word draft end to end. Carried from cycle 0.","file":"tests/test_proposer.py"}
PROPOSED-ISSUE: {"sev":"low","criterion":"C5","summary":"ledger.py summary(): the revenue line holds a run of spaces before `+ sum(...)` (a joined line); harmless but should be a tidy two-line expression.","file":"selfhunt/ledger.py:82"}

Lint note: tick.mjs WARN over-cap is expected. mutant-cap-raise: the task required one falsification per R-fix (R1-R7, 9 edits incl. R7's two and C6), each a single hunk; mutants=0 beyond them. suite_runs=1 is the task-directed 0.74 s tests run.

Metrics: start=2026-11-06T08:05:00+05:30 end=2026-11-06T08:20:00+05:30 wall_min=15 agent_min=unavailable blocked_min=0 suite_runs=1 repeat_runs=0 mutations=9 cycle=1 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=900 mutants=0 defects_unit=0 defects_6c=0 slow: red-first+falsification runs 6
