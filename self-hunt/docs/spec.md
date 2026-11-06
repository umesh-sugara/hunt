# Spec — Self Hunt

**Intent:** docs/intent.md (approved 2026-11-06) · **Status:** approved 2026-11-06
**Audience:** internal-tool (one operator). There are no app screens; the "screens" are a GitHub issue, markdown files in the repo, and the platforms' own UIs, which Umesh drives by hand.

## Requirements
| id | requirement | serves | priority |
|---|---|---|---|
| R1 | `scout` pulls from legally readable public sources only (Q1 list), normalises each item to a typed `Lead`, and dedups against the ledger | O1 | must |
| R2 | Deterministic filters run before any LLM call: budget floor, edtech/blocked-client list, banned categories, already-seen | O1 | must |
| R3 | `rank` scores fit 0–100 against the proof pack and keeps the top N (default 10). It works with a deterministic keyword scorer when no LLM is available | O1 | must |
| R4 | The daily digest is a markdown file `digests/<date>.md`, plus one GitHub issue in `umesh-sugara/hunt` (GitHub emails the personal Gmail). There is no other outbound channel | O1 | must |
| R5 | The ledger is an append-only JSONL file (leads, drafts, sends, outcomes, costs) with a CLI summary: milestone, spend, revenue, kill-switch state | O3, O6 | must |
| R6 | Every run writes a trace line (tokens, cost, sources, counts). Hitting the daily token cap halts the run | O3 | must |
| R7 | `proposer` drafts ≤150 words per top lead, citing only `proof-pack` facts. A draft containing a claim not in the proof pack fails the guard | O2 | must (unit 2) |
| R8 | Umesh records sent/won/lost with a one-line CLI command (`selfhunt mark <lead-id> sent`), which writes to the ledger | O3 | must (unit 2) |
| R9 | The Apify actor (1a) is built, tested and documented in this repo. Umesh publishes it | O5 | paused until Phase 1 data (2026-11-06) |
| R10 | Builder flow for won jobs: isolated repo, tests, `Handover.md` | O4 | later (after milestone 1) |
| R12 | `docs/offers.md` holds each offer's one-pager, price, channel targets and keep/kill gate; results are read from the ledger | O7 | must (docs) |
| R13 | The ledger records `contacted` and `replied` events per channel so `summary` shows reply and call rates per offer | O7 | later (after first Phase 1 week) |
| R11 | No code path sends a message, submits a form, or logs in to any platform. A test asserts there is no outbound HTTP except the allowlisted feeds and the GitHub API | all | must |

## Navigation flow per user type

### umesh-reviewer
- **Entry:** GitHub notification email "Self Hunt digest <date>" in his personal Gmail.
- **Main goal in ≤2 steps:** open the email → open the issue → read the ranked table.
- **Must understand without being taught:** each row shows rank, score, title, source link, budget, why-fit and red flags; the draft is collapsed below each row.
- **Happy path:** reads 10 rows, ticks the checkboxes of the ones to send.
- **Negative paths:** 0 leads (the issue says so and names the sources that failed); a source down (named in the trace and the issue footer); the token cap hit (the issue says "partial run").

### umesh-sender
- **Entry:** the ticked issue row on his laptop.
- **Main goal in ≤3 steps:** copy the draft → paste it on the platform → run `selfhunt mark <id> sent`.
- **Negative path:** the job is already closed, so he runs `mark <id> dead`.

### umesh-shipper (unit after milestone 1)
- **Entry:** `deliveries/<lead-id>/Handover.md`. Out of scope for this plan's first slice.

### cloud-routine
- **Entry:** the scheduled prompt, which runs `selfhunt daily`. It commits the digest, ledger and trace, then opens the issue. It fails loudly (the issue still opens, with the error) rather than silently.

## Flow → user types map
| flow | user types |
|---|---|
| daily digest | umesh-reviewer, cloud-routine |
| send + mark | umesh-sender |
| deliver | umesh-shipper, buyer |

## Out of scope (this plan)
- Any automated send, bid, signup or login (option A).
- Automated or bulk cold email, LinkedIn automation, Telegram. Hand-sent B2B cold email by Umesh is in scope under `qa/gates/ethics.md` E5.
- LangGraph. Milestone 1 uses plain Python + cron/routine; LangGraph is reconsidered when the human-gate interrupts span days.
- The builder for won jobs (R10), until milestone 1 has a win.

## Seeds
- `qa/adapter.json` `personas`: umesh-operator (one entry; the three umesh roles share one person).
- `qa/scenarios/daily-digest.csv`: happy, zero-leads, source-down and token-cap rows.
