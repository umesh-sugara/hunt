# Manifest — proposer-proofpack
**Contract:** qa/contracts/proposer-proofpack.md
**Goal task:** plan unit 2
**Date:** 2026-11-06
**Fix cycle:** 0 of max 2
**Resume-reset:** unused
**Capability-redispatch:** 0
**Dual check:** no — no auth/tenancy surface and no production data write; no new network or send code (C6), drafts are plain text Umesh pastes himself
**Persona walk:** skip (CLI and markdown digest, no UI; umesh-reviewer reads the drafts in the issue body, which C4 renders)
**Issues addressed:** none
**Executor:** maker build subagent (claude-opus-5-5 per the managed handoff), edit-in-place on rank.py, digest.py, ledger.py, pipeline.py, __main__.py
**Executor rationale:** small stdlib-only modules; the tests were written first and failed on import before any implementation existed

## What changed
- skills/proof-pack/SKILL.md — 17 numbered fact lines, each with the master.yaml line range and YAML key path it comes from and its scoring keywords; pay, notice, legal name and contact fields are left out on purpose
- selfhunt/proofpack.py — loads and validates the pack (duplicate ids, bad weights, uncited sources and an empty pack raise ProofPackError); keywords take the highest weight any fact gives them
- selfhunt/proposer.py — deterministic draft (fixed template + up to 3 facts matching the lead's why-keywords, title cut to 12 words, at most 150 words, fact ids listed); guard rejects unknown or missing fact ids, over-long drafts, and any number or capitalised term (hyphen parts included) not in a used fact, the lead text or the template
- selfhunt/rank.py — PROOF_PACK now comes from the loaded pack; score() takes an optional pack. Zapier, Make, Apify and Airflow left the scorer: the resume does not evidence them
- selfhunt/digest.py — collapsed details block per lead (draft text neutralised like other feed text and HTML-escaped), failed drafts shown as "Draft withheld" with the reason; render() output is unchanged when no drafts are passed
- selfhunt/ledger.py — Ledger.mark(): sent/won/lost/dead, refuses an id never recorded as a lead, an amount on anything but won, an amount of 0 or less, and a repeat of the lead's latest status; won with an amount also appends a revenue event
- selfhunt/pipeline.py — drafts every ranked lead, passes them to the digest, adds drafts and withheld counts to the trace line
- selfhunt/__main__.py — `mark <lead-id> sent|won|lost|dead [--amount-inr N]`, exit 1 with the reason on stderr when refused
- tests/test_proposer.py — 27 tests, offline, no network

## Verification scope
Policy-Version: proportional-verification/2026-10-19.17
Tier: M — new multi-file behaviour and a new CLI subcommand; no L trigger (no auth, no data migration, no hooks/config/CI, no dependency added: stdlib only)
Round: 10 files, 6 criteria, est 20 min — build was one subagent pass; remaining steps are one checker over 27 offline tests plus 6 recorded falsifications
Base / checked state: base a4c8fe4 (unit 2 contract) → checked 19f3c39, clean tree for self-hunt/selfhunt, self-hunt/skills and self-hunt/tests
Gate answers: qa/gates/plan-approved.md — "Answered: accept all defaults (Q1–Q8), intent, spec and plan approved" (Umesh, 2026-11-06); Q3 (no LLM key) is why drafting is deterministic
mutant-cap-raise: the .8-4 floor alone is 6 (one per criterion, 6 criteria); no mutants beyond the floor
Affected tests / full-suite trigger: tests/test_proposer.py (27 tests, under 1 s) plus tests/test_daily_digest.py, which rank.py, digest.py, pipeline.py and ledger.py feed (44 tests, all still green); safe-fallback trigger: none (no conftest, no shared fixture outside tests/fixtures, no config)
Tests[C1]: test_c1_proof_pack_lists_numbered_facts_each_citing_a_resume_line, test_c1_every_fact_is_traceable_to_the_cited_resume_lines, test_c1_pack_leaves_out_pay_notice_name_and_contact_fields, test_c1_rank_keywords_come_from_the_loaded_pack_not_a_hard_coded_dict, test_c1_malformed_pack_lines_fail_loudly, test_c1_duplicate_ids_and_an_empty_pack_fail_loudly — pack shape, truth against the resume lines (skipped only if the resume file is absent), exclusions, scorer wiring, loader errors
Tests[C2]: test_c2_draft_is_at_most_150_words_and_lists_the_fact_ids_it_used, test_c2_draft_is_deterministic_and_uses_the_facts_that_match_the_lead, test_c2_a_very_long_lead_title_still_leaves_the_draft_within_150_words, test_c2_a_lead_that_matches_no_fact_gets_no_draft — word cap, fact ids, determinism, matching, no-match
Tests[C3]: test_c3_guard_fails_a_draft_that_claims_a_number_or_a_company_the_pack_lacks, test_c3_guard_passes_every_draft_generated_for_the_recorded_feeds, test_c3_guard_rejects_unknown_fact_ids_missing_ids_and_over_long_drafts — fabricated number, company and hyphen-hidden term fail; real drafts pass
Tests[C4]: test_c4_digest_shows_each_leads_draft_collapsed_and_neutralised, test_c4_a_draft_that_fails_the_guard_is_withheld_with_the_reason_and_never_shown, test_c4_the_daily_run_writes_guard_checked_drafts_into_the_digest_file_and_trace, test_c4_the_daily_run_withholds_a_draft_that_fails_the_guard — render, withhold, file equals body, trace counts, pipeline withhold
Tests[C5]: test_c5_mark_appends_one_event_and_won_with_an_amount_also_records_revenue, test_c5_mark_refuses_an_id_that_was_never_recorded_as_a_lead, test_c5_mark_refuses_bad_amounts_bad_statuses_and_a_repeated_status, test_c5_mark_keeps_the_ledger_append_only, test_c5_mark_cli_writes_to_the_ledger_and_exits_nonzero_on_an_unknown_id — events, refusals, append-only bytes, CLI exit codes
Tests[C6]: test_c6_new_modules_name_no_network_library_and_no_write_verbs, test_c6_loading_drafting_guarding_and_marking_work_with_the_network_disabled — source scan and a run with socket disabled; unit 1's test_c7_no_module_outside_net_opens_connections_and_none_posts also scans the new modules and stays green
Live sample: none — no network code was added (C6); drafting ran on the recorded feed fixtures only
Pre-check[C1]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c1 -> 9 passed, 18 deselected in 0.11s t=3 blobs=tests/test_proposer.py:3bfa1f7
Pre-check[C2]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c2 -> 4 passed, 23 deselected in 0.07s t=3 blobs=tests/test_proposer.py:3bfa1f7
Pre-check[C3]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c3 -> 3 passed, 24 deselected in 0.14s t=3 blobs=tests/test_proposer.py:3bfa1f7
Pre-check[C4]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c4 -> 4 passed, 23 deselected in 0.15s t=4 blobs=tests/test_proposer.py:3bfa1f7
Pre-check[C5]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c5 -> 5 passed, 22 deselected in 0.21s t=3 blobs=tests/test_proposer.py:3bfa1f7
Pre-check[C6]: 19f3c39 python -m pytest -q tests/test_proposer.py -k test_c6 -> 2 passed, 25 deselected in 0.09s t=2 blobs=tests/test_proposer.py:3bfa1f7
Metrics: start=2026-11-06T07:31:00+05:30 end=2026-11-06T07:45:00+05:30 wall_min=14 agent_min=unavailable blocked_min=0 suite_runs=0 repeat_runs=0 mutations=6 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=0 mutants=0 defects_unit=0 defects_6c=0

## How to verify (commands + expected)
- `cd self-hunt && python -m pytest -q tests/test_proposer.py` → expected: `27 passed`
- `cd self-hunt && python -m selfhunt mark 000000000000 sent` → expected: exit 1, stderr says the id was never recorded as a lead

## Actual outputs (from maker's own run)
```
71 passed in 0.50s
```

## Capability coverage (each new claim -> its isolating falsification)
| Criterion | capability | the check that covers it | the falsifying edit (in a scratch copy) | observed |
|---|---|---|---|---|
| C1 | the scorer reads keywords from the loaded pack, not a hard-coded dict | test_c1_rank_keywords_come_from_the_loaded_pack_not_a_hard_coded_dict | rank.py `(pack.keywords, _patterns(pack.keywords))` → `(PROOF_PACK, _KW)` (score ignores a supplied pack) | before=green after=red restored=green |
| C2 | the draft stays within 150 words however long the lead title is | test_c2_a_very_long_lead_title_still_leaves_the_draft_within_150_words | proposer.py `TITLE_WORDS = 12` → `400` | before=green after=red restored=green |
| C3 | the guard fails a draft with a number the pack lacks | test_c3_guard_fails_a_draft_that_claims_a_number_or_a_company_the_pack_lacks | proposer.py `for num in sorted(_numbers(draft.text) - ok_nums):` → `for num in []:` | before=green after=red restored=green |
| C4 | a draft that fails the guard is withheld, never shown | test_c4_a_draft_that_fails_the_guard_is_withheld_with_the_reason_and_never_shown | digest.py `if draft.ok:` → `if True:` | before=green after=red restored=green |
| C5 | mark refuses an id never recorded as a lead | test_c5_mark_refuses_an_id_that_was_never_recorded_as_a_lead | ledger.py `if lead_id not in self.seen_ids():` → `if False:` | before=green after=red restored=green |
| C6 | no new module names a network library | test_c6_new_modules_name_no_network_library_and_no_write_verbs | proposer.py gains `import urllib.request` | before=green after=red restored=green |

All six falsifications ran in a scratch copy of the committed tree under C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-mut/; the bound tree was never edited for them.

## Limits worth the checker's eye
1. The guard allows any number or capitalised term that appears in the lead's own text, as the contract says ("a used fact, the lead text or the fixed template"); a post that names a product lets a draft name it too. The generator only ever inserts pack facts, so this matters only for hand-edited or future model-written drafts.
2. Fact truth is checked mechanically (numbers and capitalised terms on the cited lines), not semantically; Umesh still reads each draft before sending.
3. Facts mention the Google Content Team, Hindustan Petroleum and aggregate counts (10,000+ students, 59K careers) exactly as the master resume states them; no Vidysea code, student record or production data is read.
4. Scorer change: zapier, make.com, apify and airflow are no longer keywords because no resume line evidences them (Apify returns with unit 3 if a fact is added).

## Live browser evidence
Not UI-touching (CLI and markdown only).

Status: ready-for-check
