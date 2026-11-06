# Lens: Agent deliverability (AI engineering review)

## Mandate
Judge which of five offers (a) extraction pipeline, (b) RAG install, (c) vertical workflow automation, (d) AI-eval/training contracts, (e) Apify actor a coding agent can deliver >= 70% of, with Umesh doing review and client calls, and what guardrails each needs.

Labelling: "JUDGEMENT" = my engineering estimate, uncited. Everything else carries a citation. Hours are Umesh-hours per sale, JUDGEMENT.

## Findings

1. **Agent capability is real but not unattended-grade.** Early-2025 frontier models "still unable to solve the majority of tasks" on real Upwork-derived work (SWE-Lancer, tasks worth $1M). Dated (Feb 2025 models); direction is improving, so treat it as a floor. Confidence M. [1]
2. **Do not trust felt speed-up.** METR's RCT found experienced devs took 19% longer with AI, and the page says this is "a snapshot of early-2025 AI capabilities". Its Feb 2026 update reportedly says devs are likely more sped up now, with an unreliable central estimate. Implication: gate by acceptance tests, not by agent confidence. Confidence M (update seen via search excerpt only). [2][3]
3. **(a) Data-extraction pipeline, fixed scope: agent can deliver ~80% (JUDGEMENT).** Parsers, schema, retries, tests, README are well-trodden. Umesh hours/sale: ~5-7 (scoping call 1h, proposal edit 0.5h, golden-set sign-off 1.5h, acceptance review 2h, delivery call 1h). Legal gate: scraping public data "generally legal", but under GDPR "all personal data is protected"; copyrighted content needs permission. Confidence M. [4]
4. **(b) RAG "ask your docs" install: agent ~70% (JUDGEMENT).** Agent does ingestion, chunking, retrieval, UI, eval harness. Umesh must own the client's real Q&A set, source-quality judgement and sign-off. Hours/sale: ~8-12 plus ~1-2h/month retainer. Pricing evidence: one agency guide says "The clean structure is a setup fee plus a monthly retainer", setup "mid-four-figure", retainer covers "ongoing accuracy maintenance". Vendor source, so only an anchor; it does not confirm $1.5-3k. Confidence L-M. [5]
5. **RAG acceptance metrics exist and are automatable.** Ragas defines faithfulness as "how factually consistent a response is with the retrieved context". Use faithfulness, context precision and answer relevancy on a client-approved question set as the delivery gate; compare only under the same judge model and prompts. Confidence H (definition), M (thresholds are JUDGEMENT). [6]
6. **(c) Vertical workflow automation: agent ~60-65% (JUDGEMENT), below the bar.** Build is easy, but domain discovery, access to client systems and credentials, and edge-case rules need Umesh. Hours/sale: ~10-15. Demand signal: complex AI work saw "a 45% per-contract earnings bump", while generative/creative work saw earnings "fall 13% while demand nearly doubled" (Upwork index, Jul 2026). Pick scope that is complex enough to pay. Confidence M. [7]
7. **(d) AI-eval/training contracts: the agent must NOT do this work.** Platform rules are by contract human-only: Outlier "evaluations must be your own work rather than written by AI tools"; a Mercor-linked listing says "LLM-generated content is strictly prohibited". An agent writing, labelling or evaluating in his name is a breach and would end the account. Agent role is limited to non-content admin outside the platform (tracking hours, drafting a profile from the proof pack). Umesh hours = 100% of delivery. Confidence M-H (listings, not the full contractor agreements). [8][9]
8. **(d) Pay anchor.** Software-engineering AI-training median $65/hr (322 rates, typical $42.50-90, Oct 2026), but the platform-balanced median across all roles is $43/hr. At 6h/week that is ~24h/month x $65 = ~$1.5k gross (arithmetic, JUDGEMENT; availability to India-based workers is unverified). Confidence M. [10]
9. **(e) Apify actor: agent can build ~85% of code (JUDGEMENT), but income is not "per sale".** Developer share: "You receive 80% of this revenue", with profit = (0.8 x revenue) - platform costs. Users can cap spend per run. Umesh hours: ~6-10 to publish, then maintenance. Confidence H (mechanics). [11]
10. **(e) Maintenance, not building, is the cost.** A developer of 98 Actors reports 15-20 h/week, "5 to 7 hours: Maintenance", revenue "meaningful but inconsistent", and calls it "a real product business with a maintenance backlog". His top earners were not the ones he expected. Confidence M (single anecdote, no revenue disclosed). [12]
11. **Client data: commercial LLM APIs are the safer path, but disclosure is still needed.** Anthropic: "Anthropic may not train models on Customer Content from Services." That does not remove the client-side duty: guidance says a DPA is required and "you must disclose your sub-processors to the controller". Treat each LLM API and host as a sub-processor. Confidence M (T3 guidance; not legal advice). [13][14]
12. **AI-use disclosure on Upwork.** Terms effective 10 Sep 2025 reportedly bar workers from misrepresenting AI work as original, particularly where the client prohibits AI, and "placed the responsibility on the worker to use it ethically and transparently". Secondary source; the primary page returned 403. Confidence M. [15]
13. **Prompt injection is a delivery risk for (a) and (b).** Pipelines that feed client documents or scraped pages to an LLM face indirect injection: it occurs "when an LLM accepts input from external sources, such as websites or files". Needs input/output separation, no tool access from the extraction step, and a test with hostile fixtures. Confidence H. [16]

## Offer scorecard (JUDGEMENT unless cited)
| Offer | Agent share | Umesh h/sale | Verdict |
|---|---|---|---|
| (a) extraction, fixed $300-1.5k | ~80% | 5-7 | Best fit; ship first |
| (b) RAG install + retainer | ~70% | 8-12 + 1-2/mo | Fit, if client supplies eval Q&A |
| (c) vertical automation | ~60-65% | 10-15 | Marginal; needs discovery by Umesh |
| (d) AI-eval/training | 0% (forbidden) | 100% | Human expert work only |
| (e) Apify actor | ~85% build | 6-10, then maintenance | Passive only in name; test one |

## Required guardrails (JUDGEMENT, mapped to repo requirements R7, R11)
- **Claim guard.** Every outward sentence (proposal, profile, README, SOW) must trace to a proof-pack fact ID. The guard fails on unmatched numbers, employers, tools, client names or "I have built X" statements. Umesh's real experience only; no invented portfolio.
- **Human sign-off.** Agent never sends, submits or signs up (Option A). The send step needs Umesh's explicit mark; the delivery step needs his acceptance-test review.
- **Client data.** Written client approval before any client file touches an LLM; use API tiers with no-training terms [13]; no client data in the repo, logs or traces; delete after handover. No Vidysea data or code ever.
- **AI-use disclosure.** One line in every proposal and SOW: "built with AI-assisted tooling, reviewed and tested by me". Honour client AI bans. For (d): no AI authorship at all.
- **Acceptance tests per deliverable.** (a) golden set of >= 50 hand-checked records with field-level precision/recall, row-count reconciliation, idempotent re-run. (b) approved question set scored with faithfulness, context precision, answer relevancy plus "I don't know" cases and a no-source-no-answer rule. (c) scripted end-to-end scenario with failure injection. (e) contract tests on the output schema and a spend-cap test.
- **Handover pack.** README, run book, known limits, test results, cost per run.

## Main delivery risks
- Scope creep on fixed price; mitigate with written acceptance criteria and a change-order clause.
- Scraping terms or personal-data exposure [4]; refuse targets without a lawful basis.
- Silent hallucination in (b); retrieval drift as docs change [5]; retainer must define scope.
- Agent confidence not matching quality [1][2]; Umesh reviews the diff and the test log, not the summary.
- Umesh's 5-8 h/week cap: (a) and (b) together use 13-19 h per sale, so about 1 sale/month at the cap. This bounds revenue more than agent capability.

## Income or risk implications for Umesh
- Lead with (a), then (b). They hit the 70% bar, price in the Upwork "complex work" band [7], and give a natural retainer.
- Treat (d) as a separate, personal-hours income stream that the agent cannot touch. It is the only offer that pays per hour with no sales step, but it consumes the same scarce hours.
- (e) is a cheap experiment (code is agent-built) but expect maintenance load [12]; do not count it toward the INR 1L/2L targets until a first payout lands.
- INR 10L and 1Cr per month cannot come from Umesh's hours on any of these; those need productized or recurring revenue that this lens did not find evidence for.
- Disclosure and client-data discipline are cheap and also protect his Upwork standing [15].

## Unverified / open questions
- Upwork "AI Integration & Automation +50% YoY" and "+34%/hr": not found in pages I could read (Upwork press pages returned 403; the trade article lacked both). The -13% applies to generative/creative work, not "simple AI execution".
- Productized RAG at $1.5-3k + $300-800/mo: no source found; the only anchors are vendor blogs ("mid-four-figure" setup) and anecdotes at $5-15k.
- Whether Mercor/micro1/Turing accept India-resident engineers at the $65 median, and the exact contractor-agreement AI clauses (only job listings and a blog seen).
- Apify Store size (~25.8k Actors) and total developer payouts were only in third-party trackers or search excerpts; no official 2026 figure found.
- Current Upwork Terms text and AI-training opt-out defaults were not read directly.
- Current frontier-agent success rate on SWE-Lancer-style tasks (the cited run is early 2025).

## Sources
[1] T1 SWE-Lancer: Can Frontier LLMs Earn $1 Million from Real-World Freelance Software Engineering? - https://arxiv.org/abs/2502.12115 (seen 2026-11-06) - "frontier models are still unable to solve the majority of tasks."
[2] T1 METR, early-2025 AI and experienced open-source developers - https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/ (seen 2026-11-06) - "when developers use AI tools, they take 19% longer than without"
[3] T3 METR "Changing our Developer Productivity Experiment Design" (Feb 2026), via search excerpt only - https://conffab.com/?p=10163 (seen 2026-11-06) - "likely that developers are more sped up from AI tools now, in early 2026"
[4] T3 Apify blog, Is web scraping legal? - https://blog.apify.com/is-web-scraping-legal/ (seen 2026-11-06) - "Under GDPR, all personal data is protected, and it does not matter at all where the data comes from."
[5] T3 Ciela, RAG chatbot as a service for agencies - https://ciela.ai/blogs/rag-chatbot-as-a-service-for-agencies (seen 2026-11-06) - "The clean structure is a setup fee plus a monthly retainer."
[6] T1 Ragas docs, faithfulness metric - https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/ (seen 2026-11-06) - "measures how factually consistent a response is with the retrieved context."
[7] T2 Staffing Industry Analysts, on Upwork Future Workforce Index 2026 (14 Jul 2026) - https://www.staffingindustry.com/news/global-daily-news/skilled-ai-freelancing-becomes-more-abundant-lucrative (seen 2026-11-06) - "saw per-contract earnings fall 13% while demand nearly doubled."
[8] T3 Self Made Success, Mercor/Outlier work-from-home guide - https://selfmadesuccess.com/mercor-wfh/ (seen 2026-11-06) - "evaluations must be your own work rather than written by AI tools"
[9] T3 Mediabistro listing (Mercor generalist writer), via search excerpt; fetch returned 410 - https://www.mediabistro.com/jobs/3007992992-generalist-writer-content-specialist (seen 2026-11-06) - "LLM-generated content is strictly prohibited"
[10] T2 aitrainer.work pay index, Oct 2026 - https://aitrainer.work/pay-index/2026-10 (seen 2026-11-06) - "Software Engineering" median $65 across 322 rates; typical range "$42.50 to $90."
[11] T1 Apify docs, Pay per event - https://docs.apify.com/platform/actors/publishing/monetize/pay-per-event (seen 2026-11-06) - "You receive 80% of this revenue."
[12] T3 Apify blog, How I built 98 production Actors (Reynaud, 22 Jul 2026) - https://blog.apify.com/building-98-actors-on-apify-store/ (seen 2026-11-06) - "a real product business with a maintenance backlog."
[13] T1 Anthropic Commercial Terms of Service - https://www.anthropic.com/legal/commercial-terms (seen 2026-11-06) - "Anthropic may not train models on Customer Content from Services."
[14] T3 Ciela, client data privacy for AI agencies (GDPR) - https://ciela.ai/blogs/client-data-privacy-for-ai-agencies-gdpr (seen 2026-11-06) - "you must disclose your sub-processors to the controller"
[15] T2 Eurofound platform economy DB on Upwork ToS update - https://apps.eurofound.europa.eu/platformeconomydb/upwork-rolls-out-ai-agent-and-updates-its-global-tos-110274 (seen 2026-11-06) - "placed the responsibility on the worker to use it ethically and transparently."
[16] T1 OWASP GenAI, LLM01 Prompt Injection - https://genai.owasp.org/llmrisk/llm01-prompt-injection/ (seen 2026-11-06) - "Indirect prompt injections occur when an LLM accepts input from external sources, such as websites or files."
