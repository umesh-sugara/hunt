# Offers — Self Hunt (Phase 1 validation registry)

Source of truth for which offers are being tested, how, and whether they live or die. The full evidence and the reasoning are in `docs/research/earning-paths-2026.md` §6 (ranked shortlist). Every outward step follows `qa/gates/ethics.md`. Umesh sends, signs up, takes calls; the agent researches, drafts and builds.

Prices, hours and agent share are hypotheses (marked [J] judgement or [M] model in the research), not facts. The test exists to replace them with real numbers.

## Registry

| # | Offer | Price hypothesis | Umesh h/sale | Agent share | Channels (4 weeks) | Pass by day 28 | Kill | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | Fixed-scope data-extraction pipeline + monitoring retainer | $500–1,500 pilot; $150–400/mo monitoring | 5–7 [J] | ~80% [J] | 40–50 hand-sent B2B emails in one vertical + ≤12 Upwork proposals | ≥2 replies, ≥1 scoping call, 1 written quote | Day 28 with 0 calls from ≥50 contacts and ≥10 proposals: change one variable once; day 56 still 0 calls: drop | not started |
| 2 | AI-eval contract bridge (Umesh himself; agent 0%) | $40–75/h advertised | n/a (all hours his) | 0% (forbidden) | Eligibility check on Mercor, micro1, Turing, Outlier, DataAnnotation; apply to ≤3 that accept India | ≥1 acceptance and ≥10 paid hours at ≥$40/h | All India-ineligible, or >5 unpaid qualification hours with no paid task by day 28: drop | not started |
| 3 | RAG "ask your docs" install + retainer | $1,500–3,000 setup + $300–800/mo | 8–12 + 1–2/mo [J] | ~70% [J] | 15–20 warm non-Vidysea, non-edtech contacts + offer-1 referrals + ≤8 Upwork proposals | 1 call where the prospect agrees to supply documents and a question set; 1 quote ≥$1,500 | 3 quotes ≥$1,500 refused on price, or no prospect with a question set by day 28: drop as standalone, keep as add-on to offer 1 | not started |

Not shortlisted: vertical workflow automation (agent share ~60–65%, below the 70% bar); Apify actor / micro-SaaS (paused until a repeated pattern appears, see `docs/apify-niches.md`).

## Hours and money
- Weekly split (model): offer 1 ≈ 3 h, offer 2 ≈ 2.5 h, offer 3 ≈ 1 h, inside Umesh's 5–8 h. If hours collide, offer 1 selling hours come first.
- Spend plan inside the ₹5k cap: about ₹2k for Upwork Connects; ₹0 for cold-email tools (hand-send from the personal Gmail); about ₹3k uncommitted. Avoid Payoneer's annual fee at low volume; prefer Skydo for small invoices.
- Track from day 1: contacts sent, replies, calls, quotes, wins, revenue and spend per offer and per channel (ledger `mark`; `contacted`/`replied` events are spec R13).

## Global gates
- Keep an offer: ≥1 paid order, or ≥3 sales calls per 100 contacts.
- Kill switch (overrides everything): ₹5k spent with ₹0 revenue, or 60 days with ₹0 revenue.
- Known tension, for Umesh to decide: typical time to a first paid job in the research is 3–12 weeks, so the 60-day ₹0 rule can fire before a working offer pays. The research suggests judging day 60 on leading indicators too (replies, calls, quotes). Until Umesh changes it, the rule stands as written.

## Open assumptions (Umesh to confirm)
- Do payment-rail fees count toward the ₹5k kill line?
- Is day 0 the date of the first message sent?
- Which single vertical does offer 1 target first (non-edtech, from the proof pack)?

## Results log
| Week | Offer | Contacts | Replies | Calls | Quotes | Wins | Revenue ₹ | Spend ₹ | Note |
|---|---|---|---|---|---|---|---|---|---|
