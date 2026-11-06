# Intent — Self Hunt

**Originator:** Umesh (via the hunt session) · **Date:** 2026-11-06 · **Status:** approved 2026-11-06

## Problem
Umesh wants side income from paid online work without spending his evenings hunting for it. In his words: an always-on agentic AI freelancer that "finds paid online work, does it and earns money", moving ₹1 → ₹100 → ₹1,000 → scale, towards the ai-income north star of ₹2L/month.

**v2 (2026-11-06):** research first, then a validated 13-month plan. Targets ₹1L/month (months 4–6), ₹2L/month (months 6–9), ₹10L/month only as a stretch; ₹1Cr/month is not a credible solo target (evidence: `docs/research/earning-paths-2026.md`). Offers are validated with real contacts before anything new is built.

Today nothing finds or ranks freelance demand for him. Every lead, draft and deliverable is manual, so the side-income work does not happen at all. Platform terms (Upwork, Fiverr, LinkedIn) forbid automated bidding and messaging, and no public experiment shows an agent earning on its own (research.md §2–3). The system therefore has to do the legwork while Umesh keeps the outward hand.

## Proposed outcome
- **O1:** Every day, without Umesh's machine being on, a ranked digest of at most 10 freelance leads arrives in his personal Gmail. Each lead has a fit score, the reason and its red flags.
- **O2:** Each top lead comes with a proposal draft (≤150 words, only proof-pack claims) that Umesh can send by hand after a ≤2-minute edit.
- **O3:** A ledger records every lead, draft, send, win, delivery, revenue and token/tool cost, and reports the milestone status and the kill-switch status.
- **O4:** When a job is won, the agent builds the deliverable in an isolated repo with tests and a handover doc, so Umesh's review is ~20 minutes.
- **O5:** One fully hands-off revenue path exists: a published Apify pay-per-event actor (experiment 1a). **Paused 2026-11-06** until Phase 1 offer data shows a repeated pattern worth productising.
- **O6:** Milestone 1 is reached, or killed honestly: the first real money from a stranger lands in Umesh's Indian bank with a FIRA, or the ₹5k / 60-day kill switch fires and stops everything.
- **O7:** Three offers are validated in Phase 1 (weeks 2–8) against the keep/kill gates in `docs/offers.md`; only an offer with a paid order or ≥3 calls per 100 contacts moves on to delivery (Phase 2) and productising (Phase 3).

## Affected users and systems

### User types
This is an internal tool with one human operator. The buyer never sees the system.

| id | who (context · literacy · language · device) | goal (one line) | blocks on | patience | mental model | confirmed |
|---|---|---|---|---|---|---|
| umesh-reviewer | Umesh, senior AI/data engineer with a full-time job; Hinglish; reads on phone in the morning | approve or kill each day's leads and drafts in ≤15 min | noisy leads, long drafts, anything needing a laptop | 1 screen (the GitHub issue) | GitHub issues, markdown, his own resume facts | pending |
| umesh-sender | the same person at the laptop, logged in to Upwork/Fiverr | paste an approved draft and send it on the platform | drafts that need rewriting; unclear price | 2 min per proposal | Upwork/Fiverr proposal UI | pending |
| umesh-shipper | the same person after a win | review the built deliverable, ship and invoice | no handover, failing tests, unclear limits | ~20 min per job | repo + README + tests | pending |
| buyer | a stranger client on Upwork/Fiverr/Apify, often non-technical | get a working fix or tool fast | vague scope, slow replies, broken delivery | low | the platform's order flow | assumed |
| cloud-routine | the scheduled Claude Code task (system actor) | run scout → rank → draft once a day from a fresh clone | missing secrets, network allowlist, usage limits | n/a | repo state only | n/a |

### Systems
- This repo (`github.com/umesh-sugara/hunt`, branch `self-hunt`) holds code, ledger and digests.
- Reused: the HUNT public ATS board readers (`backend/src/hunt/jobs/sources/ats_boards.py`) and the three checker-passed demos in `D:/freelance-demos`.
- Claude Code cloud scheduled task (Pro), with GitHub issues for notification.
- The Windows 24/7 server or this PC for heavy builds, with Ollama as fallback.
- External, all by hand: Upwork, Fiverr, Apify, Payoneer/Skydo, bank.

## Constraints
- **Option A (decided 2026-11-06):** the agent never sends, signs up, logs in or pays. Umesh does every outward action.
- **Budget (revised 2026-11-06):** ≤ ₹5k total. Kill switch at ₹5k spent with ₹0 revenue, or 60 days with ₹0 revenue.
- **Time:** Umesh has 5–8 hours a week; an offer must need under about 2 hours of his time per sale beyond delivery review.
- **AI-eval bridge:** AI training/evaluation contracts are allowed as a cash bridge, done by Umesh himself (never by the agent); he signs up and does KYC.
- **Ethics:** every outward action follows `qa/gates/ethics.md`.
- **Identity:** personal Gmail `umeshratansinghsugara@gmail.com` only; GitHub `umesh-sugara` only, never `umeshsugara-ai`.
- **Data:** no Vidysea code or data, no edtech clients.
- **Platforms:** no browser automation on Upwork, Fiverr or LinkedIn. Read only public feeds whose terms allow it.
- **Runtime:** build and validate on this PC first, then move to the server or cloud.

## Open questions
Batched with recommended defaults in `qa/gates/plan-questions.md` (Q1–Q8). Each ends as an answer or `PARKED`.
