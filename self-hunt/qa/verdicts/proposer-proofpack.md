# Verdict — proposer-proofpack
Date: 2026-11-06 · Cycle checked: 0 · Mode A · Policy-Version: proportional-verification/2026-10-19.17 · Tier M · one checker, no dual check
Checked state: code 19f3c39 (selfhunt/, skills/, tests/ identical at HEAD 27a2c81; bound tree clean before and after). Diff base bb9e30e.

Check plan: (1) `python -m pytest -q tests` on the bound tree (task-directed; 71 tests, under 1 s); (2) CLI refusal run for C5; (3) step 4c diff read bb9e30e..HEAD against the manifest's What changed; (4) C1 truth check of all 17 facts against D:/hunt/data/resume/master.yaml (read-only); (5) own fabricated-claim probes against the guard (C3); (6) one falsifying edit per criterion in scratch copies under C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-chk/row-C*; (7) no network, no `--open-issue`.

VERDICT: PASS
SCOREBOARD: 6/6 criteria met, 0/0 invariants hold
TIER: M (new multi-file behaviour and a new CLI subcommand; stdlib only, no auth, migration, hooks/config/CI or dependency)

| Crit | Independent evidence | Falsifying edit (scratch copy) | before / after / restored |
|---|---|---|---|
| C1 | 17 facts F1-F17 all carry `master.yaml:L..` + key path. I read every cited line (24,32-36,43,51,52,59,60,69-72,73-76,77-80,83,87,89): each claim and number matches its line (e.g. F1 5+/10,000+/30+, F6 USD 1M/80 percent, F9 40 to 10, F11 96/96, F17 "4 years"). No pay, notice, legal name, phone or email appears. rank.py:10 `PROOF_PACK = proofpack.default_pack().keywords`; the hard-coded dict is gone | rank.py `(pack.keywords, _patterns(pack.keywords))` -> `(PROOF_PACK, _KW)` | green / red (assert 20 == 40, test_c1_rank_keywords_come_from_the_loaded_pack...) / green |
| C2 | proposer.py:62-79 compose: template + up to 3 facts matched on `ranked.why`, title cut to 12 words, no model or network call. My probe over 26 synthetic leads (30-word titles, all keywords): max 115 words, every draft guard-clean; sample lists facts F14,F6,F1 | proposer.py `TITLE_WORDS = 12` -> `400` | green / red (draft is None, AttributeError; see PROPOSED-ISSUE 1) / green |
| C3 | proposer.py:82-103 guard. My own drafts with a fabricated claim appended: "led 250 engineers" -> unsupported number 250; "99.9%" -> number + term; "$3M" -> number 3m; "Stripe", "Kubernetes", "Ex-Stripe" -> unsupported term (hyphen part caught); forged fact id F99 -> "cites unknown fact". Clean draft -> no problems | proposer.py `for num in sorted(_numbers(draft.text) - ok_nums):` -> `for num in []:` | green / red (`'unsupported number 5m' in [...]` fails, test_c3_guard_fails_a_draft_that_claims...) / green |
| C4 | digest.py:_drafts renders a collapsed block per lead, text through _cell (escapes, @ and # defanged, one line) then HTML-escaped; failed draft shows only "Draft withheld ... (reason)". pipeline.py:55-57 passes proposer output to render; trace gains drafts/withheld | digest.py `if draft.ok:` -> `if True:` | green / red ('Draft withheld' not in digest, test_c4_a_draft_that_fails_the_guard...) / green |
| C5 | Ran `python -m selfhunt mark 000000000000 sent` -> exit 1, stderr "lead id 000000000000 was never recorded as a lead". ledger.py:mark refuses unknown id, bad status, amount on non-won or <=0, repeated status; `won`+amount appends mark then revenue; `append` stays open-mode "a". test_c5 asserts summary revenue_inr 4500 | ledger.py `if lead_id not in self.seen_ids():` -> `if False:` | green / red (DID NOT RAISE LedgerError, test_c5_mark_refuses_an_id_never_recorded...) / green |
| C6 | grep: the only network library import in selfhunt/ is net.py (urllib.request); no POST, send, login, submit, subprocess or gh call in proofpack.py, proposer.py, ledger.py, rank.py or the diff of digest.py/pipeline.py. Unit 1's test_c7 scan stays green | proposer.py gains `import urllib.request` | green / red (`not <re.Match 'urllib'>` on proposer.py, test_c6_new_modules_name_no_network_library...) / green |

Full suite: bound tree `python -m pytest -q tests` -> 71 passed in 0.55 s (matches the maker). The six per-criterion Pre-check lines (9+4+3+4+5+2 = 27 tests) were identity-valid at 19f3c39 (HEAD adds only the manifest); I reran the whole directory instead because the task asked for it and it costs under 1 s.

Diff scope (4c): 10 files, all in the manifest's What changed. Removals: the PROOF_PACK dict in rank.py (declared; zapier, make.com, apify, airflow dropped as unevidenced, limit 4), the old _cell and render signatures (extended with defaults, old calls still work, 44 prior tests green). No function, export or test deleted. No file outside scope.

Test selection: adequate. Each Tests[Cn] line maps to a Pre-check command that covers it. Coverage notes (none a contract gap): C2's word-cap test goes red only because compose returns None on an oversized title, so the cap itself is held by TITLE_WORDS plus the fact-fit check and no test drives a draft above 150 words; no direct unit test of `Ledger.mark` for `dead`/`lost` amount refusal beyond the parametrized refusals.

FAILURES: none
CAPABILITY-COVERAGE: 6/6 rows reproduced (floor, one per criterion; same rows as the manifest, each single-hunk single-file; my copies were green before each edit)
LIVE-BROWSER: not-applicable (CLI and markdown only)
ISSUES-WRITTEN: none
EXECUTOR: claude-opus-5-5 (checker: claude-sonnet-5-5)
EXPLANATION: All six criteria are evidenced by tests I ran plus code read and my own probes; each falsification went red on the named test and back to green. The guard catches numerals, percentages, currency, capitalised and hyphen-hidden terms, but two classes pass it (spelled-out numbers, lowercase company names); neither is reachable by the deterministic generator and both sit outside the contract wording, so they are ledger candidates, not a FAIL.

PROPOSED-ISSUE: {"sev":"low","criterion":"C3","summary":"Guard (proposer.py:_NUM, capitalised-term rule) does not flag spelled-out numbers or lowercase names: a draft with 'I have ten years of experience and led forty people' or 'I also worked at netflix and stripe' returns no problems. Unreachable today (generator inserts only pack facts) but matters once a model or hand-edited drafter exists.","file":"selfhunt/proposer.py:90-103"}
PROPOSED-ISSUE: {"sev":"low","criterion":"C2","summary":"test_c2_a_very_long_lead_title... goes red when TITLE_WORDS is raised only because compose returns None (no fact fits), not because a >150-word draft is detected; the 150-word cap on a produced draft is untested end to end.","file":"tests/test_proposer.py"}
PROPOSED-ISSUE: {"sev":"low","criterion":"C5","summary":"Ledger.mark refuses a repeat of the latest status, so a lead marked 'won' without an amount cannot later be marked 'won --amount-inr N' to record revenue (ledger.py mark, repeated-status check). Usability gap; the append-only ledger gives no other way to add the revenue from the CLI.","file":"selfhunt/ledger.py:mark"}

Lint note: tick.mjs WARN over-cap is expected: mutations=6 is the 6-criterion floor (mutants=0 beyond it), and suite_runs=1 is the task-directed 0.55 s tests run.

Metrics: start=2026-11-06T07:41:44+05:30 end=2026-11-06T07:44:30+05:30 wall_min=5 agent_min=unavailable blocked_min=0 suite_runs=1 repeat_runs=0 mutations=6 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=300 mutants=0 defects_unit=0 defects_6c=0
