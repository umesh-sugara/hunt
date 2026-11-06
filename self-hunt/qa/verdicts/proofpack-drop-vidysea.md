# Verdict — proofpack-drop-vidysea
Date: 2026-11-06 · Cycle checked: 0 · Mode A · Policy-Version: proportional-verification/2026-10-19.17 · Tier S · one checker, no dual check
Checked state: HEAD 389c993 (pack c360691, guard tests c594b61), bound tree clean before and after (only the untracked qa/.last-tick). Base 83a89a6 (pack had 17 facts, now 12).

Check plan: (1) `python -m pytest -q tests` on the bound tree; (2) read SKILL.md F1-F12 against master.yaml (Vidysea block is L26-36, summary L24); (3) one falsification per criterion in a `git archive` copy under the scratchpad (not the bound tree); (4) look for Vidysea work under other words, including F12. No network, no browser, no `--open-issue`.

VERDICT: PASS
SCOREBOARD: 3/3 criteria met
TIER: S, unchanged (one product data file with lines removed, plus tests; no code path changed)

| Criterion | Independent evidence | Falsification (copy) | before / after / restored |
|---|---|---|---|
| C1 no Vidysea words in fact text or keywords | Read all 12 facts and keywords: none names Vidysea, Pathlynks, students, schools, universities, counselling or a careers library. Pack went 17 -> 12 facts. `test_c1_pack_holds_no_vidysea_work` green on the bound tree | appended `F13 ... career guidance tool for 10 students` (cites L83) | green / red (`banned word` assert) / green |
| C2 no fact cites L26-36 | Cited ranges: F1 L43, F2 L51, F3 L52, F4 L59, F5 L60, F6 L69-72, F7 L73-76, F8 L77-80, F9 L83, F10 L87, F11 L89, F12 L24. I opened each line in master.yaml: none sits in the block (26-36). The test finds the block by its `- company: Vidysea` header | appended F13 with no banned word citing L32 | green / red (`F13 cites Vidysea lines 26-36`) / green |
| C3 facts still trace; scorer and drafter work | `test_c1_every_fact_is_traceable_...` green; full `python -m pytest -q tests` -> 87 passed in 0.68 s on the bound tree (matches the maker's 87) | changed F1 "80 percent" to "90 percent" | green / red (`numbers not on cited lines: {'90'}`) / green |

Restored copy: `diff SKILL.md SKILL.md.orig` identical, 87 passed. Pre-check lines reused: Pre-check[C1] and [C2] name the same tests and blobs at the same HEAD; I also re-ran them myself, so reuse was not needed for any claim.

Other-words check (acceptance 2): F1-F11 cite Google, Idcube, Paytm, projects (HUNT, WhisperFlow, ProspectForge) and skills lines; none quotes Vidysea work. F9-F11 are skills lists that also appear in the resume's skill rows, not Vidysea claims. F12 ("4 years of experience shipping agentic AI, LLM and data systems") cites the summary line L24. The fact text names no employer and no Vidysea work, so it meets C1 and C2. The cited line does say "at Google, Paytm and Vidysea" and its 4-year span includes the Vidysea tenure (2025-08 to present); that is a duration, not a quoted deliverable, and it is Umesh's own resume figure. Recorded as a low issue below, not a FAIL.

Diff scope (4c): SKILL.md (5 facts removed, renumbered, note added), tests/test_proposer.py (ids updated, 2 guard tests added), qa/gates/ethics.md E2 (wording). No product code changed; docs find-work-plan and lane-a-kit are docs-lane and unrelated to the pack.

FAILURES: none
LIVE-BROWSER: not-applicable
ISSUES-WRITTEN: none
EXECUTOR: claude-sonnet-5-5
EXPLANATION: The pack holds no Vidysea work or citations, each criterion's falsifying edit turned its test red and back to green in a scratch copy, and the full suite is 87 passed.

PROPOSED-ISSUE: {"sev":"low","criterion":"C1","summary":"F12 (cites summary L24) states '4 years'; the resume summary counts the Vidysea tenure in that span, and without Vidysea the dated roles (2022-06 to 2025-08) add up to about 3 years. The figure is not Vidysea work, but if the 'fully separate' rule is read strictly, reword to a number the non-Vidysea roles support or drop it. Also the C2 guard covers only the experience block, not summary L24 which names Vidysea.","file":"skills/proof-pack/SKILL.md:34"}

Lint note: tick.mjs WARN over-cap on suite_runs=1 is expected; the dispatch required `python -m pytest -q tests` (0.68 s, 87 tests). mutations=3 are the three floor falsifications, mutants=0 beyond the floor.

Metrics: start=2026-11-06T09:50:00+05:30 end=2026-11-06T10:00:00+05:30 wall_min=10 agent_min=unavailable blocked_min=0 suite_runs=1 repeat_runs=0 mutations=3 cycle=0 resumes=0 tokens=unavailable policy=proportional-verification/2026-10-19.17 check_s=600 mutants=0 defects_unit=0 defects_6c=0
