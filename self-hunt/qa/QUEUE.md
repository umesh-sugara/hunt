# Queue — Self Hunt

Not buildable until `qa/gates/plan-approved.md` has its three Answered lines.

## TODO
- `ledger-scout-digest` · R1–R6, R11 · files: selfhunt/{models,ledger,sources/*,filters,rank,digest,cli}.py, tests/ · schema: yes (ledger JSONL) · surface: ledger + digest format · consumes: backend/src/hunt/jobs/sources/ats_boards.py (read) · lanes: code, search · after: plan gate · owner: ledger-scout-digest
- `proposer-proofpack` · R7, R8 · files: selfhunt/{proposer,proofpack}.py, skills/proof-pack/SKILL.md · schema: no · consumes: ledger · lanes: code · after: ledger-scout-digest
- `cloud-routine` · R4, R6 · files: routine/PROMPT.md, README.md · schema: no · consumes: cli · lanes: code · after: ledger-scout-digest
- `apify-actor-1a` · R9 · files: apify/** · schema: no · lanes: code · after: Q5 answer · **paused 2026-11-06 until Phase 1 offer data** (docs/apify-niches.md ranks the niches)

## Candidates (human picks)
- P1 (low, from checker on ledger-scout-digest): `Ledger.summary` raises KeyError('ts') on a hand-edited event with `type` but no `ts` (ledger.py:55); skip such events in summary or require `ts` in events().
- P3 (medium, from maker read-through of cloud-routine): a cloud run clones fresh and never commits `data/ledger.jsonl`, so yesterday's leads are reported again and `mark` events made on the PC are invisible to it. Options: the routine commits the ledger back (a push from the routine, needs Umesh's OK), or run on the Windows server where the ledger persists.
- P5 (low, re-review u2): digest `_status` escapes HTML/@/# but not `[ ] ( ) *`, so a feed error text can render a live link or bold in the Sources line; reuse `_cell`'s escape loop.
- P6 (low, re-review u2): `Ledger.summary` would double count a pre-fix ledger holding both a won mark with amount_inr and the old separate revenue event for the same lead; only matters if pre-fix data exists (none found).
- P7 (low, re-review u2, unit-1 code): a lone surrogate in a feed title raises UnicodeEncodeError in `Ledger.append`, aborting the run every day; sanitise at `Lead.make`.
- P8 (low, re-review u2): bidi controls (U+202E) in a lead title pass into the quoted draft; strip category-Cf in `_title`.
- P9 (low, checker u2 cycle 0+1): no test drives a near-150-word produced draft end to end (C2 cap held indirectly); tidy the joined line in `summary()` near ledger.py:82.
- P10 (low, checker proofpack-drop-vidysea): F12 "4 years of experience" cites summary L24, whose span includes the Vidysea tenure; non-Vidysea dated roles add up to about 3 years, and the C2 guard does not cover L24. Reword F12 without the number, or drop it.
- P4 (medium): `--open-issue` shells out to `gh`; a claude.ai cloud routine may have no `gh` logged in as umesh-sugara (its GitHub access is the connector). Probe on the first manual routine run; fallback is the Task Scheduler path.
- P2 (low, cosmetic): digest `_cell` does not escape backticks or `*`/`_`; an unmatched backtick in a title can swallow the checklist code span (digest.py:21).
