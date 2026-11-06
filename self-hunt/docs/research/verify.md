# STORM stage 5: citation verification of earning-paths-2026.md

Verifier: fresh-context checker (did not write the briefing). Date: 2026-11-06. Briefing sha256 `96c918bf...f353d`, 302 lines. Method: read-only WebFetch and WebSearch against each cited URL; no browser, no sign-in. The briefing was not edited.

Rubric per citation: LIVE (URL loads; 403/404/429 noted as UNREACHABLE), VERBATIM (quoted text or figure appears; paraphrase = PARTIAL), SUPPORTS_CLAIM (page supports the exact claim, number, scope and date as used). Verdict per claim: PASS / DEMOTE (keep, lower reliability, correction stated) / DROP.

Key for LIVE: Y = loaded; 403 = HTTP 403 to the fetcher (not a dead link; corroborated via search snippet where noted, otherwise unverified); 404 = dead; 429 = rate-limited.

## Overall grade: B

Most headline numbers hold: FX rate, FEMA dates, GST threshold, s.58 limits, Skydo and Payoneer fees, UCLA median-zero, Stripe and Scoutr base rates, Upwork Q1 and FWI figures, Connects-independent arithmetic. Seven defects need fixing (one wrong figure, two scope errors on decision-driving claims, one dead link, one misdescribed statistic, one conflation, one unlabelled model estimate). No [M]/[J] estimate is presented as a bare fact, with the exceptions listed under "Estimates presented as fact". Upwork's own help and research pages return 403 to automated fetch, so six T1 claims rest on search-engine snippets of those pages, not a direct read.

## A. Section 1 (60-second briefing) figures

| # | Claim (as used) | Sec | [n] | LIVE | VERBATIM | SUPPORTS | Verdict | Note |
|---|---|---|---|---|---|---|---|---|
| 1 | AI Integration & Automation GSV grew >50% YoY in Q1 2026 | 1 | 1 | 403 (page); SEC 8-K and search snippet of release confirm | Y (snippet) | Y | PASS | "GSV from AI Integration & Automation, the largest AI-related sub-category, grew more than 50% YoY in Q1 2026." Direct page read not possible. |
| 2 | AI-integration skill earnings rose 178% | 1 | 4 | 403 (page); release and press coverage confirm | Y (snippet) | Y, scope note | PASS | 2025 vs 2024 earnings, US-origin demand, coding and web category. Say "US-origin demand, 2025 vs 2024". |
| 3 | Freelancers doing AI work earn 34% more per hour | 1 | 2 | 403; press release headline in search ("34% More Per Hour") | Y (snippet); [148] says "34% more on average", no "per hour" | Y | PASS | Briefing already says correlation (matrix #1). |
| 4 | Complex AI-augmented work earnings +45% | 1 | 2, 148 | 403 / Y | Y ([148]: "45% per-contract earnings bump") | Y | PASS | Per-contract, Q1 2026 YoY. |
| 5 | AI-based execution tasks -28% | 1 | 2 | 403; [148] does not contain it (its only 28% is freelancing share 28%->38%) | Only in search summaries of Upwork's report | Y (secondary) | DEMOTE | Not directly read. Cite only to [2] with "per Upwork's release (page not machine-readable)"; do not imply [148] backs it. |
| 6 | Generative/creative contracts -13% per contract, starts +90% | 1 | 2, 148 | 403 / Y | Y ([148]: "per-contract earnings fall 13%", starts +90%) | Y | PASS | |
| 7 | INR 1L = $1,059/mo = $30-48/h; 2L = $2,119, $61-96/h | 1 | 78 | Y | Y | Y | PASS | Recomputed: 1,059; 30.3-48.2; 2,119; 60.5-96.3. |
| 8 | INR 10L = $10,593, $305-489/h | 1 | 78 | Y | Rate Y | Arithmetic off | DEMOTE | Correct figure at 22-35 h is $303-482/h (10,593/35 = 302.7; /22 = 481.5). 1Cr range $3,026-4,815 is correct. Fix 305-489 to 303-482. |
| 9 | 1Cr = $105,932 | 1 | 78 | Y | Y | Y | PASS | 105,933 on recompute; rounding. |
| 10 | Agency benchmarks: 12-15 clients at $7-8k over 18-24 months | 1 | 109 | Y | Y | Y | PASS (T3) | Source is a vendor with no data, its own words "in our experience". Already tier T3. |
| 11 | 25-60+ clients with a team of 3-5 at 40-50 h/week | 1 | 107 | Y | PARTIAL | PARTIAL | DEMOTE | Page: "25-60+ clients and a team of 3-5" is the $100K/month tier; "40-50 hours per week" is the $10K-$30K/month owner tier. Two different tiers fused. Split the claim. |
| 12 | Upwork allows one account for life | 1 | 130 | 403; search quotes Upwork help: "only one Upwork account for life" | Y (snippet) | Y | PASS | |
| 13 | Upwork bars anyone else acting in your name | 1 | 131 | 403; page exists per search listing, text not seen | N | Unverified | DEMOTE | UNREACHABLE; claim unverified. Keep as T1-pending. |
| 14 | Off-platform payment = grounds for permanent loss of account | 1 | 132 | 403; search quotes Upwork help (suspension, "won't be able to use Upwork in the future") | Y (snippet) | Y | PASS | |
| 15 | Fixed-price money protected only if milestone funded first | 1 | 6 | 403; search quotes help: "If a milestone isn't funded in advance, we can't help recover payment later" | Y (snippet) | Y | PASS | |
| 16 | CAN-SPAM has no B2B exception, penalties up to $53,088 per email | 1 | 139 | Y | Y ("The law makes no exception for business-to-business email"; "up to $53,088") | Y | PASS | FTC page edited Jan 2024; check for later inflation adjustment before quoting. |
| 17 | Wise gives no receiving account details to Indian residents | 1 | 123 | Y | Y ("We don't offer Account details in India yet") | Y | PASS | |
| 18 | FEMA rules apply from 1 Oct 2026; EDF for services exports filed within 30 days | 1 | 120, 121 | Y | Y | Y | PASS | Exact rule: within 30 days from the end of the month of invoice (Reg 3(2)). Finding 4 says only "within 30 days"; section 7 has it right. Align wording. |
| 19 | Skydo flat $19 up to $2,000 per invoice | 1 | 127 | Y | PARTIAL | Y | DEMOTE (wording) | Page: "Flat $19 (up to $2,000)", tiered by transfer amount, not stated "per invoice". Say "per transfer". |
| 20 | Payoneer $29.95 if under $6,000 received in 12 months | 1 | 125 | Y | Y | Y | PASS | Competitor (Skydo) source; already flagged. |
| 21 | Median freelancer in 49,610-person Upwork panel landed zero contracts per quarter | 1 | 37 | Y | Y (mean 2.17, median 0) | Y as worded in finding 5 | PASS | Secondary (Nielsen substack on Siddiq & Zhang, SSRN not read). |
| 22 | "the median new freelancer lands no contract in a quarter" | 1 | 37 | Y | N | N | DEMOTE | Panel = freelancers "active before ChatGPT arrived", not newcomers. Delete "new" in the non-obvious-connection paragraph; the base rate for a newcomer is an extrapolation, mark it [M]. |
| 23 | AI-integration jobs draw 61.6 proposals on average | 1 | 11 | Y | Y | PARTIAL | DEMOTE | Figure is the average at twelve hours after posting, category "AI Apps & Integration". Add "at 12 h". Source is a single vendor blog, tier T3 not T2. |
| 24 | Cold applications 4.9% reply vs 76% invitations | 1 | 10 | Y | Y | PARTIAL | DEMOTE | Data is one agency (Vizio AI), 1 Aug-26 Oct 2026; 482/9,816 cold, 114/150 invitations. Not a market rate. Tier T3. Say "one agency's data". |
| 25 | Median AI hourly contract $27.50; median fixed project $170 | 1 | 12 | Y | Y | Y | PASS | Posted budgets of 2,254 hourly and 2,037 fixed postings, 31 days to 1 Jun 2026 (updated 22 Jun). "Pays" means advertised. |
| 26 | Eval advertised medians $60-78 | 1 | 81, 82, 151 | Y | PARTIAL | N | DEMOTE | See rows 35-37: Mercor is $75 (expected $70), not $78. Range becomes $60-75. |
| 27 | DataAnnotation reportedly excludes India | 1 | 51 | Y | Y | Y | PASS | "Eligibility is restricted by country", countries attributed to worker reports. Hedged wording is right. |
| 28 | Option "offers the agent builds ~80%... cap at roughly one sale a month" | 1 | [J] | n/a | n/a | n/a | DEMOTE | See "Estimates presented as fact". 22-35 h / 5-12 h per sale gives 2-7 sales' worth of delivery hours; "one a month" only works if selling hours are included, which is not shown. Label [M] and show the arithmetic. |
| 29 | Cold-email 100-200 msgs/month yields 0.03-0.6 deals/month (derived) | 1 | 91-96 | partial | n/a | Not reproducible | DEMOTE | The conversion chain (reply to call to deal) is not shown; [94-96] unchecked. State assumptions or label [M]. |
| 30 | First paid job around weeks 3-12 (derived) | 1 | 21, 22, 24 | [21] 429; [22] 404; [24] Y | [24] Y | Weak | DEMOTE | Only [24] verified: first paid project in about 8-9 weeks (month 3, ~60 days). [22] is a dead link; [21] unreachable (rate-limited). One data point does not support "3-12". |

## B. Section 3 (targets verdict) figures

| # | Claim | Sec | [n] | LIVE | VERBATIM | SUPPORTS | Verdict | Note |
|---|---|---|---|---|---|---|---|---|
| 31 | 1L/2L/10L/1Cr conversions to $ and $/h | 3 | 78 | Y | Y | 10L range off | See rows 7-9 | Same 10L slip. |
| 32 | $27.50 x 35 h = INR 91k before 13-18% leakage | 3 | 12, 90 | Y | Y | Y | PASS | 27.5 x 35 x 94.4 = INR 90.9k. Leakage 13-18% is [M]. |
| 33 | 1L base reached "around month 6"; "Feasible" | 3 | 18, 81 | Y | n/a | MODEL | PASS if labelled | The Verdict column is not tagged [M]; add "(MODEL)". |
| 34 | Rates needed ($61-96/h for 2L) vs "Feasible" | 3 | 18, 97 | Y | n/a | n/a | DEMOTE | The needed $61-96/h exceeds the only cited market median ($27.50) and equals eval-rate territory. "Feasible" is a MODEL judgement, not Rel. H as finding 2 implies. |
| 35 | Mercor $78 | 4, 6 | 82 | Y | N | N | DEMOTE (correction) | Page lists Mercor expected pay $70, median advertised $75 (235 rates), range $50-180. $78 is Sovrano AI and Scale AI HFC. Replace Mercor $78 with $75. |
| 36 | micro1 $68 | 4, 6 | 82 | Y | Y | Y | PASS | Median 357 rates $68 (expected $67). |
| 37 | Median $60 live (typical $35-120) | 1, 4 | 81 | Y | PARTIAL | PARTIAL | DEMOTE | $60 median is for "Coding & Software Evaluation" and "Writing & Content". "$35-120" is the Writing & Content typical range only. AI Evaluation & Rating median is $35, Agentic $50. Say "coding evaluation median $60; non-coding roles $35-50". Page timestamp 6 Nov 2026. |
| 38 | Software-engineering median $65 | 4, 6 | 151 | Y | Y | Y | PASS | $65, IQR $42.50-90, n=322. No India notes on page. |
| 39 | DataAnnotation coding from $40 | 4 | 83 | Y | PARTIAL | Y | PASS | Page: "Starting at $40-$150+ per hour". Platform's own claim. |
| 40 | Upwork AI GSV about $300M; 0.42% (derived) | 3 | 80 | Y | Y ("exceeded $300 million on an annualized basis") | Y | PASS | $1.27M / $300M = 0.42%. |
| 41 | Stripe: top-decile solo startups earn 61x the median | 3 | 101 | Y | Y ("grown to 61 times") | PARTIAL | DEMOTE | Scope: Stripe Atlas-incorporated solo-founded startups, top-decile vs median revenue in first six months. Not all solo startups. |
| 42 | Best-known solo product earned $1,032,000 in 2025 | 3 | 103 | Y | Y | PARTIAL | DEMOTE | Page: Marc Lou's "one-person portfolio of software products". Not one product. Change "product" to "portfolio". |
| 43 | 4-6 clients at $1,500-3,000, 6-9 months, "at 40-50 h/week" | 3 | 107 | Y | PARTIAL | PARTIAL | DEMOTE | 4-6 clients and 6-9 months are verbatim. 40-50 h/week is for the $10K-$30K/month level, not the path to the first $10K. Derived "30-45 months" is an extrapolation and is labelled as economist inference; keep the label and drop it from the verdict cell if possible. |
| 44 | s.58 / presumptive limit INR 50L, 75L if cash <=5%; deemed 50% | 3 | 112, 113 | Y | Y | Y | PASS | [113] gives both limits and 50%. [113] page labels the clause "section 62(4)" in its table; the s.58 numbering is therefore unconfirmed. Keep "CA to confirm". |
| 45 | 10L breaks presumptive cap (INR 1.2Cr vs 50L/75L) | 3 | 112, 113 | Y | Y | Y | PASS | 10L x 12 = 1.2Cr. |

## C. Section 6 (shortlist) figures

| # | Claim | Sec | [n] | LIVE | VERBATIM | SUPPORTS | Verdict | Note |
|---|---|---|---|---|---|---|---|---|
| 46 | Extraction: one-off $250-1,000; monitoring $150-800+/mo | 6 | 20 | Y | Y | Y | PASS | |
| 47 | Setup $1,500-5,000 + $500-1,500/mo | 6 | 18 | Y | Y | Y | PASS | |
| 48 | Pilot $500-1,500 = INR 47k-1.42L; monitoring $150-400 = INR 14k-38k | 6 | 78 | Y | n/a | Y | PASS | Recomputed 47.2k-141.6k; 14.2k-37.8k. Hypothesis labelled. |
| 49 | Eval $40-78/h = INR 3.8k-7.4k/h | 6 | 82, 151 | Y | n/a | $78 wrong | DEMOTE | Use $40-75 = INR 3.8k-7.1k/h (7,080 at $75). |
| 50 | Eval cap about INR 2L/month at 100% utilisation | 6 | 81 | Y | n/a | Y | PASS | $60 x 22-35 h = INR 1.25-1.98L. |
| 51 | Upwork Connects: 12 proposals x ~10 Connects x $0.15 = $18 = ~INR 1.7k, 2.0k with GST | 6 | 9, 38, 90 | 403 | Secondary only: $0.15 and 4-16 Connects per proposal agree in search results | Y (secondary) | DEMOTE | Both T1 sources are 403; figures corroborated only by third-party blogs. Arithmetic is right (INR 2,005). |
| 52 | Cold-email stack $160-200/month (INR 15-19k) | 6 | 30 | Y | Y | Y | PASS | Recomputed INR 15.1k-18.9k. |
| 53 | 5.8% reply for under-50-contact lists | 6 | 29 | Y | Y | Y | PASS | Attributed on page to Woodpecker (20M emails); briefing says vendor claim, correct. |
| 54 | 5-10% hand-curated reply | 6, 5 | 30 | Y | Y | PARTIAL | PASS (as vendor claim) | Page: "5-10% on a sharp hand-curated list" with no data behind it. Not in [29]. Briefing already marks both as vendor claims. |
| 55 | Strict rates predict ~0.2 replies from 50 contacts; vendor 2.9 | 6 | 29, 93 | Y | Y | Y | PASS | 50 x 0.45% = 0.23; 50 x 5.8% = 2.9. |
| 56 | Contradiction 3 / Offer 1: "strict net-new 0.45%" | 5, 6 | 92, 93 | Y | PARTIAL | PARTIAL | DEMOTE | [92]: Belkins 0.45% = "unique replies without auto-replies and bounces, divided by emails sent" (7.5M emails, 2025); the page never says "net-new". [93]: 2.36% (Apr 2025 contacts) and 0.45% (Sep 2026) are human replies per contact first emailed, and September is an unfinished month ("will rise slightly"). Two different denominators; coincidental equal values. Rename to "strict human-reply rate". |
| 57 | Instantly 3.43% average, 10.7% top 10% | 5 | 91 | Y | Y | PARTIAL | PASS (T3) | Scope: SaaS cold email; relayed by EmailBison. "Counts every reply including follow-ups" is not on the page. |
| 58 | Pass/kill thresholds (2 replies, 1 call, etc.) | 6 | [M] | n/a | n/a | n/a | PASS | Proposed thresholds, not facts; labelled "bar sits at the optimistic end". |
| 59 | RAG price $1,500-3,000 + $300-800/mo; $3-8k anecdotes | 6, 5 | 18, 34, 63, 146 | not checked | | | not graded | Hypothesis explicitly marked; [34], [63], [146] not fetched. |

## D. Sampled others (sections 2, 4, 5, 7)

| # | Claim | Sec | [n] | LIVE | VERBATIM | SUPPORTS | Verdict | Note |
|---|---|---|---|---|---|---|---|---|
| 60 | FX INR 94.3996 per USD, 5 Nov 2026 (RBI/FBIL) | top, 2 | 78 | Y | Y ("INR / 1 USD : 94.3996", "As at 1.00pm of November 05, 2026", source FBIL) | Y | PASS | |
| 61 | FEMA 23(R)/2026-RB in force 1 Oct 2026; realisation 9 months, 12 if INR | 7 | 120 | Y | Y | Y | PASS | Page notes a 22 Sep 2026 amendment changed these periods from 15/18 months; cite the amended text. |
| 62 | GST: inter-state service suppliers exempt below INR 20 lakh in a financial year (10 lakh special category) | 7, 5 | 104, 118 | Y | Y | Y | PASS | s.22(1) "aggregate turnover in a financial year"; notification 10/2017-IT confirms the inter-state exemption. Supports matrix #11 resolution. |
| 63 | Income Tax Dept s.44ADA page shows INR 50L base limb | 5 | 108 | 403 | N | Unverified | DEMOTE | UNREACHABLE. Matrix #4 leans on [108] being the T1 anchor; [113] (T3) is the only verified source for 50L/75L. |
| 64 | Scheme moved from s.44ADA to s.58 from tax year 2026-27 | 5 | 112 | Y | PARTIAL | PARTIAL | DEMOTE | Page says s.58 merges 44AD/44ADA/44AE under the Income-tax Act 2025; it gives no 2026-27 start. Remove the date or cite the Act's commencement notice. |
| 65 | ITR-4 for salary plus presumptive income, total income up to INR 50L, resident | 7 | 114 | Y | Y | Y | PASS | Page excludes RNOR and NRI. Briefing's "resident and ordinarily resident" is consistent. |
| 66 | Skydo $19 / $29 / 0.3% tiers, free FIRA; $19 on $500 = 3.8%, on $1,500 = 1.3% | 7 | 127 | Y | Y | Y | PASS | 19/500 = 3.8%; 19/1500 = 1.27%. Page's comparison table shows $30 at $10,000, inconsistent with its own tiers; minor. |
| 67 | Payoneer conversion 1-4%, $29.95 = INR 2,827 = 57% of INR 5k | 5 | 124, 125 | 125 Y | Y | Y | PASS | 29.95 x 94.40 = INR 2,827 (56.5%). |
| 68 | Upwork India: Payoneer not offered; local-bank withdrawal $0.99 | 5, 2 | 90 | Y | Y | Y | PASS | T3 guide: "Upwork does not offer Payoneer in India"; "$0.99 per withdrawal". |
| 69 | Scoutr: 8,817 startups, 54.0% at $0, median $0, 12.1% above $1k, India 2.9% vs US 20.0% | 4 | 64 | Y | Y | Y | PASS | Matches page word for word. |
| 70 | Toptal: under 3% accepted, 3-8 weeks | 4 | 14 | Y | Y | Y | PASS | Page: "fewer than 3%"; "3-8 weeks". |
| 71 | Apify: developer keeps 80% | 4 | 152 | Y | Y | Y | PASS | "You receive 80% of this revenue". |
| 72 | One developer of 98 actors: 15-20 h/week, 5-7 h maintenance, revenue "inconsistent" | 4 | 153 | Y | Y | Y | PASS | Byline 22 Jul 2026. |
| 73 | Retainer ceiling 6-10 clients; 3-5 h/month each | 4 | 97 | Y | Y | Y | PASS | Vendor-written, T3. |
| 74 | Upwork fee 0-15% per contract | 4, 7 | 8 | 403 | Secondary only | Y (secondary) | DEMOTE | Tier T1 but unreadable; third-party blogs agree on 0-15% and disagree on who gets which tier. Already listed as open in section 9. |
| 75 | Moonlighting etc., FTC cases, Parekh, Soham, Nielsen sources | 8 | 54-57, 69-72 | not checked | | | not graded | Out of sample. |
| 76 | "Weeks 3-12... cold calls to 4 paid clients took about 2 months [21]" | 4 | 21 | 429 | not read | Unverified | DEMOTE | Retry later; remove if still unreachable. |
| 77 | "Retainer trap of 4-5 h per interaction" | 4 | 22 | 404 | N | N | DROP (as cited) | Dead link. Search for the e-08 post found nothing. Re-source or remove the claim and drop [22] from the weeks 3-12 derivation. |

Not independently checked (outside the required scope): [9], [16], [23], [27], [28], [40], [43]-[49], [52], [62], [63], [84]-[89], [94]-[96], [98], [105], [107] other lines, [110], [115]-[117], [119], [121], [122], [124] vendor claim, [126], [128]-[129], [133]-[138], [140]-[147], [149]-[150], [154]-[157].

## E. Estimates presented as fact? ([M]/[J] audit)

Mostly clean: the briefing opens with a legend and tags MODEL, derived and [J]. Items where an estimate reads as a fact:

1. Section 1 finding 2: "INR 1L and 2L a month are hours-feasible" carries "Rel. H x T1". Only the arithmetic is H x T1. Feasibility at $30-96/h is a MODEL judgement (market medians in the same section are $27.50 and $170). Split into "arithmetic (H x T1)" and "feasibility (MODEL, L-M)".
2. Section 1 non-obvious connection: "extraction and RAG offers together cap at roughly one sale a month" has no [M] or [J] tag and does not follow from the stated 5-12 h per sale (see row 28).
3. Section 1: "the median new freelancer lands no contract in a quarter" is a stronger statement than [37] makes (row 22).
4. Section 3 Verdict cells ("Feasible", "Not feasible", "Drop") are MODEL outputs but only the column header marks the inputs. Add "(MODEL)" to the Verdict header.
5. Section 3: "Four lenses agree it is unsupported" is internal and not checkable from citations; fine as a process note but not evidence.
6. Section 4 "Ceiling at 5-8 h/week" column: values are labelled MODEL or derived. OK.
7. Section 6 hours-per-sale and agent-share numbers are labelled [J]. OK.

## F. Required corrections

| # | Where | Correction |
|---|---|---|
| C1 | Sec 1 (pivotal question), 4, 5 #8 and #14, 6 offer 2 | Mercor $78 is wrong. Source [82] shows Mercor median advertised $75 (expected $70). Change "Mercor $78" to "Mercor $75 median advertised", "advertised medians $60-78" to "$60-75", "$40-78/h (INR 3.8k-7.4k/h)" to "$40-75/h (INR 3.8k-7.1k/h)". |
| C2 | Sec 1 finding 2, sec 3 | 10L conversion: replace "$305-489/h" with "$303-482/h". |
| C3 | Sec 1 and sec 2 | Replace "median new freelancer" with "median freelancer in a panel active before ChatGPT"; mark any newcomer base-rate inference [M]. |
| C4 | Sec 1 finding 5, sec 5, sec 6 | [10]: say "one agency's 9,816 cold proposals and 150 invitation responses, Aug-Oct 2026", and retier T3. [11]: add "at 12 hours after posting" and retier T3. |
| C5 | Sec 5 #3, sec 6 | Rename "strict net-new 0.45%" to "strict human-reply rate". Note [92] divides by emails sent (2025, Belkins) and [93] divides by contacts first emailed (Sep 2026, partial month, will rise). Do not present them as one series. |
| C6 | Sec 4, sec 1 (weeks 3-12) | [22] returns 404: replace the URL or delete the "4-5 h per interaction" retainer-trap claim; [21] was rate-limited (429), re-verify. With only [24] confirmed (about 8-9 weeks), rewrite "weeks 3-12" as "about 8-9 weeks in the one verified case; other cases unverified". |
| C7 | Sec 1 finding 1, sec 5 #1 | Mark -28% as "per Upwork's report (page 403 to automated readers; corroborated only by search summaries); not in [148]". |
| C8 | Sec 1 finding 4 and sec 7 | Skydo "per invoice" to "per transfer". EDF "within 30 days" to "within 30 days of the end of the month in which the invoice is raised" in finding 4. |
| C9 | Sec 3, sec 1 finding 2 | [107]: split into two claims: "$100K/month: 25-60+ clients, team of 3-5" and "$10K-$30K/month owner: 40-50 h/week". Remove 40-50 h/week from the first-$10K path or flag the 30-45-month figure as a rough economist inference only. |
| C10 | Sec 3 | [101]: "top-decile solo startups on Stripe Atlas earn 61x the median in their first six months". [103]: "one-person portfolio", not "product". |
| C11 | Sec 4, sec 1 | [81]: "$60 median is Coding & Software Evaluation; non-coding evaluation roles $35-50; $35-120 is the Writing & Content range". |
| C12 | Sec 5 #4 | [108] was unreadable; [113] labels the clause "section 62(4)" in its table. State that only T3 pages were verified for 50L/75L and the s.58 numbering and "tax year 2026-27" start are unconfirmed. Delete "from tax year 2026-27" unless a commencement notice is cited. |
| C13 | Sec 1 finding 2 and sec 3 | Tag feasibility verdicts MODEL; keep Rel. H only on the arithmetic. Add the label "(MODEL)" to the Verdict column and show how "roughly one sale a month" is derived or tag it [M]. |
| C14 | Sec 1 finding 3, sec 6 budget | Upwork help pages [6], [8], [9], [38], [131] and research pages [2], [4] return 403 to automated fetch; mark as "T1, not machine-verified; corroborated by search snippets / third-party" so a human reader knows. Umesh should open [131] and [9]/[38] once by hand before relying on them. |
| C15 | Sec 6 | Cold-email "0.03-0.6 deals/month" must show the chain (messages x reply x call x close) or be tagged [M]. |

## G. Summary counts

Rows: 77 (section 1: 30; section 3: 15; section 6: 14; sampled others: 18).
PASS: 48 (incl. rows passed with a label or T3 caveat). DEMOTE: 25. DROP: 1 (row 77, dead source). Cross-reference: 1 (row 31). Not graded: 2 (rows 59, 75).
Dead or blocked sources hit: [22] 404; [21] 429; Upwork 403 on [1 page], [2], [4], [6], [8], [9], [38], [130]-[132 page], [108], [117 per briefing], [131].
