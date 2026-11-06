# Manifest — ledger-scout-digest
**Contract:** qa/contracts/daily-digest.md
**Goal task:** plan unit 1
**Date:** 2026-11-06
**Fix cycle:** 0 of max 2
**Resume-reset:** unused
**Capability-redispatch:** 0
**Dual check:** no — no security/auth/tenancy surface and no production data write; the only outward path (`gh issue create`) is hard-guarded to `umesh-sugara/hunt` (C4) and runs only with `--open-issue`
**Persona walk:** skip (CLI and markdown digest, no UI; umesh-reviewer reads the issue body, which C4 renders)
**Issues addressed:** none
**Executor:** claude-opus-5-5 (main session, inline; the Agent tool was blocked by the compact-handoff hook)
**Executor rationale:** stdlib-only, small modules, and the tests and fixtures were already written in this session

## What changed
- selfhunt/models.py — Lead/Ranked dataclasses, stable id sha1(source|url)[:12], parse_budget (fixed/hourly/salary, k suffix), clean_html
- selfhunt/net.py — the only network module: HTTPS GET to a 7-host allowlist (C7)
- selfhunt/sources/hn.py — newest HN "Who is hiring?" thread via Algolia; skips SEEKING WORK/FREELANCER replies
- selfhunt/sources/remoteok.py — RemoteOK JSON API, skips the legal-notice row
- selfhunt/sources/wwr.py — We Work Remotely RSS; refuses a feed that declares DOCTYPE/ENTITY (stdlib only, no defusedxml)
- selfhunt/sources/ats.py — opt-in `--with-ats` reuse of HUNT's Greenhouse/Lever/Ashby readers; skipped when the backend is not installed
- selfhunt/filters.py — seen, blocklist (edtech/gambling/adult), gig signal from title/type/tags only, salary-not-gig, $100 fixed / $25 per hour floors (C2)
- selfhunt/rank.py — proof-pack fit score 0–100, red flags, MIN_SCORE 10, token budget that marks a run partial (C3, C6)
- selfhunt/ledger.py — append-only JSONL, summary with milestone M0–M3 and the kill switch (₹1,000 spent or 60 days at ₹0 revenue) (C5)
- selfhunt/digest.py — markdown digest that is also the issue body; open_issue guarded to umesh-sugara/hunt (C4)
- selfhunt/pipeline.py — run_daily: sources → filters → rank → ledger → digest file → trace line (C1, C4, C6)
- selfhunt/__main__.py — `python -m selfhunt daily [--date] [--top] [--with-ats] [--open-issue]` and `summary`; stdout reconfigured to UTF-8 (e12c409: `summary` crashed on ₹ under cp1252)
- tests/test_daily_digest.py, tests/fixtures/* — 44 tests on recorded payloads, no network

## Verification scope
Policy-Version: proportional-verification/2026-10-19.17
Tier: M — new multi-file behaviour and a public CLI; no L trigger (no auth, no data migration, no hooks/config/CI, no dependency added: stdlib only)
Round: 14 files, 7 criteria, est 25 min — build was inline; remaining steps are one checker over 28 offline tests plus 7 recorded falsifications
Base / checked state: base 35f2bcc (plan gate approved) → checked ed55b4a, clean tree for self-hunt/selfhunt and self-hunt/tests
Gate answers: qa/gates/plan-approved.md — "Answered: accept all defaults (Q1–Q8), intent, spec and plan approved" (Umesh, 2026-11-06); Q1 sources, Q2 categories and $100/$25 floor, Q4 GitHub issue in umesh-sugara/hunt, Q6 07:00 IST
mutant-cap-raise: the .8-4 floor alone is 7 (one per criterion, 7 new criteria), plus 5 re-falsifications for the criteria the review-fix round changed (C1, C2, C4, C5, C7), plus 3 for the criteria the re-review round changed (C2, C4, C5); the 2 other edits are the replaced weak mutants for C2 and C7 (filters.py:35, net.py:25); no mutants beyond the floor
Affected tests / full-suite trigger: tests/test_daily_digest.py (the whole new suite, 44 tests, ~1 s); safe-fallback trigger: none (no conftest, no shared fixture outside tests/fixtures, no config)
Tests[C1]: test_c1_rerunning_the_same_day_keeps_that_days_digest_and_leads, test_c1_wwr_items_without_a_link_are_skipped, test_c1_hn_reads_the_newest_who_is_hiring_thread_and_skips_seeking_work, test_c1_remoteok_skips_the_legal_notice_row_and_wwr_parses_rss_items, test_c1_lead_id_is_stable_for_the_same_source_and_url, test_c1_second_daily_run_does_not_report_leads_already_in_the_ledger — the three parsers, stable id and ledger dedup across runs
Tests[C2]: test_c2_filters_drop_edtech_low_budget_fulltime_and_seen, test_c2_budget_parser_reads_what_posters_actually_write (15 cases incl. ranges, /h, funding, spelled-out funding), test_c2_hourly_floor_is_25_and_fixed_floor_is_100, test_c2_salaried_contract_posts_are_dropped_as_salary — every drop reason
Tests[C3]: test_c3_rank_scores_0_to_100_with_why_and_red_flags_top_n_highest_first, test_c3_leads_with_no_proof_pack_match_are_not_reported — score range, order, why, red flags, top N, min score
Tests[C4]: test_c4_urls_status_and_checklist_cannot_inject_rows_mentions_or_issue_refs, test_c4_digest_neutralises_mentions_refs_and_link_breakers_from_feed_text, test_c4_digest_is_written_and_names_failed_sources_and_zero_leads, test_c4_digest_golden_layout, test_c4_open_issue_refuses_any_repo_but_umesh_sugara_hunt — file equals body, failed/zero states, repo guard (subprocess.run stubbed)
Tests[C5]: test_c5_append_after_an_interrupted_line_and_non_dict_lines_lose_nothing, test_c5_corrupt_ledger_line_is_skipped_and_refunds_do_not_crash_summary, test_c5_ledger_is_append_only_and_summary_reports_milestone, test_c5_kill_switch_fires_on_cap_or_60_days_without_revenue, test_c5_summary_cli_prints_rupee_on_a_cp1252_windows_console — append-only, milestones, kill switch, summary CLI on a Windows console
Tests[C6]: test_c6_each_run_appends_one_trace_line_with_source_counts, test_c6_token_cap_stops_ranking_and_marks_partial — trace line and partial run
Tests[C7]: test_c7_redirects_are_checked_against_the_allowlist_too, test_c7_http_get_refuses_hosts_outside_the_allowlist, test_c7_no_module_outside_net_opens_connections_and_none_posts — allowlist and a source scan for network/POST use
Live sample: 3 runs × 4 GETs (hn.algolia.com 2, remoteok.com 1, weworkremotely.com 1) — selfhunt/sources/{hn,remoteok,wwr}.py, written to the scratchpad, never the repo
probe: 2026-11-06 hn.algolia.com 200 0.7 s / 1.0 s; remoteok.com 200 1.5 s; weworkremotely.com 200 1.5 s (all four GETs ok before the first live run)
live: run 1 (29cae45) sources hn 0 · remoteok 99 · wwr 100 → exposed 4 bugs (below); run 3 (cf9e04f) hn 197 · remoteok 99 · wwr 100 → 396 fetched, 2 reported, partial false
Pre-check[C1]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c1 -> 6 passed, 38 deselected in 0.14s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C2]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c2 -> 18 passed, 26 deselected in 0.08s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C3]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c3 -> 2 passed, 42 deselected in 0.07s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C4]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c4 -> 5 passed, 39 deselected in 0.10s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C5]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c5 -> 8 passed, 36 deselected in 0.17s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C6]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c6 -> 2 passed, 42 deselected in 0.13s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Pre-check[C7]: ed55b4a python -m pytest -q tests/test_daily_digest.py -k test_c7 -> 3 passed, 41 deselected in 0.07s t=3 blobs=tests/test_daily_digest.py:9bb1ed8
Metrics: start=2026-11-06T05:40:00+05:30 end=2026-11-06T08:50:00+05:30 wall_min=190 agent_min=unavailable blocked_min=0 suite_runs=0 repeat_runs=0 mutations=17 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=0 mutants=0 defects_unit=0 defects_6c=0

## Re-review (senior-software-engineer, Warning) fixed in ed55b4a — tests first for each
1. F1: a feed URL could carry `|`, `]`, a newline or a `javascript:` scheme into the issue body. `_url` now percent-encodes every character outside a safe set and returns None for non-http(s) schemes; the title is then shown unlinked. digest.py does not import the network library (C7 scan), so the encoder is hand-written.
2. F2: a source status (an error string) could @mention or #ref. `_status` neutralises them the same way `_cell` does.
3. F3: checklist lines `- [ ] #1` cross-linked issue #1. They now read `- [ ] 1.`.
4. F4: an interrupted append left a line without a newline and the next append glued onto it (both lost). `append` writes a newline first when the file does not end in one; `events()` also skips non-dict JSON lines.
5. F5: `$5 million` and `$2M-$3B` ranges were read as budgets. Spelled-out scales count, and a funding scale on either side of a range skips the match.
6. F6 (known limit, not fixed): the same-day rerun design limit the re-review named (the rerun digest is rebuilt from that run's fetch, not from the ledger). Recorded here; no contract criterion requires more for unit 1.

## Review (senior-software-engineer, Block) fixed in f467bb1 + 618d33f — tests first for each
1. parse_budget read the first `$` figure: ranges (`$50-$80/hr`), `/h` and funding (`raised $20M`) were misread and good gigs dropped as below-floor. Ranges now take the upper figure, `/h` is hourly, `$NM`/`$NB` are skipped. The existing case `$171,500 - $200,000` changed from 171500 to 200000 under the same rule (still `salary`; an expected-value change from a rule change, not a weakened assertion).
2. A same-day rerun treated that day's leads as seen and overwrote the digest with "No new leads today". `run_daily` now excludes the day's own lead ids from `seen`, records each lead once, and writes the digest before the ledger lines.
3. Redirects bypassed the allowlist (urllib follows them). `net.AllowlistRedirect` checks every hop; reads capped at 8 MB.
4. Feed text went raw into the GitHub issue body: `@user`/`#123` could notify people or cross-link issues, and `]`/`)` broke links. `_cell` neutralises `@`/`#` with a zero-width space and escapes markup; URLs percent-encode spaces and parentheses; status text is kept on one line.
5. A corrupt ledger line or a negative revenue event crashed every later run. Bad lines are skipped; the M0 floor is `-inf`.
6. WWR items with an empty `<link>` shared one id. They are skipped.
7. The opt-in ATS source uses HUNT's own GET client, outside net.py. Stated as the one exception in the net.py docstring; off by default and never run in tests.

## Live-run findings fixed in cf9e04f (tests first for each)
1. The HN "Freelancer? Seeking freelancer?" thread ended in October 2025; whoishiring now posts "Who is hiring?" and "Who wants to be hired?". Source switched to the hiring thread (hn 0 → 197 posts).
2. Full-time posts passed the gig filter on body text ("we also use contractors"). The gig signal now reads title, type and tags only.
3. Salaries parsed as fixed budgets ($171,500; "$110K" read as $110). Non-hourly amounts ≥ $20,000 are now `salary` and dropped as `salary-not-gig`; k/K both scale.
4. Score-0 posts (designers, iOS) filled 4 of 10 digest rows. MIN_SCORE 10 now requires at least one proof-pack match.

Product finding for Umesh: on 2026-11-06 the three free feeds yielded 2 relevant gigs out of 396 posts. Volume will come from the platforms Umesh browses himself (Option A); this unit's value is the ledger, filters and scoring that units 2–3 reuse.

## How to verify (commands + expected)
- `cd self-hunt && python -m pytest -q tests` → expected: `44 passed`
- `cd self-hunt && python -m selfhunt summary` → expected: JSON with `"milestone": "M0 (₹0 so far; next ₹1)"` and `"kill_switch": false`

## Actual outputs (from maker's own run)
```
44 passed in 0.30s
```

## Capability coverage (each new claim -> its isolating falsification)
| Criterion | capability | the check that covers it | the falsifying edit (in a scratch copy) | observed |
|---|---|---|---|---|
| C1 | a same-day rerun keeps that day's digest and leads (review fix) | test_c1_rerunning_the_same_day_keeps_that_days_digest_and_leads | pipeline.py `seen_ids() - today_ids` → `seen_ids()` | before=green after=red restored=green |
| C1 | leads already in the ledger are not reported again | test_c1_second_daily_run_does_not_report_leads_already_in_the_ledger | ledger.py `seen_ids` → `return set()` | before=green after=red restored=green |
| C2 | spelled-out and either-side funding scales are not budgets (re-review fix) | test_c2_budget_parser_reads_what_posters_actually_write | models.py `{low, high} & _FUNDING` → low scale only in (m, b) | before=green after=red restored=green |
| C2 | budget ranges take the upper figure (review fix) | test_c2_budget_parser_reads_what_posters_actually_write | models.py range branch → always the low figure | before=green after=red restored=green |
| C2 | blocklisted (edtech) posts are dropped | test_c2_filters_drop_edtech_low_budget_fulltime_and_seen | filters.py blocklist `if rx.search(text):` → `if False:` | before=green after=red restored=green |
| C3 | posts with no proof-pack match are not reported | test_c3_leads_with_no_proof_pack_match_are_not_reported | rank.py `MIN_SCORE = 10` → `0` | before=green after=red restored=green |
| C4 | URLs, status and checklist cannot inject rows, mentions or issue refs (re-review fix) | test_c4_urls_status_and_checklist_cannot_inject_rows_mentions_or_issue_refs | digest.py `_link` uses the raw `r.lead.url` | before=green after=red restored=green |
| C4 | feed text cannot @mention or #ref in the issue body (review fix) | test_c4_digest_neutralises_mentions_refs_and_link_breakers_from_feed_text | digest.py `_cell` returns text without the @/# neutralising | before=green after=red restored=green |
| C4 | issues open only in umesh-sugara/hunt | test_c4_open_issue_refuses_any_repo_but_umesh_sugara_hunt | digest.py `if repo != ISSUE_REPO:` → `if False:` | before=green after=red restored=green |
| C5 | an append after an interrupted line loses nothing (re-review fix) | test_c5_append_after_an_interrupted_line_and_non_dict_lines_lose_nothing | ledger.py `if glued:` → `if False:` | before=green after=red restored=green |
| C5 | a corrupt ledger line is skipped (review fix) | test_c5_corrupt_ledger_line_is_skipped_and_refunds_do_not_crash_summary | ledger.py `except json.JSONDecodeError` → `except KeyError` | before=green after=red restored=green |
| C5 | kill switch fires at ₹1,000 spent with ₹0 revenue | test_c5_kill_switch_fires_on_cap_or_60_days_without_revenue | ledger.py `SPEND_CAP_INR = 1000` → `10**9` | before=green after=red restored=green |
| C6 | token cap marks the run partial | test_c6_token_cap_stops_ranking_and_marks_partial | pipeline.py `exc.partial, True` → `exc.partial, False` | before=green after=red restored=green |
| C7 | redirect hops are checked against the allowlist (review fix) | test_c7_redirects_are_checked_against_the_allowlist_too | net.py `AllowlistRedirect` drops `check(newurl)` | before=green after=red restored=green |
| C7 | GET refused for hosts outside the allowlist | test_c7_http_get_refuses_hosts_outside_the_allowlist | net.py check drops the `hostname not in ALLOWED_HOSTS` clause | before=green after=red restored=green |

Two first-try mutants survived and were replaced, not counted: C2 `ed-?tech` → `zzqq` left `k-12` in the pattern (the fixture still matched), and C7 adding `example.com` to the allowlist did not touch the host the test probes. Both were weak mutants, not weak tests.

## Live browser evidence
Not UI-touching (CLI and markdown only).

Status: passed (checker PASS 7/7 at ed55b4a, qa/verdicts/ledger-scout-digest.md)
