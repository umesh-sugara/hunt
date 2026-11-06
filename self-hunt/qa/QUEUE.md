# Queue — Self Hunt

Not buildable until `qa/gates/plan-approved.md` has its three Answered lines.

## TODO
- `ledger-scout-digest` · R1–R6, R11 · files: selfhunt/{models,ledger,sources/*,filters,rank,digest,cli}.py, tests/ · schema: yes (ledger JSONL) · surface: ledger + digest format · consumes: backend/src/hunt/jobs/sources/ats_boards.py (read) · lanes: code, search · after: plan gate · owner: ledger-scout-digest
- `proposer-proofpack` · R7, R8 · files: selfhunt/{proposer,proofpack}.py, skills/proof-pack/SKILL.md · schema: no · consumes: ledger · lanes: code · after: ledger-scout-digest
- `cloud-routine` · R4, R6 · files: routine/PROMPT.md, README.md · schema: no · consumes: cli · lanes: code · after: ledger-scout-digest
- `apify-actor-1a` · R9 · files: apify/** · schema: no · lanes: code · after: Q5 answer

## Candidates (human picks)
- P1 (low, from checker on ledger-scout-digest): `Ledger.summary` raises KeyError('ts') on a hand-edited event with `type` but no `ts` (ledger.py:55); skip such events in summary or require `ts` in events().
- P2 (low, cosmetic): digest `_cell` does not escape backticks or `*`/`_`; an unmatched backtick in a title can swallow the checklist code span (digest.py:21).
