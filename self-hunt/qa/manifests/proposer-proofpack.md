# Manifest — proposer-proofpack
**Contract:** qa/contracts/proposer-proofpack.md
**Goal task:** plan unit 2
**Date:** 2026-11-06
**Fix cycle:** 1 of max 2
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
- selfhunt/proposer.py — deterministic draft (fixed template + up to 3 facts matching the lead's why-keywords, title cut to 12 words, at most 150 words, fact ids listed); guard rejects unknown or missing fact ids, over-long drafts, any number or capitalised term (hyphen parts included) not in the template, the quoted title or a cited fact (lead description and company are no longer allowed), and any text that is not exactly template + quoted title + cited facts verbatim (fix round 1)
- selfhunt/rank.py — PROOF_PACK now comes from the loaded pack; score() takes an optional pack. Zapier, Make, Apify and Airflow left the scorer: the resume does not evidence them
- selfhunt/digest.py — collapsed details block per lead with the draft in a fenced code block (fence longer than any backtick run in it, raw text, no truncation), failed drafts shown as "Draft withheld" with the reason; table cells and the sources line HTML-escape feed text; render() output is unchanged when no drafts are passed
- selfhunt/ledger.py — Ledger.mark(): sent/won/lost/dead, refuses an id never recorded as a lead, an amount on anything but won, an amount of 0 or less, a repeat of the lead's latest status, and a second revenue amount for a lead; won with an amount is ONE mark line and summary() counts revenue from it (plus standalone revenue events); events() splits on newline only
- selfhunt/pipeline.py — drafts every ranked lead (a drafter exception becomes a withheld draft naming the exception type), passes them to the digest, adds drafts and withheld counts to the trace line
- selfhunt/__main__.py — `mark <lead-id> sent|won|lost|dead [--amount-inr N]`, exit 1 with the reason on stderr when refused
- tests/test_proposer.py — 41 tests (27 + 14 fix-round tests), offline, no network

## Verification scope
Policy-Version: proportional-verification/2026-10-19.17
Tier: M — new multi-file behaviour and a new CLI subcommand; no L trigger (no auth, no data migration, no hooks/config/CI, no dependency added: stdlib only)
Round: 10 files, 6 criteria, est 20 min — build was one subagent pass; remaining steps are one checker over 27 offline tests plus 6 recorded falsifications
Base / checked state: base a4c8fe4 (unit 2 contract) → checked 19f3c39 (cycle 0 PASS, c06bd19) → fix round 1 at 8bbc7f2, clean tree for self-hunt/selfhunt, self-hunt/skills and self-hunt/tests
Gate answers: qa/gates/plan-approved.md — "Answered: accept all defaults (Q1–Q8), intent, spec and plan approved" (Umesh, 2026-11-06); Q3 (no LLM key) is why drafting is deterministic
mutant-cap-raise: the .8-4 floor alone is 6 (one per criterion, 6 criteria); no mutants beyond the floor
Affected tests / full-suite trigger: tests/test_proposer.py (41 tests, under 1 s) plus tests/test_daily_digest.py, which rank.py, digest.py, pipeline.py and ledger.py feed (44 tests, all still green; whole suite 85 passed); safe-fallback trigger: none (no conftest, no shared fixture outside tests/fixtures, no config)
Tests[C1]: test_c1_proof_pack_lists_numbered_facts_each_citing_a_resume_line, test_c1_every_fact_is_traceable_to_the_cited_resume_lines, test_c1_pack_leaves_out_pay_notice_name_and_contact_fields, test_c1_rank_keywords_come_from_the_loaded_pack_not_a_hard_coded_dict, test_c1_malformed_pack_lines_fail_loudly, test_c1_duplicate_ids_and_an_empty_pack_fail_loudly — pack shape, truth against the resume lines (skipped only if the resume file is absent), exclusions, scorer wiring, loader errors
Tests[C2]: test_c2_draft_is_at_most_150_words_and_lists_the_fact_ids_it_used, test_c2_draft_is_deterministic_and_uses_the_facts_that_match_the_lead, test_c2_a_very_long_lead_title_still_leaves_the_draft_within_150_words, test_c2_a_lead_that_matches_no_fact_gets_no_draft, test_c2_a_lead_with_company_none_from_the_ats_feed_still_gets_a_guarded_draft — word cap, fact ids, determinism, matching, no-match, company=None (R1)
Tests[C3]: test_c3_guard_fails_a_draft_that_claims_a_number_or_a_company_the_pack_lacks, test_c3_guard_passes_every_draft_generated_for_the_recorded_feeds, test_c3_guard_rejects_unknown_fact_ids_missing_ids_and_over_long_drafts, test_c3_guard_does_not_accept_claim_words_that_appear_only_in_the_lead_description, test_c3_guard_does_not_accept_a_company_name_the_draft_never_quoted, test_c3_guard_rejects_lowercase_claims_slipped_into_an_otherwise_clean_draft — fabricated number, company and hyphen-hidden term fail; real drafts pass; description/company words refused (R2); lowercase insertion and reworded facts refused (R3)
Tests[C4]: test_c4_digest_shows_each_leads_draft_collapsed_and_neutralised, test_c4_a_draft_that_fails_the_guard_is_withheld_with_the_reason_and_never_shown, test_c4_the_daily_run_writes_guard_checked_drafts_into_the_digest_file_and_trace, test_c4_the_daily_run_withholds_a_draft_that_fails_the_guard, test_c4_the_daily_run_survives_a_lead_with_company_none_and_writes_the_digest, test_c4_a_drafter_exception_withholds_that_draft_with_the_exception_type_and_the_run_continues, test_c4_digest_renders_each_draft_in_a_fence_longer_than_any_backtick_run_in_it, test_c4_digest_keeps_a_150_word_draft_whole_without_silent_truncation, test_c4_digest_cells_and_status_cannot_carry_html_tags_from_feed_text — render, withhold, file equals body, trace counts, pipeline withhold; company=None run and drafter exception (R1); fenced raw copy-safe drafts, no truncation, HTML-safe cells and status (R7)
Tests[C5]: test_c5_mark_appends_one_event_and_won_with_an_amount_also_records_revenue, test_c5_mark_refuses_an_id_that_was_never_recorded_as_a_lead, test_c5_mark_refuses_bad_amounts_bad_statuses_and_a_repeated_status, test_c5_mark_keeps_the_ledger_append_only, test_c5_mark_cli_writes_to_the_ledger_and_exits_nonzero_on_an_unknown_id, test_c5_ledger_finds_leads_whose_titles_contain_unicode_line_separators, test_c5_a_lead_records_revenue_once_even_after_won_lost_won, test_c5_a_won_lead_marked_without_an_amount_can_record_its_amount_once_later, test_c5_a_standalone_revenue_event_for_the_lead_blocks_a_second_amount_and_still_sums, test_c5_one_won_mark_with_an_amount_appends_exactly_one_line_and_counts_revenue_once — events, refusals, append-only bytes, CLI exit codes; U+2028/U+0085/U+2029 titles (R4); revenue once (R5); one-line won mark (R6)
Tests[C6]: test_c6_new_modules_name_no_network_library_and_no_write_verbs, test_c6_loading_drafting_guarding_and_marking_work_with_the_network_disabled — source scan and a run with socket disabled; unit 1's test_c7_no_module_outside_net_opens_connections_and_none_posts also scans the new modules and stays green
Live sample: none — no network code was added (C6); drafting ran on the recorded feed fixtures only
Pre-check[C1]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c1 -> 9 passed, 32 deselected in 0.12s t=3 blobs=tests/test_proposer.py:f34f389
Pre-check[C2]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c2 -> 5 passed, 36 deselected in 0.10s t=3 blobs=tests/test_proposer.py:f34f389
Pre-check[C3]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c3 -> 6 passed, 35 deselected in 0.14s t=3 blobs=tests/test_proposer.py:f34f389
Pre-check[C4]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c4 -> 9 passed, 32 deselected in 0.20s t=3 blobs=tests/test_proposer.py:f34f389
Pre-check[C5]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c5 -> 10 passed, 31 deselected in 0.35s t=4 blobs=tests/test_proposer.py:f34f389
Pre-check[C6]: 8bbc7f2 python -m pytest -q tests/test_proposer.py -k test_c6 -> 2 passed, 39 deselected in 0.11s t=3 blobs=tests/test_proposer.py:f34f389
Metrics: start=2026-11-06T07:31:00+05:30 end=2026-11-06T07:53:35+05:30 wall_min=unavailable agent_min=unavailable blocked_min=0 suite_runs=0 repeat_runs=0 mutations=15 cycle=1 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=0 mutants=0 defects_unit=0 defects_6c=0

## Fix round 1 (review Warning)
Cycle 0 passed the checker at 19f3c39 (verdict c06bd19); the code review returned Warning. Code and tests are in 8bbc7f2. Each fix has a test that failed on the cycle-0 code first (14 new tests, all red before, green after).

| # | Finding | Fix | Test |
|---|---|---|---|
| R1 | `ranked.lead.company` may be None (ats.py passes HUNT's company through); the join in `check` raised TypeError and aborted run_daily | company is no longer read by the guard at all (R2); `pipeline._draft` wraps `propose()` per lead so any exception becomes a withheld draft whose reason names the exception type (not its message) | test_c2_a_lead_with_company_none_from_the_ats_feed_still_gets_a_guarded_draft, test_c4_the_daily_run_survives_a_lead_with_company_none_and_writes_the_digest, test_c4_a_drafter_exception_withholds_that_draft_with_the_exception_type_and_the_run_continues |
| R2 | guard accepted terms from lead description and company, which the draft never quotes | allowed = fixed template + the title the draft quotes + cited facts | test_c3_guard_does_not_accept_claim_words_that_appear_only_in_the_lead_description, test_c3_guard_does_not_accept_a_company_name_the_draft_never_quoted |
| R3 | lowercase claims slipped through the capitalised/number check | `check()` also recomputes template + quoted title + cited facts verbatim (`_assemble`, the same builder `compose` uses) and rejects any difference; the number/term checks and returned reasons stay | test_c3_guard_rejects_lowercase_claims_slipped_into_an_otherwise_clean_draft |
| R4 | `read_text().splitlines()` split a line on U+2028/U+2029/U+0085 that `json.dumps(ensure_ascii=False)` writes raw, losing those leads | split on newline only | test_c5_ledger_finds_leads_whose_titles_contain_unicode_line_separators |
| R5 | won(500) → lost → won(500) counted revenue twice; a won lead marked without an amount could never add one | a lead records revenue at most once (any revenue event or amount-bearing mark for it refuses with LedgerError); a won lead with no revenue yet may record its amount once via `mark <id> won --amount-inr N` | test_c5_a_lead_records_revenue_once_even_after_won_lost_won, test_c5_a_won_lead_marked_without_an_amount_can_record_its_amount_once_later, test_c5_a_standalone_revenue_event_for_the_lead_blocks_a_second_amount_and_still_sums |
| R6 | `mark won --amount-inr` appended a mark and a separate revenue line, so an interruption between them left a won lead with no revenue | one append: the amount rides on the won mark; `summary()` adds the amounts of won marks to standalone revenue events (unit 1's `append("revenue", ...)` shape still sums) | test_c5_one_won_mark_with_an_amount_appends_exactly_one_line_and_counts_revenue_once |
| R7 | digest drafts were backslash-escaped and zero-width-spaced (not copy-safe) and cut at 1500 characters; table cells and the sources line could carry `<a>`/`<img>` | each draft sits raw in a backtick fence longer than any backtick run in it, no truncation; the withheld path is unchanged; `_cell` and `_status` apply `_html_safe` | test_c4_digest_renders_each_draft_in_a_fence_longer_than_any_backtick_run_in_it, test_c4_digest_keeps_a_150_word_draft_whole_without_silent_truncation, test_c4_digest_cells_and_status_cannot_carry_html_tags_from_feed_text |

**Existing assertions changed (disclosure; none deleted, no test removed).** Three cycle-0 tests asserted behaviour that R6/R7 define as the defect, so their assertions were updated, not weakened:
- test_c5_mark_appends_one_event_and_won_with_an_amount_also_records_revenue: the event kinds are now `[lead, mark sent, mark won]` (the old expectation had a separate trailing `revenue` event); a new assertion checks the won mark carries `amount_inr` 4500; the revenue and milestone assertions are unchanged.
- test_c5_mark_cli_writes_to_the_ledger_and_exits_nonzero_on_an_unknown_id: the event types are now `[lead, mark, mark]` (no trailing `revenue`); the 2500 revenue assertion is unchanged.
- test_c4_digest_shows_each_leads_draft_collapsed_and_neutralised: the draft is raw inside a code fence (R7), so the old `&lt;b&gt;` and "no @octocat in the section" assertions became: the raw draft is inside the fence and `@octocat`, `#7` and `<b>` appear nowhere outside it. Facts-used, details and template assertions are unchanged.
All C3 tests, all of tests/test_daily_digest.py and the other cycle-0 tests are untouched and green.

## How to verify (commands + expected)
- `cd self-hunt && python -m pytest -q tests/test_proposer.py` → expected: `41 passed`
- `cd self-hunt && python -m selfhunt mark 000000000000 sent` → expected: exit 1, stderr says the id was never recorded as a lead

## Actual outputs (from maker's own run)
```
85 passed in 0.77s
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
| C2 (fix 1) | a lead whose company is None (ATS feed) still gets a guarded draft | test_c2_a_lead_with_company_none_from_the_ats_feed_still_gets_a_guarded_draft | proposer.py allowed-list gains `ranked.lead.company` (the original join) | before=green after=red restored=green |
| C3 (fix 1, R3) | text that is not exactly template + title + cited facts is rejected | test_c3_guard_rejects_lowercase_claims_slipped_into_an_otherwise_clean_draft | proposer.py `if draft.text != _assemble(title, [f.text for f in facts]):` → `if False:` | before=green after=red restored=green |
| C3 (fix 1, R2) | claim words only in the lead description are not allowed | test_c3_guard_does_not_accept_claim_words_that_appear_only_in_the_lead_description | proposer.py allowed-list gains `ranked.lead.description` | before=green after=red restored=green |
| C4 (fix 1, R1) | a drafter exception withholds that draft and the run continues | test_c4_a_drafter_exception_withholds_that_draft_with_the_exception_type_and_the_run_continues | pipeline.py `except Exception as exc:` (in `_draft`) → `except KeyError as exc:` | before=green after=red restored=green |
| C4 (fix 1, R7) | the draft fence is longer than any backtick run in it | test_c4_digest_renders_each_draft_in_a_fence_longer_than_any_backtick_run_in_it | digest.py `fence = _fence(draft.text)` → `fence = "```"` | before=green after=red restored=green |
| C4 (fix 1, R7) | the sources line cannot carry HTML tags | test_c4_digest_cells_and_status_cannot_carry_html_tags_from_feed_text | digest.py `_status` drops `_html_safe` | before=green after=red restored=green |
| C5 (fix 1, R4) | ledger lines split on newline only | test_c5_ledger_finds_leads_whose_titles_contain_unicode_line_separators | ledger.py `split(chr(10))` → `splitlines()` | before=green after=red restored=green |
| C5 (fix 1, R5) | a lead records revenue at most once | test_c5_a_lead_records_revenue_once_even_after_won_lost_won | ledger.py `if amount_inr is not None and has_revenue:` → `if False:` | before=green after=red restored=green |
| C5 (fix 1, R6) | summary counts a won mark's amount exactly once from one line | test_c5_one_won_mark_with_an_amount_appends_exactly_one_line_and_counts_revenue_once | ledger.py summary drops the won-mark amount term | before=green after=red restored=green |

All six cycle-0 falsifications ran in a scratch copy of the committed tree under C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-mut/; the nine fix-round falsifications ran in a scratch copy of the tree at 8bbc7f2 under C:/Users/Lenovo/AppData/Local/Temp/claude/selfhunt-mut-fix1/; the bound tree was never edited for them.

## Limits worth the checker's eye
1. The guard no longer allows terms from the lead description or company (fix round 1, R2), which is stricter than the contract's "a used fact, the lead text or the fixed template": only the title the draft quotes counts as lead text. A draft must also equal template + quoted title + cited facts verbatim (R3), so hand-edited or future model-written drafts fail the guard by design.
2. Fact truth is checked mechanically (numbers and capitalised terms on the cited lines), not semantically; Umesh still reads each draft before sending.
3. Facts mention the Google Content Team, Hindustan Petroleum and aggregate counts (10,000+ students, 59K careers) exactly as the master resume states them; no Vidysea code, student record or production data is read.
4. Scorer change: zapier, make.com, apify and airflow are no longer keywords because no resume line evidences them (Apify returns with unit 3 if a fact is added).

## Live browser evidence
Not UI-touching (CLI and markdown only).

Status: passed (checker PASS cycle 1 at 8bbc7f2, qa/verdicts/proposer-proofpack.md a21bf65; re-review Approve)
