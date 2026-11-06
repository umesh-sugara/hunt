# Plan — Self Hunt (build plan)

**Spec:** docs/spec.md (approved 2026-11-06) · **Status:** approved 2026-11-06
The strategy (milestones, experiments, risks) is in `../plan.md`. This file is the build order only.

## Units (in order)
| # | unit slug | requirements | files it touches | how it is tested | criticality | persona walk | depends on |
|---|---|---|---|---|---|---|---|
| 1 | `ledger-scout-digest` | R1–R6, R11 | `self-hunt/selfhunt/{models,ledger,sources/*,filters,rank,digest,cli}.py`, `self-hunt/tests/` | pytest with recorded feed fixtures (no live calls in tests); one sampled live run (≤3 calls/source) after a provider probe | medium | skip (no UI; the digest markdown is checked by golden test) | plan gate |
| 2 | `proposer-proofpack` | R7, R8 | `self-hunt/selfhunt/{proposer,proofpack}.py`, `self-hunt/skills/proof-pack/SKILL.md`, tests | golden drafts plus a fabricated-claim guard test | high (reputation) | skip | 1 |
| 3 | `cloud-routine` | R4, R6 | `self-hunt/routine/PROMPT.md`, `README` run section | dry run on this PC from a fresh clone; then Umesh creates the routine on claude.ai (human step) | medium | skip | 1 |
| 4 | `apify-actor-1a` | R9 | `self-hunt/apify/<actor>/` | actor unit tests plus a local `apify run` | medium | skip | Q5 answer |
| — | builder for won jobs (R10) | R10 | — | — | — | — | milestone 1 win |

Units 3 and 4 have no shared files with unit 2, so after unit 1 they can be built in parallel.

## Release slices
- **Slice A (units 1+3):** the daily digest is live from the cloud. This is the first thing Umesh sees.
- **Slice B (unit 2):** drafts are in the digest.
- **Slice C (unit 4):** the actor is ready for Umesh to publish.

## Human steps this plan depends on (not built, Umesh's)
- Connect GitHub on claude.ai as `umesh-sugara` and create the routine (unit 3).
- Decide on an LLM key for ranking and drafts (Q3); otherwise the keyword scorer only.
- Apify account and KYC (unit 4).

## Risks
1. **Feeds that legally allow reading carry few freelance gigs.** Noticed when the digest averages fewer than 3 leads/day over 7 days. Response: revisit Q1 and add sources.
2. **Fabricated claims in drafts.** Noticed by the proof-pack guard test and Umesh's edits. Response: tighten the guard; the human gate stays.
3. **Cloud routine usage or network limits.** Noticed by a missing daily issue or an error issue. Response: fall back to the Windows server cron.
