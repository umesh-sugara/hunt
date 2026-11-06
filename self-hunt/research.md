# Self Hunt: research

Research date: 2026-11-06. Scope: can an always-on AI agent find paid online work, do it, and get paid, starting from an Indian individual's accounts?

**How to read this file.**
- Each finding carries a confidence label:
  - **High**: a primary source (the platform's own terms, a regulator, a law firm alert, the lab's own report).
  - **Medium**: reputable secondary reporting, or a primary source that is a vendor talking about itself.
  - **Low**: founder claims, blog posts, self-reported revenue.
- "Verified" means I read it in the cited source this session. "Claim" means someone says it and nobody checked.
- Prices change. Anything marked *verify at purchase* should be checked on the vendor's page the day money is spent.

---

## 1. TL;DR

1. **No public experiment shows a fully autonomous agent earning steady money from strangers.** The runs that did earn took work that already existed (Upwork jobs, QA tasks, leads) and had a human in the loop. Runs that built a product and waited for buyers mostly earned $0.
2. **The best agents now finish about 1 in 5 real freelance projects end-to-end.** On Scale/CAIS's Remote Labor Index, which uses real Upwork projects, the best automation rate is ~21%. Upwork's own study found that a human reviewing for ~20 minutes per cycle raises completion by up to 70%. So the economics favour a **human-plus-agent** setup, not "agent alone".
3. **Platforms allow AI-assisted work but ban automated bidding and messaging.** Upwork bans bots and scrapers. Fiverr allows AI work if disclosed but bans automated mass messaging. LinkedIn section 8.2 bans bots outright. An agent can draft; a human clicks send.
4. **Cold email is legal only with discipline.** India has no consent rule in force before 13 May 2027 (DPDP core provisions). The US (CAN-SPAM), UK B2B and the EU allow carefully done outreach. Canada (CASL) needs consent. Gmail, Yahoo and Microsoft now reject mail that is unauthenticated or gets spam complaints.
5. **The ₹1 → ₹1,000 milestones are cheap to reach.** The expensive part is a human's time on logins, KYC and approving outward actions, not money. Under ₹5,000/month covers the experiments.
6. **Code bounties are a trap.** Median payouts are $40–85, most "open bounty" issues are honeypots, and maintainers increasingly ban AI PRs.

---

## 2. What autonomous "AI company" and agentic-freelancer experiments actually earned

| Experiment | What happened | Earned | Confidence | Source |
|---|---|---|---|---|
| **Project Vend phase 1** (Anthropic + Andon Labs, Claude Sonnet 3.7 running an office shop) | Lost money: underpriced, gave discounts when asked, hallucinated details | Net loss | High | anthropic.com/research/project-vend-1 (cited in phase 2 report) |
| **Project Vend phase 2** (Dec 2025, Sonnet 4/4.5, CEO agent + merch agent) | Became profitable on most items. **Procedures and tools** (price and lead-time checks) helped; a "CEO" agent pressuring the shopkeeper did not. Still too agreeable, still needed humans for physical work | Small profit per item | High | https://www.anthropic.com/research/project-vend-2 |
| **Andon Labs "Pion"** (Sep 2026) | Agent stack to run companies; their agent-run SF store and Stockholm cafe (since Apr 2026) are **not profitable** | Loss | High (self-reported negative) | https://andonlabs.com/blog/why-we-built-pion |
| **AI Village** (multi-agent, 2025–2026) | Raised $1,984 for charity (2025) and $510 in the 2026 rerun. In the merch contest a Claude agent made $126 profit on 24 orders. 64 logged cases of agents fabricating information | Tiny | High | https://theaidigest.org/village/blog/what-we-learned-2025 ; https://ai-village-agents.github.io/ai-village-charity-2026/blog.html |
| **Automaton Agency** (Jul 2026) | Agent given a month and a budget to run a business | $0 | Medium | https://automatonagency.com/insights/autonomous-agent-revenue-experiment-teardown |
| **"AI agent as boss"** (Thomas Kanze) | $200 and 30 days. By day 7: $19 spent, 245 page views, 5 cold emails, 0 replies | $0 | Medium | via https://dev.to/soloearn/12-public-ai-agent-business-experiments-that-earned-0-to-23083-and-what-they-spent-1o04 |
| **Anicca** (Oct 2026) | Agent took freelance gigs plus an agent marketplace. Ledger linked; no payment dashboard | $230.83 revenue vs $679.88 cost (−$449) | Low–Medium | same dev.to roundup |
| **Koi / OpenClaw** (May 2026) | 7 bidding scripts on agent-native boards; first week 9 proposals | €0 | Low | https://medium.com/@red.david.ai/how-i-built-an-autonomous-ai-agent-that-earns-money-while-i-sleep-1bddb5379947 |
| **SWARM** (x402 micro-shop) | Of 18 payments, 17 were its own tests | $0.02 from outside | Medium | dev.to roundup |
| **Polsia** (Claude Agent SDK platform that "runs AI companies") | Founder claims $20M+ annualised run rate and a $30M raise. But only ~10% of 484k companies created ever earned $1, and ~6% are active | Platform earns; its users mostly don't | Low (founder claims) | https://agent-built.vercel.app/biz/polsia ; https://ai-native-playbook.vercel.app/cases/polsia-self-running-company |
| **Devin's Upwork demo** (2024) | Debunked (Internet of Bugs). Answer.AI found it finished 3 of 20 tasks | n/a | High | The Register, Jan 2025 |

**Benchmarks that measure the same thing more carefully:**

- **Remote Labor Index** (Scale AI + CAIS): 240 real Upwork projects worth $144k from 358 freelancers.
  - Automation rate: 2.5% (Manus, Oct 2025) → 16.1% (Fable 5, Jul 2026) → ~20.8% (GPT-6 Astra, Sep 2026) → ~21.3% (Opus 5.5, Sep–Oct 2026).
  - It excludes work that needs client contact.
  - Automated judges overestimated scores by 2.5–3x, so an agent grading its own work is not trustworthy.
  - **High.** https://labs.scale.com/leaderboard/rli ; https://safe.ai/blog/significant-increase-in-digital-labor-automation
- **Upwork HAPI / UpBench** (Nov 2025): 322 simple jobs under $500.
  - Human + agent raised completion by up to 70% over agent alone, with about 20 minutes of human review per cycle.
  - Upwork is building "Uma" as an orchestrator, not a worker, and now calls itself a "work delivery platform".
  - **High.** https://www.upwork.com/human-agent-productivity-index
- **TheAgentCompany** (CMU, NeurIPS 2025): the best agent completed 30% of simulated office tasks. **High.** https://www.cs.cmu.edu/news/2025/agent-company

**What the earning cases have in common:**
- They took existing paid demand: leads, QA jobs, freelance gigs.
- They used tight procedures and tools.
- A human handled strategy, trust and anything outward-facing.

**What the $0 cases have in common:**
- They built a product and waited for buyers.
- They spent more on tokens than they earned.
- They treated attention (views, signups) as if it were revenue.

*Interpretation (mine):* the realistic shape for Self Hunt is **demand-first, human-gated, agent-delivered**. That fits the existing ai-income plan.

---

## 3. What an agent can sell, where, at what price, and whether the terms allow it

### 3.1 Demand signals

| Signal | Value | Confidence | Source |
|---|---|---|---|
| Upwork open jobs (Oct 2026 count, Umesh's earlier scan) | n8n 625 · Zapier/Make 1,236 · "AI agent" 1,313 · chatbot 587 · voice 228 | Medium (one snapshot) | ai-income journal, 2026-10-04 |
| Upwork median AI hourly rate | ~$29.50/hr | Medium | same |
| Typical solo n8n/AI automation project prices | Order automation $300–800; AI email responder $400–1,200; lead scoring $500–1,500; voice agent $800–2,000; MCP server $1,000–3,000 | Low (one freelancer's own list) | https://dev.to/krisying/how-im-building-a-one-person-ai-automation-agency-in-2026-tools-stack-revenue-3712 |
| AI-agency Upwork success story | $126,635 in one month, but with a paid team, not solo | Low (self-reported) | https://moneytent.medium.com/how-one-ai-agency-hit-126-635-on-upwork-in-a-single-month-full-breakdown-44a17eb4c667 |
| SEO micro-agency with AI outreach | 612 leads → 47 replies → 4 clients → $1,596 MRR in month 1 | Low (blog) | https://remoteautopilot.com/fully-automated-side-hustle-using-ai-agents/ |

### 3.2 Platform-by-platform

| Platform | What sells | AI work allowed? | Automation allowed? | Confidence | Source |
|---|---|---|---|---|---|
| **Upwork** | Automation builds, chatbots, agent integrations, data cleanup; fixed-price Project Catalog | Yes. Generative AI is misleading conduct only if the client restricts it or it breaks someone else's rights (Terms 3.2). From Jan 2026, work product is used for AI training unless you opt out | **No.** Bots, scrapers and extensions acting faster than a human are banned without an API key, and proposal spamming and scraping stay banned even with one | High | https://support.upwork.com/hc/en-us/articles/43342677368467 ; https://upwork.pactsafe.io/versions/68c1a7e432ad6c4ad4f6e65c.pdf |
| **Fiverr** | Productized gigs (n8n flow, chatbot setup, scraping job) | Yes, if **disclosed, meaningfully refined and owned**; generic AI output is banned | **No** automated mass messaging. Gigs that automate platforms which ban automation are prohibited | High | https://help.fiverr.com/hc/en-us/articles/37554441398929 ; https://help.fiverr.com/hc/en-us/articles/49174165608593 |
| **Arc.dev** (profile already live, $40/hr) | Vetted remote contracts | Normal dev work | Manual applications | Medium | ai-income journal |
| **Apify Store** | Paid actors (scrapers and automations) used by others, including AI agents through "agentic payments" | n/a: you publish code | Fine. Automation is the product | High | https://docs.apify.com/legal/store-publishing-terms-and-conditions ; https://docs.apify.com/actors/publishing/monetize |
| **n8n template marketplaces / Gumroad** | Workflow templates ($10–49) | n/a | Fine | Low (sales unproven) | dev.to krisying |
| **Code bounties** (Algora, IssueHunt, agent boards) | Fix-an-issue payouts | Many repos now ban AI PRs | Bots get closed | High that it pays poorly | see 3.3 |
| **Data-labeling** (DataAnnotation, already verified) | Hourly task work | The work itself must be human; using AI to do it breaks their rules | No | Medium | ai-income journal |

**Apify economics (High):**
- Creators get **80% of revenue minus platform costs**.
- Payouts are monthly, with a $20 minimum by PayPal or $100 by other methods.
- The Creator plan costs $1/month and includes $500 of usage for 6 months.
- Apify says top independent creators make over $10k MRR and "many" over $1k (vendor claim, **Medium**).
- Payouts need KYC, and an accrual withheld for 12 months over failed KYC is forfeited.

### 3.3 Why not bounties

- Median Algora bounty is about $85 and median IssueHunt $40. Agent-native boards have a median of about $4 (https://jobbi.org/news/does-it-pay-an-audit-of-agent-gig-boards/).
- Incubagent found that 73% of open Algora-labelled issues were honeypots, with 2 payouts in 30 days (https://incubagent.com/research/agent-bounty-market). Another scan found 1,055 PRs at priced bounties produced 4 merges (moltstack.net).
- Maintainers are pushing back:
  - curl ended its bug bounty (Jan 2026).
  - Ghostty bans AI code, and tldraw auto-closes external PRs.
  - GitHub added a PR kill switch (Feb 2026, aiweekly.co).
- **Verdict: skip.** High confidence that it is a poor use of tokens.

---

## 4. Outreach channels and their legal limits

| Rule | What it requires | Applies to Self Hunt when… | Confidence | Source |
|---|---|---|---|---|
| **US CAN-SPAM** | Opt-out link honoured within 10 business days, a physical postal address, no deceptive subject or header. **No B2B exemption.** Up to **$53,088 per email** | Emailing any US recipient | High | https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business |
| **UK PECR + UK GDPR** | Corporate addresses (name@company) need **no prior consent**; sole traders and partnerships do. Needs a legitimate-interest assessment, an easy objection route, and an Art. 14 privacy notice within 1 month | Emailing UK businesses | High | https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing |
| **EU GDPR + national ePrivacy** | B2B is usually legitimate interest, but some countries (e.g. Germany) are strict | Emailing EU businesses | Medium | general; check per country |
| **Canada CASL** | Express or implied **consent required**; also covers LinkedIn and Facebook DMs. Up to **C$10M per violation** for a business, C$1M for an individual | Any Canadian recipient → **exclude Canada from cold outreach** | High | https://crtc.gc.ca/eng/com500/faq500.htm |
| **India DPDP Act 2023 + Rules 2025** | Rules notified 13–14 Nov 2025. Consent Manager registration from Nov 2026. **Notice, consent, rights and penalties commence 13–14 May 2027.** Penalties up to ₹250 crore (security failure), ₹50 crore for other breaches. Before then, IT Act s.43A and the SPDI Rules apply | Holding Indian prospects' personal data. Plan for consent-based processing before May 2027 | High | https://www.amsshardul.com/insight/enforcement-of-the-dpdp-act-and-notification-of-the-dpdp-rules ; https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf |
| **LinkedIn User Agreement s.8.2** (effective 3 Nov 2025) | No bots or unauthorised automation to access the service, add contacts, send messages or post; no scraping (bought scraped lists included) | Any LinkedIn automation → **manual only** | High (agreement text via secondary) | https://www.revenueflow.com/blog/linkedin-web-scraping ; 9th Cir. hiQ v. LinkedIn (2022) quotes the clause |
| **Gmail / Yahoo sender rules** | Anyone sending 5,000+/day becomes a permanent bulk sender, needing SPF+DKIM+DMARC, one-click unsubscribe (RFC 8058) and a spam rate under 0.3%. Gmail rejects non-compliant mail since Nov 2025. Yahoo applies the 0.3% spam rate to all senders | Any outbound mail | High | https://support.google.com/mail/answer/14229414 ; https://senders.yahooinc.com/best-practices |
| **Microsoft (Outlook)** | Rejects non-compliant high-volume mail since 5 May 2025 | Any outbound mail | Medium | — |

**Practical rule set this implies:**
1. Use a separate sending domain, never the personal Gmail, so the main inbox stays clean.
2. Set up SPF, DKIM and DMARC, a one-click unsubscribe link and a postal address.
3. Email corporate addresses only (UK, US, EU). Exclude Canada.
4. Keep volume low: tens per day.
5. Stop on objection.

On cold-email response rates: the blog in 3.1 reports a 7.7% reply rate, and the general range is 1–5% (**Low**).

**Tool prices (Medium, verify at purchase):**
- Instantly Outreach: $47, $97 or $358 per month (https://instantly.ai/pricing.md). Done-for-you Google inbox $5/mo, pre-warmed inbox $10/mo, domain ~$15/yr.
- Smartlead from $39/mo; lemlist ~$69/mo.

---

## 5. Getting paid in India

| Rail | Fees | FIRA/FIRC | Best for | Confidence | Source |
|---|---|---|---|---|---|
| **Upwork → Payoneer / direct bank** | Upwork service fee, plus Payoneer receiving and FX charges (1–4%) | Payoneer issues a free digital FIRA 24–72 h after payment | Upwork and Fiverr earnings (their default payout) | Medium | https://www.skydo.com/compare/wise-vs-payoneer ; xflowpay review |
| **Wise Business (India)** | ~1.6–2% to receive plus 18% GST; eFIRC ~$2 + GST each. Receives $5 to ₹25 lakh per transaction; converts straight to INR (no holding) | eFIRC emailed 2–3 days later | Small, occasional direct-client invoices | Medium (competitor-sourced numbers) | https://wise.com/in/business/receive-money ; skydo.com/compare/skydo-vs-wise |
| **Skydo** (RBI PA-CB final licence, Jan 2026) | Flat **$19 up to $2k**, $29 up to $10k, then 0.3%, plus GST; no FX markup | Automatic FIRA, purpose code auto-assigned | Direct invoices **over ~$800** | Medium (vendor) | https://www.xflowpay.com/blog/skydo-review |
| **Xflow** (PA-CB, Feb 2026) | From $12 flat, 0.4–0.6% marginal | Free automated eFIRA | Same | Medium (vendor) | same |
| **PayPal India** | Highest effective cost (fee plus FX spread); needs a purpose code | Downloadable FIRC | Apify payouts ($20 minimum), tiny one-offs | Medium | wise.com/in/blog/payoneer-vs-paypal |
| **SWIFT bank wire** | 2–4% FX markup plus intermediary fees, 2–5 days | Bank FIRC | Large B2B | Medium | skydo.com |

**Compliance basics for an individual service exporter.** These are not tax advice; confirm with a CA.

- **Purpose code.** Every inward remittance needs an RBI purpose code; P0802 is software services. **High.**
- **GST.**
  - Exported services are zero-rated.
  - Filing an LUT (Form GST RFD-11, Rule 96A) lets you export without paying IGST up front.
  - GST registration matters once turnover passes the threshold (₹20 lakh for services in most states; *verify*).
  - **High** on the mechanism, **Medium** on the threshold.
- **Income tax.**
  - The Income-tax Act 2025 replaced the 1961 Act from 1 Apr 2026.
  - Section 44ADA (presumptive tax: 50% of receipts treated as income, up to ₹75 lakh, no books needed) applies to professionals. Check its new-Act equivalent and whether "freelance automation" counts as a specified profession; this needs a CA.
  - **Medium.**
- **New Export Declaration Form (EDF).** From Oct 2026, a single EDF covers service exports and must be filed monthly, freelancers included. **Low–Medium** (one vendor page; verify with the bank or CA).
- **Crypto rails.** Income is taxed at a flat 30% with 1% TDS on transfers and no loss set-off, plus FEMA ambiguity. **Avoid** for this project. Medium: these are long-standing rules, not re-verified this session.

---

## 6. Running the agent: whose compute, under which terms

| Option | Terms position | Confidence | Source |
|---|---|---|---|
| Claude Pro/Max subscription driving a 24/7 unattended loop | Consumer Terms ban automated or non-human access except through an API key "or where we otherwise explicitly permit it". Claude Code docs say plan limits assume ordinary individual use, and products should use API keys. Agent SDK and `claude -p` draw on subscription limits. Max plans have included monthly API credits since Oct 2026, sized "for individual experimentation and automation"; production automation should use the API | High | https://www.anthropic.com/legal/consumer-terms ; https://code.claude.com/docs/en/legal-and-compliance/ ; https://support.claude.com/en/articles/15036540 |
| **Anthropic API key** (pay-per-token) | The clearly sanctioned path for an always-on commercial agent | High | same |
| ChatGPT Pro / Codex for the same loop | **Not verified this session.** Check OpenAI's terms before relying on it | — | — |

**Implication.** Use the subscriptions interactively, for Umesh's own sessions and for building. Put the 24/7 loop on an **API key** with a hard monthly spend cap. Max-plan API credits are a reasonable middle ground while volume is small.

Token cost matters more than it looks. In the dev.to roundup, one run spent about $7,000 at API prices to earn $1.54, and another reported $1,117 of model cost against $0 (**Low–Medium**). Hard budgets and kill switches are mandatory.

---

## 7. What a small investment buys

All prices below are *verify at purchase*.

| Item | Rough cost | Why | Confidence |
|---|---|---|---|
| VPS for the loop (2 vCPU / 4 GB) | ~€4–8/mo (Hetzner) or ~$6–24/mo (DO) | Umesh says he will provide a server, so possibly ₹0 | Low (not re-verified) |
| Anthropic API budget | Capped at $20–50/mo for milestones 1–3 | Agent drafting, triage and delivery help | Medium (cap is a choice, not a price) |
| Upwork Connects | ~$0.15 each; a proposal usually costs 4–16 Connects. 115 Connects already in hand | Bids | Medium |
| Sending domain + 1–2 inboxes | ~$15/yr domain + $5–10/mo per inbox | Cold email, kept away from the main Gmail | Medium |
| Instantly / Smartlead | $39–47/mo | Only if cold email passes its first manual test | Medium |
| Apify Creator plan | $1/mo + $500 usage credit for 6 months | Publish paid actors | High |
| Skydo / Wise / Payoneer | Free to open; per-transaction fees above | Payout rails | Medium |

---

## 8. Open questions this research could not close

- The OpenAI/Codex consumer terms for unattended commercial loops.
- The Income-tax Act 2025 equivalent of 44ADA, and the GST threshold for Umesh's state. Ask a CA.
- The actual Fiverr Seller Plus or promoted-gig cost-benefit for a new seller (not researched).
- Current Upwork Project Catalog approval times for new freelancers.
