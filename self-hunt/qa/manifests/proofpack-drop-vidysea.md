# Manifest — proofpack-drop-vidysea
**Contract:** qa/contracts/proposer-proofpack.md (C1 pack truth) plus Umesh's rule of 2026-11-06: hunt work is separate from Vidysea, so the proof pack quotes no Vidysea work
**Goal task:** QUEUE request "drop Vidysea facts from the proof pack" (Umesh, 2026-11-06)
**Date:** 2026-11-06
**Fix cycle:** 0 of max 2
**Resume-reset:** unused
**Capability-redispatch:** 0
**Dual check:** no — no auth/tenancy surface, no production data write; the change removes data lines and adds tests
**Persona walk:** skip (no UI)
**Issues addressed:** maker tick found c360691 changed skills/proof-pack/SKILL.md (product data read by selfhunt/proofpack.py) without a checker
**Executor:** main maker session, edit-in-place on skills/proof-pack/SKILL.md, tests/test_proposer.py, qa/gates/ethics.md

## What changed
- skills/proof-pack/SKILL.md (c360691) — every fact that cited the Vidysea experience block (master.yaml L26-36) or named Vidysea, students, schools or universities was removed; the rest are renumbered F1-F12
- tests/test_proposer.py (c360691 ids updated; c594b61 two guard tests) — `test_c1_pack_holds_no_vidysea_work` bans Vidysea, Pathlynks, student, school, universit, counsell and careers library in fact text and keywords; `test_c1_no_fact_cites_the_vidysea_experience_block` finds the `- company: Vidysea` block in the resume and fails any fact whose cited lines fall inside it
- qa/gates/ethics.md (c360691) — E2 says the proof pack holds no Vidysea facts

## Acceptance criteria
- C1: No proof-pack fact text or keyword names Vidysea work (Vidysea, Pathlynks, students, schools, universities, counselling, careers library).
- C2: No proof-pack fact cites a line inside the Vidysea experience block of master.yaml.
- C3: Every remaining fact still traces to its cited resume lines, and the scorer and drafter still work on the smaller pack (existing proposer tests green).

## Verification scope
Policy-Version: proportional-verification/2026-10-19.17
Tier: S — one product data file (lines removed) plus tests; no code path changed
Round: 3 files, 3 criteria, est 5 min — one checker over offline tests under 1 s
Base / checked state: base 83a89a6 → c360691 (pack change) → c594b61 (guard tests)
Gate answers: qa/gates/ethics.md E2 "the proof pack holds no Vidysea facts" (Umesh, 2026-11-06)
Affected tests / full-suite trigger: tests/test_proposer.py (43 tests) and tests/test_daily_digest.py (rank.py reads the pack); safe-fallback trigger: none
Tests[C1]: test_c1_pack_holds_no_vidysea_work — banned words absent from fact text and keywords
Tests[C2]: test_c1_no_fact_cites_the_vidysea_experience_block — cited line ranges sit outside the `- company: Vidysea` block (skipped only if the resume file is absent)
Tests[C3]: tests/test_proposer.py and tests/test_daily_digest.py (includes test_c1_every_fact_is_traceable_to_the_cited_resume_lines) — pack truth, scorer and drafter on F1-F12
Falsification[C1,C2]: in a copy, added `F13 | I built a multi-LLM career engine for 10,000+ students. | master.yaml:L32 (...) | kw: rag=10` → green before (guard tests passed), red after (both guard tests FAILED), original tree untouched
Falsification[C3]: recorded in qa/manifests/proposer-proofpack.md C1 (test and loader unchanged)
Live sample: none — no network code
Pre-check[C1]: c594b61 python -m pytest -q tests/test_proposer.py -k test_c1_pack_holds_no_vidysea_work -> 1 passed, 42 deselected in 0.08s blobs=tests/test_proposer.py:2e97622,skills/proof-pack/SKILL.md:43158db
Pre-check[C2]: c594b61 python -m pytest -q tests/test_proposer.py -k test_c1_no_fact_cites_the_vidysea_experience_block -> 1 passed, 42 deselected in 0.07s blobs=tests/test_proposer.py:2e97622,skills/proof-pack/SKILL.md:43158db
Pre-check[C3]: c594b61 python -m pytest -q tests/test_proposer.py tests/test_daily_digest.py -> 87 passed in 0.69s blobs=tests/test_proposer.py:2e97622,skills/proof-pack/SKILL.md:43158db
Metrics: start=2026-11-06T09:20:00+05:30 end=2026-11-06T09:45:00+05:30 wall_min=unavailable agent_min=unavailable blocked_min=0 suite_runs=0 repeat_runs=0 mutations=1 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=0 mutants=0 defects_unit=0 defects_6c=0 builder_min=unavailable check_min=unavailable

**Status:** passed (checker PASS cycle 0 at 389c993, qa/verdicts/proofpack-drop-vidysea.md)
