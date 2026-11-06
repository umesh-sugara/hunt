# Self Hunt: plan

Status: **proposal, nothing built.** Date: 2026-11-06. Evidence for every claim is in [research.md](research.md).

## 0. One-paragraph thesis

No public run shows an agent earning steadily on its own (research.md §2). The best agents finish about 21% of real Upwork projects alone, and a human reviewing ~20 minutes per cycle raises completion by up to 70%. Platforms ban automated bidding and messaging (§3–4). So Self Hunt should be built as follows:

- **An always-on agent does the legwork**: find demand, rank it, draft the proposal, build the deliverable, test it, write the handover.
- **Umesh does a few minutes of clicks a day**: approve and send, log in, accept the contract, ship.

Autonomy grows only where the terms allow it and the numbers prove it.

## 1. Decision Umesh must make first (conflict, not resolved here)

`D:/hunt/CLAUDE.md` currently says **"Umesh bids and sends everything himself (side income)"**. The Self Hunt goal wants autonomous outreach. Platform terms also force a human hand on Upwork, Fiverr and LinkedIn regardless of what he decides. The options:

| Option | What the agent may do on its own | Risk |
|---|---|---|
| **A. Keep the rule (recommended to start)** | Find, rank, draft, build, test. Umesh sends every outward message himself | Lowest. Throughput is capped by Umesh's daily ~15–30 min |
| B. Partial autonomy, after a dated rule | Send cold email **only** from a separate domain, under the compliance rules in research.md §4, under daily caps, with a kill switch. Platform messages stay manual | Domain or reputation burn; legal exposure if rules slip |
| C. Full autonomy | Agent also bids and messages on platforms | **Breaks Upwork, Fiverr and LinkedIn terms**, so the account gets banned. Not offered |

**Decided 2026-11-06 by Umesh: Option A.** The agent finds, ranks, drafts, builds and tests; Umesh sends every outward message himself. Option B needs a new dated decision.

## 2. Architecture, using the 4-layer agentic standard

Principles taken from the standard:
- Use the simplest layer that works.
- Go multi-agent only with a measured gain (it costs ~15x tokens).
- Run deterministic guards before LLM calls.
- Suspend at a checkpoint instead of waiting.
- Trace every run.
- Keep the core portable: SKILL.md, MCP, typed schemas, LiteLLM.

### Layer 1: workflow graph (deterministic)

The workflow is a **LangGraph 1.x** state graph with a SQLite/Postgres checkpointer. Plain Python plus cron is the fallback for milestone 1 if LangGraph is overkill.

```
            ┌────────────┐   cron (every 2h)
            │  SOURCE    │  pull job feeds / RSS / catalog demand / Apify stats
            └─────┬──────┘
                  ▼
            ┌────────────┐   deterministic filters: budget floor, no edtech,
            │  FILTER    │   blocked-client list, terms-allowed category, dedup
            └─────┬──────┘
                  ▼
            ┌────────────┐   LLM scores fit 0-100 against the proof pack;
            │  RANK      │   top N only (token budget gate)
            └─────┬──────┘
                  ▼
            ┌────────────┐   proposal draft + scope + price + risk notes
            │  DRAFT     │   (typed output)
            └─────┬──────┘
                  ▼
     ╔════════════════════════╗  interrupt(): push to Umesh's review queue
     ║  HUMAN GATE: SEND?     ║  (Telegram/email digest to personal Gmail,
     ╚═══════════╤════════════╝   or a local web page). Approve / edit / kill
                 ▼  (Umesh sends it himself on the platform)
            ┌────────────┐
            │  WON?      │  Umesh marks won/lost → feeds the scoring memory
            └─────┬──────┘
                  ▼
            ┌────────────┐   agent builds in an isolated repo/sandbox;
            │  DELIVER   │   tests; writes the handover doc
            └─────┬──────┘
                  ▼
     ╔════════════════════════╗  Umesh reviews (~20 min), ships, invoices
     ║  HUMAN GATE: SHIP?     ║
     ╚═══════════╤════════════╝
                 ▼
            ┌────────────┐   ledger: revenue, token cost, hours → milestone check
            │  LEDGER    │   + kill-criteria evaluation
            └────────────┘
```

Hard guards live in the graph, not in prompts:
- a daily token budget, with the run halting when it is hit
- a "no outward action without an approval record" rule
- a blocked-domain/category list
- a per-day draft cap

### Layer 2: agents (typed outputs)

There are only three agents to start. Each returns a Pydantic schema.

| Agent | Input → output | Model |
|---|---|---|
| `scout` | raw job/demand item → `Lead{fit_score, why, red_flags, price_band}` | small/cheap (Haiku/Sonnet) |
| `proposer` | Lead + proof pack → `Proposal{opening, plan, price, timeline, questions}` (≤150 words, no fabricated claims) | Sonnet |
| `builder` | accepted scope → repo + tests + `Handover{what, how_to_run, limits}` | Claude Agent SDK worker on the API key, sandboxed |

A separate `checker` pass grades the builder's output against the scope. It does not self-grade: research.md §2 shows automated judges overestimate by 2.5–3x, so the human gate stays.

### Layer 3: skills (SKILL.md)

- `proof-pack`: the facts Umesh can truthfully claim, from his master resume and portfolio. No Vidysea internals.
- `pricing`: rate bands from research.md §3.1 and the ai-income Upwork playbook.
- `deliver-n8n`, `deliver-chatbot`, `deliver-apify-actor`: build recipes reusing the three checker-passed demos in `D:/freelance-demos`.
- `compliance`: platform do/don't lists and the email rules from research.md §4.

### Layer 4: tools / MCP

Tools:
- RSS and public feeds, where a source offers them. HUNT already has Greenhouse/Lever/Ashby board readers to reuse.
- GitHub (own repos only).
- Apify API (own account).
- File system and sandbox.
- Ledger DB.
- A notification channel to the personal Gmail or Telegram.

**No** browser automation against Upwork, Fiverr or LinkedIn: their terms ban it. Any login happens in Umesh's own browser.

### Runtime and compute (decided 2026-11-06)

Umesh's inputs:
- **Budget:** ₹0 if possible; at most about ₹1,000 total initial investment. More than that is treated as a red flag.
- **Models:** any AI API key Umesh provides, local Ollama, or other models, chosen per task.
- **Hosting:** build and validate on this PC first. Then either run on Umesh's 24/7 **Windows server**, or use **Claude Code cloud scheduled tasks** so nothing needs a machine.

Cloud scheduled tasks were checked in the official docs on 2026-11-06:

| Fact | Detail | Source |
|---|---|---|
| Available on Pro | Pro, Max, Ultra, Team and Enterprise; created at claude.ai/code/routines or with `/schedule` | https://code.claude.com/docs/en/routines |
| Runs with the PC off | "Requires machine on: No". Each run starts from a fresh clone of the GitHub repo, with no local files | https://code.claude.com/docs/en/scheduled-tasks |
| Usage | Draws the same subscription usage as interactive sessions (5-hour and weekly limits), plus a daily cap on routine runs per account and 100 scheduled runs/hour | routines page |
| Network | Default environment is "Trusted": an allowlist of package registries, GitHub and cloud SDKs. It can be set to Full or a custom allowlist. Network secrets (API keys) are stored outside the sandbox on Pro/Max | https://code.claude.com/docs/en/cloud-environments |

Resulting design: **hybrid, ₹0 infrastructure**.
- **Daily cloud routine (light):** scout + rank + draft. It reads public feeds, writes the day's digest and drafts to the repo, and opens a GitHub issue. GitHub's own notification email then reaches the personal Gmail, so no mail server or API key is needed. State lives in the repo, since each run is a fresh clone.
- **Windows server or this PC (heavy or private):** delivery builds, the Ollama ranking fallback when subscription limits run out, and anything that needs local files.
- **Terms:** a scheduled task is a feature Anthropic explicitly offers, so this sits within "explicitly permitted" use. Heavy 24/7 token burn on Pro would still hit usage limits, so the routine stays small: once or twice a day.
- **Accounts:** the GitHub connection on claude.ai must be the `umesh-sugara` account, never `umeshsugara-ai`.
- **Tracing:** a JSONL trace committed with the ledger. Every run logs tokens and cost.

## 3. Milestones

Each milestone runs as **time-boxed experiments in parallel**. An experiment is killed the moment its kill criterion fires. Costs exclude Umesh's server.

### Milestone 1: ₹1 (prove the payment rail works end to end)

Goal: real money from a real stranger, landed in Umesh's Indian bank account, with a FIRA.

| # | Experiment | Agent's part | Umesh's part | Cost | Success metric | Kill criterion |
|---|---|---|---|---|---|---|
| 1a | **Apify actor**: publish 1 small pay-per-event actor in a niche with demand (e.g. a scraper for a public directory the demos already touch) | Build, test, write the README/SEO listing | Create the Apify account, KYC, payout setup (PayPal $20 minimum) | $1/mo plan; usage credits cover tests | First paid run by an outside user | 0 outside runs after 30 days and 2 listing rewrites |
| 1b | **Fiverr gig**: 1 productized gig ("I'll fix your broken n8n/Zapier workflow in 48h") using the workflow-repair demo | Draft gig copy, FAQ and delivery checklist; do the fix when ordered | Create account, KYC, publish, reply to buyers, disclose AI use | ₹0 | First order delivered with a positive review | 0 orders in 30 days after 2 copy/price iterations |
| 1c | **Upwork**: finish ID verification, publish 1 Project Catalog item, send 5 hand-picked proposals | Rank jobs daily, draft proposals | IDV, send proposals | 5 × ~8 Connects (on hand) | 1 contract started | 0 interviews after 15 proposals |

Exit to milestone 2 when **any** experiment has paid out to the bank.

### Milestone 2: ₹100 (prove it repeats)

| # | Experiment | Cost | Success metric | Kill criterion |
|---|---|---|---|---|
| 2a | Keep whichever 1a/1b/1c paid. Raise volume: Upwork up to 5 drafts/day for Umesh to approve; Fiverr 2–3 gigs | Connects ~$10–20 | ≥3 separate paying customers | Customer acquisition cost (tokens + Connects + fees) > revenue for 30 days |
| 2b | Second Apify actor based on the first one's usage data | ~$0 | Combined actor revenue ≥ $5/mo net | No growth for 45 days |
| 2c | **Cold email pilot, only if Umesh picks option B**: 1 separate domain, 2 inboxes, 14-day warm-up, then ≤20/day to UK/US corporate addresses offering a fixed-price "automation repair" | ~$15 domain + ~$10–20/mo inboxes | ≥2% positive replies on the first 200 sends, 0 legal complaints | <0.5% positive replies after 200 sends, or a spam rate ≥0.3% |

Exit when cumulative net revenue (after platform fees and token cost) ≥ ₹100 with ≥3 customers.

### Milestone 3: ₹1,000 (prove a unit-economics loop)

| # | Experiment | Cost | Success metric | Kill criterion |
|---|---|---|---|---|
| 3a | Raise prices on the winning channel by 25–50% and add a second deliverable type | ~$0 | Net ≥ ₹1,000/month with ≤30 min/day of Umesh's time | Win rate drops below half its earlier level |
| 3b | Turn repeat deliveries into templates (n8n/Gumroad, Apify) for passive income | ~$0 | First template sale | 0 sales in 45 days |
| 3c | Measure agent-vs-human time per delivery from the ledger | — | The agent does ≥70% of delivery hours | Umesh's review time per job grows month over month |

### Milestone 4: scale (₹1,000 → toward the ₹2L/month north star in `ai-income`)

Only after milestone 3 holds for 2 consecutive months:
- Move to retainers (monthly maintenance of what was built).
- Add a second sending domain (if option B).
- Consider a small team or subcontractor (the $126k/month Upwork agency in research.md §3.1 had a paid team).
- Consider a multi-agent split only if the ledger shows the single builder is the bottleneck.

**Global kill switch:** if total spend (API + tools + Connects) reaches ₹1,000 (Umesh's cap, 2026-11-06) with ₹0 revenue, or 60 days pass with ₹0 revenue, stop everything and review. Within the cap: the Apify Creator plan (~₹90/mo) fits; a cold-email domain and inboxes don't, and they aren't needed under option A.

## 4. Steps only a human can do

Claude cannot create accounts, enter passwords, do KYC, solve CAPTCHAs or move money. Every item below is Umesh's, done in his own browser on **umeshratansinghsugara@gmail.com**:

1. Upwork: finish ID verification; publish the Project Catalog item; click send on every proposal; accept contracts.
2. Fiverr: create the account, complete identity and payout verification, publish gigs, chat with buyers.
3. Apify: create the account, set the Creator plan, payout KYC (PayPal or bank).
4. Payout rails: Payoneer (for Upwork/Fiverr), plus one of Skydo/Wise for direct invoices; bank-side KYC.
5. GST: decide on an LUT filing now versus at the threshold (ask a CA); PAN on all platforms.
6. Anthropic API: create the key, add billing and a hard spend limit, and put the key on the server's `.env` himself.
7. Server: provision it, set up SSH keys and secrets, `git pull` this branch.
8. If option B: buy the sending domain; set up SPF, DKIM and DMARC records; put a postal address in the footer.
9. Every CAPTCHA, 2FA prompt and "confirm it's you" email.
10. Record any change to the "Umesh sends everything himself" rule as a dated decision.

## 5. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Platform ban for automation (Upwork, Fiverr, LinkedIn) | High if automated | Account loss, which is permanent on Upwork | No browser automation on those sites; the human sends; drafts only |
| Agent fabricates claims in a proposal (AI Village logged 64 fabrications) | Medium | Reputation, disputes | Proof-pack skill as the only source of claims; human gate; checker pass |
| Token spend exceeds revenue (roundup cases lost $449 to $7k) | High early on | Money | Hard API cap; per-run budget; global kill switch |
| Delivered work is low quality (agents ~21% solo on RLI) | High | Refunds, bad reviews | Pick narrow, demo-backed deliverables; ~20 min human review; checker pass |
| Cold email legal or deliverability breach | Medium (option B only) | Fines (CAN-SPAM $53k per email, CASL C$10M), domain burn | Corporate addresses only; no Canada; unsubscribe + address; ≤20/day; stop at spam rate ≥0.3% |
| Subscription terms (unattended loop on Pro) | Medium | Account action | API key for the loop |
| Tax or FEMA mistakes | Medium | Penalties | Purpose code P0802, FIRA on every receipt, CA check on GST LUT and the 44ADA equivalent |
| Conflict with Umesh's employment (Vidysea) | Low–Medium | Job risk | Already gated: no edtech, no Vidysea code or data, personal Gmail only (contract gate done in `ai-income`) |
| DPDP from May 2027 for Indian prospects' data | Low now | Up to ₹50–250 cr ceilings | Don't target Indian individuals in outreach; minimal data; deletion on request |
| Umesh's time becomes the bottleneck | High | Slow growth | Daily digest of ≤10 approvals, ranked; batch sends |

## 6. What gets built first (after Umesh approves)

Under the maker-checker flow, nothing below starts before the plan gate is approved:

1. The ledger plus a `scout` over feeds already legal to read (reuse the HUNT job sources), producing a daily digest to the personal Gmail.
2. The `proposer` with the proof-pack skill. Umesh sends by hand.
3. The Apify actor (experiment 1a), which is the only fully hands-off revenue path.
4. Everything else waits on milestone 1.
