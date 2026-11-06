# Gate: plan questions (batched, .16-2)

Opened: 2026-11-06 · Blocks: every unit in docs/plan.md · Answer format: "accept all defaults", or "Q<n>: <answer>" for the ones to change.

| # | Question | Recommended default |
|---|---|---|
| Q1 | Which lead sources may the scout read? | HN "Freelancer? Seeking freelancer?" monthly thread (public Algolia API) · RemoteOK API (contract tag, with attribution) · We Work Remotely RSS (contract category) · HUNT ATS boards filtered to contract/part-time. **Excluded:** Upwork, Fiverr, LinkedIn (terms), Reddit (commercial API terms). |
| Q2 | Which work categories, and what floor? | AI automation, n8n/Zapier/Make repair, scrapers/Apify, LLM chatbots/RAG, data pipelines. Floor $100 fixed or $25/h; no edtech; no unpaid tests. |
| Q3 | Which model ranks and drafts? | Inside the cloud routine, Claude itself ranks and drafts (subscription, ₹0, no API key). Local/server runs use Ollama. An Anthropic API key only if the routine hits limits (then with a hard spend cap). |
| Q4 | Digest channel? | GitHub issue in private `umesh-sugara/hunt` → GitHub's email to the personal Gmail. No Gmail API, no Telegram. |
| Q5 | Apify actor niche (unit 4)? | The agent runs a demand scan of the Apify Store and proposes 3 niches; Umesh picks one before unit 4 starts. |
| Q6 | Daily run time? | 07:00 IST, once a day. |
| Q7 | Where does the code live? | `self-hunt/` in the private hunt repo, branch `self-hunt` (repo confirmed PRIVATE 2026-11-06). |
| Q8 | Full interactive grill (15–25 questions, one at a time) before approval, or accept this batch? | Accept this batch; a grill can be run later with `/grill "self hunt"`. |

Then approve the three plan docs (docs/intent.md, docs/spec.md, docs/plan.md); approvals are recorded in `qa/gates/plan-approved.md`.

Answered: 2026-11-06 — Q1–Q8 all recommended defaults — Umesh in chat ("Accept all defaults")
