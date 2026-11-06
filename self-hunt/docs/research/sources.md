# Source pool for the Self Hunt STORM run (earning paths 2026)

Built 2026-11-06 from the six lens files in docs/research/lenses/. Deduplicated by URL (Upwork Help articles are matched on their numeric article id, because the same article appears under different slugs). 157 unique sources from 167 per-lens citations.

Columns:
- n: global reference number, used as [n] in earning-paths-2026.md and earning-paths-2026.html.
- Tier: T1 primary/official (vendor pages are T1 for what the vendor offers, interested for comparative claims), T2 reputable press or large dataset, T3 blog/forum/anecdote. The best tier is kept when lenses disagreed; no URL had conflicting tiers in this run.
- Used by: lens name and that lens's own local number, so the supporting quote can be found in the lens file.
- Cited in brief: whether earning-paths-2026.md cites it.
- Verify: verdict from docs/research/verify.md (stage 5, grade B, 77 claims). PASS = checked and supports the claim as used; DEMOTE = kept, with a stated scope or number correction that is applied in the brief; DROP = dead source, dependent claim deleted; UNREACHABLE = fetch blocked (403) or rate-limited (429), claim unverified or snippet-corroborated only; PENDING = not in the verifier's sample. A source with several claims shows the worst verdict. [10] and [11] were retiered to T3 by the verifier. A separate critic pass was not run.

Lens-level notes: the platform-tos lens also points to two agent-deliverability sources (Outlier and Mercor AI-content rules) which are rows below. Items marked (P) or "via search excerpt" in the lens files stay marked there.

| n | Tier | Title | URL | Used by | Cited in brief | Verify |
|---|---|---|---|---|---|---|
| 1 | T1 | Upwork Q1 2026 results | https://investors.upwork.com/news-releases/news-release-details/upwork-reports-first-quarter-2026-financial-results | practitioner[1], economist[3] | yes | PASS (403; release confirmed by SEC 8-K and search snippet) |
| 2 | T1 | Upwork Future Workforce Index 2026 | https://www.upwork.com/research/research-future-workforce-index-2026 | practitioner[2], skeptic[1], economist[6] | yes | DEMOTE (403; -28% only in search summaries) |
| 3 | T1 | Upwork FWI press release | https://investors.upwork.com/news-releases/news-release-details/upworks-future-workforce-index-2026-how-ai-redefining-value-work | practitioner[3], skeptic[2] | no | PENDING |
| 4 | T1 | Upwork In-Demand Skills 2026 | https://www.upwork.com/research/in-demand-skills-2026 | practitioner[4] | yes | PASS (403; snippet/press corroborated) |
| 5 | T1 | Upwork Monthly Hiring Insights Aug 2026 | https://www.upwork.com/research/upwork-monthly-hiring-insights-august-2026 | practitioner[5], economist[4] | no | PENDING |
| 6 | T1 | Upwork Help, Fixed-Price Payment Protection | https://support.upwork.com/hc/en-us/articles/211063748-Fixed-price-protection-for-freelancers | practitioner[6], skeptic[10] | yes | PASS (403; snippet corroborated) |
| 7 | T1 | Upwork Help, How Upwork protects your payments | https://support.upwork.com/hc/en-us/articles/211062568-How-Upwork-protects-your-payments | practitioner[7] | no | PENDING |
| 8 | T1 | Upwork Help, Freelancer Service Fee | https://support.upwork.com/hc/en-us/articles/211062538-Learn-about-the-Freelancer-Service-Fee | practitioner[8], economist[16] | yes | UNREACHABLE (403; third-party blogs agree on 0-15%) |
| 9 | T1 | Upwork Resources, Connects | https://www.upwork.com/resources/maximizing-your-upwork-connects | practitioner[9], skeptic[5] | yes | UNREACHABLE (403; third-party only) |
| 10 | T3 | Upsight, What predicts an Upwork reply (9,816 proposals) | https://www.upsight.fyi/blog/what-predicts-an-upwork-reply | practitioner[10] | yes | DEMOTE (one agency's data, retiered T3) |
| 11 | T3 | Upsight blog index (79,245 jobs; 1,040 sends) | https://www.upsight.fyi/blog | practitioner[11] | yes | DEMOTE (figure is at 12 h after posting, retiered T3) |
| 12 | T2 | Upwatcher AI freelance market May 2026 | https://www.upwatcher.io/market/ai/ | practitioner[12] | yes | PASS |
| 13 | T3 | SQ Magazine Upwork statistics 2026 | https://sqmagazine.co.uk/upwork-statistics/ | practitioner[13] | no | PENDING |
| 14 | T1 | Toptal, Why 3% | https://www.toptal.com/top-3-percent | practitioner[14] | yes | PASS |
| 15 | T1 | Toptal talent FAQ | https://www.toptal.com/freelance-jobs/faq | practitioner[15] | no | PENDING |
| 16 | T1 | Contra | https://contra.com/features/get-discovered | practitioner[16] | yes | PENDING |
| 17 | T1 | Arc pricing | https://arc.dev/pricing | practitioner[17] | no | PENDING |
| 18 | T3 | Taskip AI automation pricing 2026 | https://taskip.net/ai-automation-agency-pricing | practitioner[18], economist[13] | yes | PASS |
| 19 | T3 | The Crunch agency cost | https://thecrunch.io/ai-automation-agency-cost | practitioner[19] | yes | PENDING |
| 20 | T3 | Yehonatan web scraping price guide | https://yehonatandev.com/blog/how-much-does-web-scraping-cost | practitioner[20] | yes | PASS |
| 21 | T3 | AI Business, chatbot builder income report | https://aibusiness.vc/solo/ai-chatbot-builder-5k-month | practitioner[21] | yes | UNREACHABLE (429 rate-limited; not read) |
| 22 | T3 | Solo Unicorn Club e-08 | https://www.solounicorn.club/blog/e-08 | practitioner[22] | no | DROP (404 dead link; dependent claim deleted) |
| 23 | T3 | Reddit r/IndiaCareers freelancing journey | https://www.reddit.com/r/IndiaCareers/comments/1x8nhk4/my_freelancing_journey_made_70_lakh_over_the/ | practitioner[23] | yes | PENDING |
| 24 | T3 | Beginners in AI, agency success story | https://beginnersinai.org/ai-agency-success-story | practitioner[24] | yes | PASS |
| 25 | T3 | Client Ascension case study (program marketing) | https://www.clientascension.io/case-studies/doby-lanete | practitioner[25] | no | PENDING |
| 26 | T3 | Simon Aytes invoice intelligence case study | https://saytes.io/case-studies/invoice-intelligence | practitioner[26] | no | PENDING |
| 27 | T3 | DEV Community, RAG chatbots for clients | https://dev.to/dharanidharan_d_tech/how-to-build-rag-chatbots-for-clients-as-a-freelancer-36n6 | practitioner[27] | yes | PENDING |
| 28 | T3 | Alex Berman SOW example | https://alexberman.com/statement-of-work-example | practitioner[28] | yes | PENDING |
| 29 | T3 | Freelance Atlas cold email | https://freelanceatlas.com/cold-email-for-freelancers-templates | practitioner[29] | yes | PASS |
| 30 | T3 | Reachkit cold email for freelancers | https://reachkit.ai/blog/cold-email-for-freelancers | practitioner[30] | yes | PASS |
| 31 | T3 | Siddharth Puri, freelancing from India | https://www.siddharthpuri.com/blog/how-to-start-freelancing-from-india-2026 | practitioner[31] | no | PENDING |
| 32 | T3 | ONROL AI freelancers India playbook | https://onrol.in/blog/ai-for-freelancers-income-playbook-india-2026 | practitioner[32] | no | PENDING |
| 33 | T3 | OnJob.io India developer income | https://onjob.io/blog/freelance-developer-income-in-india-2026 | practitioner[33] | no | PENDING |
| 34 | T3 | EarnifyHub freelance AI/LLM | https://earnifyhub.com/blog/freelancing/freelance-ai-prompt-engineering-llm-2026 | practitioner[34] | yes | PENDING |
| 35 | T3 | Cold DM Calculator case study | https://www.colddmcalculator.com/blog/cold-dm-case-study-freelancer | practitioner[35] | no | PENDING |
| 36 | T3 | Cadence, Arc vs Toptal | https://cadence.withremote.ai/blog/arc-vs-toptal | practitioner[36] | no | PENDING |
| 37 | T2 | Nielsen, summary of Siddiq & Zhang (UCLA) | https://jakobnielsenphd.substack.com/p/ai-skills-gap | skeptic[3] | yes | PASS |
| 38 | T1 | Upwork Connects Calculator | https://www.upwork.com/tools/connects-calculator | skeptic[4] | yes | UNREACHABLE (403; third-party only) |
| 39 | T3 | FreelanceNation Connects cost | https://freelancenation.com/upwork-connects-cost | skeptic[6] | no | PENDING |
| 40 | T3 | r/Upwork response-rate thread | https://www.reddit.com/r/Upwork/comments/1rxi6td/whats_your_actual_response_rate_on_proposals_i/ | skeptic[7] | yes | PENDING |
| 41 | T3 | r/Upwork one-month experiment | https://www.reddit.com/r/Upwork/comments/1dfpus9/i_took_upwork_seriously_for_a_month_here_are_the/ | skeptic[8] | no | PENDING |
| 42 | T1 | Upwork Scams FAQ | https://support.upwork.com/hc/en-us/articles/34385274054547-Scams-Frequently-Asked-Questions | skeptic[9] | no | PENDING |
| 43 | T3 | r/UpworkOfficial suspension | https://www.reddit.com/r/UpworkOfficial/comments/1vh5ygr/permanently_suspended_since_jan_3rd_lost_20?sort=new | skeptic[11] | yes | PENDING |
| 44 | T3 | r/n8n agency year in review | https://www.reddit.com/r/n8n/comments/1q2youh/a_year_in_review_my_2025_summarised_for_aspiring | skeptic[12] | yes | PENDING |
| 45 | T3 | r/developersIndia upfront-payment story | https://www.reddit.com/r/developersIndia/comments/1or1rvl/comment/nnnfgi4?sort=new | skeptic[13] | no | PENDING |
| 46 | T3 | r/EntrepreneurRideAlong agency post | https://www.reddit.com/r/EntrepreneurRideAlong/comments/1ss28fp/running_an_ai_automation_agency_for_service | skeptic[14] | no | PENDING |
| 47 | T2 | The Verge, Mercor trainers | https://www.theverge.com/cs/features/877388/white-collar-workers-training-ai-mercor | skeptic[15] | yes | PENDING |
| 48 | T2 | Business Insider, Mercor Meta project | https://www.businessinsider.com/mercor-cuts-contractors-meta-project-less-money-musen-nova-ai-2025-11 | skeptic[16] | yes | PENDING |
| 49 | T1 | Mercor Talent docs | https://talent.docs.mercor.com/support/project | skeptic[17] | yes | PENDING |
| 50 | T2 | Business Insider, Handshake AI | https://www.businessinsider.com/contractors-claim-unpaid-wages-handshake-ai-suspended-accounts-2026-2 | skeptic[18] | no | PENDING |
| 51 | T3 | Annotation Academy, DataAnnotation review | https://annotation.academy/blog/is-dataannotation-tech-legit | skeptic[19] | yes | PASS |
| 52 | T3 | Indeed Outlier AI review | https://www.indeed.com/cmp/Outlier-Ai/reviews/volatile-and-unpredictable-contract-experience?id=b329d6c759f776af | skeptic[20] | yes | PENDING |
| 53 | T2 | B17 News, Scale AI | https://b17news.com/metas-scale-ai-deal-has-clients-like-google-halting-projects-contractors-scrambling-and-one-investor-bailing-out | skeptic[21] | no | PENDING |
| 54 | T1 | FTC Operation AI Comply | https://www.ftc.gov/news-events/news/press-releases/2024/09/ftc-announces-crackdown-deceptive-ai-claims-schemes | skeptic[22] | yes | PENDING |
| 55 | T1 | FTC Automators AI | https://www.ftc.gov/news-events/news/press-releases/2024/02/ftc-action-leads-ban-owners-automators-ai-e-commerce-money-making-scheme | skeptic[23] | yes | PENDING |
| 56 | T1 | FTC Air AI | https://www.ftc.gov/news-events/news/press-releases/2025/08/ftc-sues-stop-air-ai-using-deceptive-claims-about-business-growth-earnings-potential-refund | skeptic[24] | yes | PENDING |
| 57 | T1 | FTC Click Profit | https://www.ftc.gov/news-events/news/press-releases/2025/08/ftc-case-against-e-commerce-business-opportunity-scheme-its-operators-results-permanent-ban-industry | skeptic[25] | yes | PENDING |
| 58 | T3 | r/SaaS AI agency profitability | https://www.reddit.com/r/SaaS/comments/1uyuci0/be_honest_are_ai_automation_agencies_still/ | skeptic[26] | no | PENDING |
| 59 | T3 | r/n8n "AAA feel like a scam" | https://www.reddit.com/r/n8n/comments/1tnlfsr/ai_automation_agencies_aaa_feel_like_a_massive/ | skeptic[27] | no | PENDING |
| 60 | T3 | r/startups n8n agency exit | https://www.reddit.com/r/startups/comments/1syrmkm/i_built_an_n8nfirst_automationai_agency_great/ | skeptic[28] | no | PENDING |
| 61 | T3 | r/AiAutomations client churn | https://www.reddit.com/r/AiAutomations/comments/1s4kyeh/i_kept_losing_ai_agency_clients_who_couldnt_see | skeptic[29] | no | PENDING |
| 62 | T3 | r/n8n freelancing thread | https://www.reddit.com/r/n8n/comments/1vocbhg/title_is_n8n_ai_agents_worth_learning_for/ | skeptic[30] | yes | PENDING |
| 63 | T3 | r/AI_Agents "$100k+" post (self-reported) | https://www.reddit.com/r/AI_Agents/comments/1uhygeo/ive_made_100k_building_ai_automations_and_ill | skeptic[31] | yes | PENDING |
| 64 | T3 | Scoutr, 8,817 startups (TrustMRR data) | https://www.scoutr.dev/blog/indie-startup-revenue-report | skeptic[32], skeptic[33] | yes | PASS |
| 65 | T3 | BigIdeasDB startup failure stats | https://bigideasdb.com/startup-failure-statistics-2026 | skeptic[34] | no | PENDING |
| 66 | T2 | IndieMakerList indie hacker statistics | https://indiemakerlist.com/research/indie-hacker-statistics | skeptic[35] | no | PENDING |
| 67 | T2 | Bankrate side-hustle survey | https://www.bankrate.com/press-releases/fewer-americans-have-a-side-hustle-in-2025 | skeptic[36] | no | PENDING |
| 68 | T1 | BLS Table A-16 (Sep 2026) | https://www.bls.gov/news.release/empsit.t16.htm?daily | skeptic[37] | no | PENDING |
| 69 | T2 | NBC News on Parekh | https://www.nbcnews.com/tech/internet/man-goes-viral-working-four-startups-time-rcna216890 | skeptic[38] | yes | PENDING |
| 70 | T3 | Fello AI on Parekh | https://felloai.com/meet-soham-parekh-one-engineer-who-worked-for-10-yc-startups-at-once/ | skeptic[39] | no | PENDING |
| 71 | T2 | Pragmatic Engineer on Parekh | https://newsletter.pragmaticengineer.com/p/the-10x-overlemployed-engineer | skeptic[40] | yes | PENDING |
| 72 | T2 | Business Insider on Parekh | https://www.businessinsider.com/soham-parekh-tech-world-abuzz-worked-multiple-startups-simultaneously-overemployed-2025-7 | skeptic[41] | yes | PENDING |
| 73 | T3 | Rankid overemployment explainer | https://www.rankid.dev/blog/overemployment | skeptic[42] | no | PENDING |
| 74 | T2 | Business Insider overemployment, June 2026 | https://www.businessinsider.com/overemployment-surviving-return-office-mandates-layoffs-employee-monitoring-tech-workers-2026-6?IR=T | skeptic[43] | no | PENDING |
| 75 | T3 | agentr.global hiring blind spot | https://agentr.global/blog/overemployment-hiring-blind-spot | skeptic[44] | no | PENDING |
| 76 | T3 | r/developersIndia client acquisition | https://www.reddit.com/r/developersIndia/comments/1wejt3x/indian_freelancersdevs_how_are_you_actually/ | skeptic[45] | no | PENDING |
| 77 | T1 | Upwork, How Generative AI Adds Value | https://www.upwork.com/research/generative-ai-work-value | skeptic[46] | no | PENDING |
| 78 | T1 | RBI home page, reference rate | https://www.rbi.org.in/ | economist[1] | yes | PASS (arithmetic 10L range corrected in brief) |
| 79 | T3 | Wise USD to INR | https://wise.com/in/currency-converter/usd-to-inr-rate | economist[2] | no | PENDING |
| 80 | T2 | Upwork Q1 2026 call transcript | https://www.fool.com/earnings/call-transcripts/2026/05/12/upwork-upwk-q1-2026-earnings-transcript/ | economist[5] | yes | PASS |
| 81 | T2 | AITraining.jobs roles | https://aitraining.jobs/roles | economist[7] | yes | DEMOTE (scope: $60 = coding evaluation only) |
| 82 | T2 | AITraining.jobs pay report 2026 | https://aitraining.jobs/ai-training-pay-report | economist[8] | yes | DEMOTE (Mercor is $75, not $78) |
| 83 | T1 | DataAnnotation FAQs (platform's own claim) | https://dataannotation.tech/faqs | economist[9] | yes | PASS |
| 84 | T2 | HumanSourcer AI training pay | https://www.humansourcer.com/ai-training-pay | economist[10] | yes | PENDING |
| 85 | T3 | Annotation Academy | https://annotation.academy/blog/best-ai-training-platforms-to-earn-money | economist[11] | yes | PENDING |
| 86 | T3 | aitrainer.work micro1 vs Turing | https://aitrainer.work/compare/micro1-vs-turing | economist[12] | yes | PENDING |
| 87 | T3 | Neuronify AI consulting rates | https://neuronify.com/ai-consulting-rates | economist[14] | yes | PENDING |
| 88 | T3 | Damongo AI consultant rates | https://damongo.com/freelance-ai-consultant-rates-2026/ | economist[15] | yes | PENDING |
| 89 | T3 | Xflow, Payoneer charges India | https://www.xflowpay.com/blog/payoneer-charges | economist[17] | yes | PENDING |
| 90 | T3 | LevelUp, Upwork in India | https://www.levelupupwork.com/upwork/india | economist[18] | yes | PASS |
| 91 | T3 | EmailBison citing Instantly 2026 | https://emailbison.com/blogs/cold-email-saas-startup | economist[19] | yes | PASS |
| 92 | T2 | Sales.co cold email benchmarks | https://sales.co/research/cold-email-conversion-rate-benchmarks | economist[20] | yes | DEMOTE (divides by emails sent; not 'net-new') |
| 93 | T2 | Sales.co reply rate by month | https://sales.co/research/cold-email-reply-rates-by-year | economist[21] | yes | DEMOTE (divides by contacts; Sep 2026 partial month) |
| 94 | T3 | toflow B2B outbound benchmarks | http://toflow.ai/blog/b2b-outbound-benchmarks-2026 | economist[22] | yes | PENDING |
| 95 | T3 | SmartReach State of Cold Email 2026 | https://smartreach.io/reports/state-of-cold-email/the-state-of-cold-email-2026.pdf | economist[23] | yes | PENDING |
| 96 | T3 | Chief Revenue Buddy | https://chiefrevenuebuddy.com/blog/sales-benchmarks-2026 | economist[24] | yes | PENDING |
| 97 | T3 | Rushilo AI agency salary | https://rushilo.com/blog/ai-automation-agency-salary-realistic | economist[25] | yes | PASS |
| 98 | T3 | Growleady cold email benchmarks | https://growleady.io/benchmarks/cold-email/ | economist[26] | yes | PENDING |
| 99 | T3 | SaaS Century agency income | https://saascentury.com/ai-automation-agency-income-2025-2026-how-much/ | economist[27] | no | PENDING |
| 100 | T3 | Ronin on X (self-reported, unaudited) | https://x.com/DeRonin_/status/2062301065312407891 | economist[28] | no | PENDING |
| 101 | T2 | Stripe, top solo founder traits | https://stripe.com/blog/top-solo-founder-traits | economist[29] | yes | DEMOTE (scope: Stripe Atlas, first six months) |
| 102 | T3 | ONEPC one-person companies | https://onepc.org/stats/one-person-companies-million-dollar-2026 | economist[30] | no | PENDING |
| 103 | T3 | Remarkable Magazine | https://remarkablemag.com/solo-founder-vs-co-founder-what-the-data-shows | economist[31] | yes | DEMOTE (a portfolio, not one product) |
| 104 | T1 | CBIC CGST Act s.22 | https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/acts/2017_CGST_act/active/chapter6/section22_v1.00.html | economist[32] | yes | PASS |
| 105 | T3 | KSMG export of services GST | https://ksmg.co/explainers/gst-registration/export-of-services | economist[33] | yes | PENDING |
| 106 | T1 | CBIC IGST Act s.16 | https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/acts/2017_IGST_Act/active/chaptervii/section16_v1.00.html | economist[34] | no | PENDING |
| 107 | T3 | Ciela AI agency income | https://ciela.ai/blogs/how-much-money-can-you-make-ai-automation-agency | economist[35] | yes | DEMOTE (two tiers were fused) |
| 108 | T1 | Income Tax Dept s.44ADA | https://www.incometaxindia.gov.in/w/section-44ada-4 | economist[35a] | yes | UNREACHABLE (403; unread, [113] is the only verified source for 50L/75L) |
| 109 | T3 | Automated Client Acquisition | https://www.automatedclientacquisition.com/blog/how-much-can-you-make-ai-automation-agency | economist[36] | yes | PASS |
| 110 | T3 | CTC Calculator India freelancer tax | https://www.ctccalculatorindia.com/blogs/freelancer-tax-guide-india | economist[36a] | yes | PENDING |
| 111 | T3 | AI Business, agency to $100K | https://aibusiness.vc/solo/ai-agency-owner-100k | economist[37] | no | PENDING |
| 112 | T3 | Section 58 of Income Tax Act 2025 (blog) | https://taxbymanish.blogspot.com/2026/02/section-58-of-income-tax-act-2025.html?m=0 | india-tax[1] | yes | DEMOTE (no 2026-27 start date on page) |
| 113 | T3 | Income-tax Act 2025 s.58 text (eztax) | https://eztax.in/income-tax-act-2025/section-58 | india-tax[2] | yes | PASS |
| 114 | T1 | File ITR-4 (Sugam), e-filing help | http://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/file-itr-4-sugam-online | india-tax[3] | yes | PASS |
| 115 | T3 | Section 44ADA (ClearTax) | https://cleartax.in/s/section-44ada | india-tax[4] | yes | PENDING |
| 116 | T3 | 44ADA of Income Tax Act (Skydo) | https://skydo.com/blog/44ada-of-income-tax-act | india-tax[5] | yes | PENDING |
| 117 | T1 | Provisions on payment of advance tax (Income Tax Dept tutorial PDF; fetch gave 403, read via search snippet only) | https://incometaxindia.gov.in/tutorials/31.%20provisions%20on%20pymt%20of%20adv.%20tax.pdf | india-tax[6] | yes | UNREACHABLE (403 per briefing) |
| 118 | T3 | Notification 10/2017-Integrated Tax (GSTZen) | https://gstzen.in/a/integrated-tax-notification-102017-seeks-to-exempt-persons-making-inter-state-supplies-of-taxable-services-from-registration-under-section-232.html | india-tax[7] | yes | PASS |
| 119 | T3 | Export of services under GST (Skydo) | https://www.skydo.com/blog/export-of-services-under-gst | india-tax[8] | yes | PENDING |
| 120 | T1 | RBI FEMA 23(R)/2026-RB Export and Import of Goods and Services Regulations 2026 | https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=13277 | india-tax[9] | yes | PASS |
| 121 | T3 | RBI releases FEMA 2026 export-import regulations (Legal500/Mondaq) | https://www.legal500.com/intelligence/india/international-law/rbi-releases-fema-2026-export-import-trade-regulations-what-businesses-need-to-know | india-tax[10] | yes | PASS |
| 122 | T3 | P0802 purpose code guide (Skydo) | https://www.skydo.com/blog/p0802-purpose-code-guide | india-tax[11] | yes | PENDING |
| 123 | T1 | Wise India, receive money | https://wise.com/in/receive-money | india-tax[12] | yes | PASS |
| 124 | T1 | Payoneer India, payment solutions for freelancers (vendor) | https://www.payoneer.com/en-in/resources/business/payment-solutions-for-freelancers-india/ | india-tax[13] | yes | PASS |
| 125 | T3 | Payoneer fees India guide (Skydo, competitor) | https://www.skydo.com/blog/payoneer-fees-india-guide | india-tax[14] | yes | PASS |
| 126 | T2 | Payoneer vs PayPal (Wise, competitor) | https://wise.com/in/blog/payoneer-vs-paypal | india-tax[15] | yes | PENDING |
| 127 | T1 | Skydo receive international payments in India (vendor) | https://www.skydo.com/receive-international-payments-in-india | india-tax[16] | yes | PASS |
| 128 | T3 | Moonlighting - black, white or blue (Legal500/Mondaq) | https://www.legal500.com/intelligence/india/employment-and-hr/moonlighting-%E2%80%93-black-white-or-blue | india-tax[17] | yes | PENDING |
| 129 | T1 | Upwork Help: Multiple accounts FAQ | https://support.upwork.com/hc/en-us/articles/36738402656531-Multiple-accounts-Frequently-Asked-Questions | platform-tos[1] | yes | PENDING |
| 130 | T1 | Upwork Help: Why you can't have two Upwork accounts | https://support.upwork.com/hc/en-us/articles/39505058710163-Why-you-can-t-have-two-Upwork-accounts | platform-tos[2] | yes | PASS (403; snippet corroborated) |
| 131 | T1 | Upwork Help: Represent yourself authentically | https://support.upwork.com/hc/en-us/articles/18513114070419-Represent-yourself-authentically | platform-tos[3] | yes | UNREACHABLE (403; text unseen) |
| 132 | T1 | Upwork Help: Circumvention | https://support.upwork.com/hc/en-us/articles/360052511133-Circumvention-and-why-it-s-against-the-rules | platform-tos[4] | yes | PASS (403; snippet corroborated) |
| 133 | T1 | Upwork Help: Why you shouldn't get paid outside Upwork | https://support.upwork.com/hc/en-us/articles/360048105134-Why-you-shouldn-t-get-paid-outside-Upwork | platform-tos[5] | yes | PENDING |
| 134 | T1 | Fiverr Community Standards | https://help.fiverr.com/hc/en-us/articles/32242973123985-Our-Community-Standards | platform-tos[6] | yes | PENDING |
| 135 | T1 | Fiverr Terms of Service 5.2 | https://www.fiverr.com/legal-portal/legal-terms/terms-of-service | platform-tos[7] | no | PENDING |
| 136 | T1 | Fiverr: Using AI on Fiverr | https://help.fiverr.com/hc/en-us/articles/37333301560593-Using-AI-on-Fiverr-Guidelines-for-freelancers-and-clients | platform-tos[8] | yes | PENDING |
| 137 | T1 | Fiverr Community Standards: AI-generated content | https://help.fiverr.com/hc/en-us/articles/32243564776593-Community-Standards-AI-generated-content | platform-tos[9] | yes | PENDING |
| 138 | T1 | Fiverr: Prohibited services | https://help.fiverr.com/hc/en-us/articles/49174165608593-Prohibited-services-on-Fiverr | platform-tos[10] | yes | PENDING |
| 139 | T1 | FTC CAN-SPAM Compliance Guide | https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business | platform-tos[11] | yes | PASS (FTC page edited Jan 2024) |
| 140 | T1 | ICO: How do we comply with the PECR electronic mail marketing rules | https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules | platform-tos[12] | yes | PENDING |
| 141 | T1 | ICO: Business-to-business marketing | https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing | platform-tos[13] | yes | PENDING |
| 142 | T1 | SWE-Lancer: Can Frontier LLMs Earn $1 Million from Real-World Freelance Software Engineering? | https://arxiv.org/abs/2502.12115 | agent-deliverability[1] | yes | PENDING |
| 143 | T1 | METR, early-2025 AI and experienced open-source developers | https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/ | agent-deliverability[2] | yes | PENDING |
| 144 | T3 | METR "Changing our Developer Productivity Experiment Design" (Feb 2026), via search excerpt only | https://conffab.com/?p=10163 | agent-deliverability[3] | yes | PENDING |
| 145 | T3 | Apify blog, Is web scraping legal? | https://blog.apify.com/is-web-scraping-legal/ | agent-deliverability[4] | no | PENDING |
| 146 | T3 | Ciela, RAG chatbot as a service for agencies | https://ciela.ai/blogs/rag-chatbot-as-a-service-for-agencies | agent-deliverability[5] | yes | PENDING |
| 147 | T1 | Ragas docs, faithfulness metric | https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/ | agent-deliverability[6] | yes | PENDING |
| 148 | T2 | Staffing Industry Analysts, on Upwork Future Workforce Index 2026 (14 Jul 2026) | https://www.staffingindustry.com/news/global-daily-news/skilled-ai-freelancing-becomes-more-abundant-lucrative | agent-deliverability[7] | yes | PASS |
| 149 | T3 | Self Made Success, Mercor/Outlier work-from-home guide | https://selfmadesuccess.com/mercor-wfh/ | agent-deliverability[8] | yes | PENDING |
| 150 | T3 | Mediabistro listing (Mercor generalist writer), via search excerpt; fetch returned 410 | https://www.mediabistro.com/jobs/3007992992-generalist-writer-content-specialist | agent-deliverability[9] | yes | PENDING |
| 151 | T2 | aitrainer.work pay index, Oct 2026 | https://aitrainer.work/pay-index/2026-10 | agent-deliverability[10] | yes | PASS |
| 152 | T1 | Apify docs, Pay per event | https://docs.apify.com/platform/actors/publishing/monetize/pay-per-event | agent-deliverability[11] | yes | PASS |
| 153 | T3 | Apify blog, How I built 98 production Actors (Reynaud, 22 Jul 2026) | https://blog.apify.com/building-98-actors-on-apify-store/ | agent-deliverability[12] | yes | PASS |
| 154 | T1 | Anthropic Commercial Terms of Service | https://www.anthropic.com/legal/commercial-terms | agent-deliverability[13] | yes | PENDING |
| 155 | T3 | Ciela, client data privacy for AI agencies (GDPR) | https://ciela.ai/blogs/client-data-privacy-for-ai-agencies-gdpr | agent-deliverability[14] | yes | PENDING |
| 156 | T2 | Eurofound platform economy DB on Upwork ToS update | https://apps.eurofound.europa.eu/platformeconomydb/upwork-rolls-out-ai-agent-and-updates-its-global-tos-110274 | agent-deliverability[15] | yes | PENDING |
| 157 | T1 | OWASP GenAI, LLM01 Prompt Injection | https://genai.owasp.org/llmrisk/llm01-prompt-injection/ | agent-deliverability[16] | yes | PENDING |
