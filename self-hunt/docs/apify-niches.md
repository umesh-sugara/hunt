# Apify niche scan — Q5 for unit 4 (apify-actor-1a, spec R9)

**Date:** 2026-11-06 · **Method:** public Apify Store JSON API + public listing pages + public docs. No sign-in, no code downloaded.
Every figure is tagged `[S#]` to the sources list at the end and was seen on 2026-11-06. "Not shown" means the page did not display it.
Store stats were read through a page summariser, so the maker should spot-check the headline numbers with one `curl` on the same API URLs.

## What the scan shows (applies to all three niches)
- Big-platform scrapers own the Store: Google Maps Scraper 684K users, Instagram Scraper 469K, TikTok 382K [S1]. They are ToS-risky and out of scope.
- Public-API wrapper niches are cloned heavily. Most clones show 1-4 total users and ~1 monthly user (SEC Form 4: 11 listings, 8 at 1-2 users [S6]; UK tenders: 9 listings, all 1-12 users [S7]; FMCSA: 9 listings, 2-130 users [S8]). A new actor in these niches gets little traffic without a real edge.
- Real traction exists in a few API-based categories: career-site jobs, email verification, app-store reviews [S2][S3][S9]. Those are heavy-tailed: the top 1-4 take most runs.
- Pricing is pay-per-event (PPE). Typical prices are $0.001-$0.01 per record [S2][S3]. Apify keeps 20% of profit after platform costs [S10]. Payout minimum is $20 for PayPal/Wise and $100 for other methods [S11]. The $20 minimum is above ₹1,000 at any plausible rate, so the first payout, not the first charge, may gate milestone 1.
- Unverified risk: one third-party blog says only events fired by paid-plan users count toward developer revenue (search snippet; page returned 404 on re-fetch) [S12]. Verify in Console before counting free-tier usage as revenue.
- Revenue ranges below are my estimates from comparable actors' public stats. They are assumptions, not forecasts. Apify's own docs give no earnings floor [S13].

## Ranking
Ranked on demand evidence x feasibility for Umesh x ToS risk. Recommendation: **niche 1**.

| # | Niche | Effort | ToS risk | Evidence strength | Est. net $/month (month 3-6) |
|---|---|---|---|---|---|
| 1 | Career-site jobs feed (Greenhouse/Lever/Ashby), contract-aware with change feed | S | Low | Strong (category), weak (gap) | 50-250 |
| 2 | Bulk email verifier (syntax, MX, disposable, role, optional SMTP) | M | Low-medium | Strong demand, price war | 20-100 |
| 3 | SEC Form D startup-funding leads feed | S-M | Low | Weak-medium | 20-150 |

## 1. Career-site jobs feed (recommended)
**What it does:** takes company slugs or a list, reads the public Greenhouse, Lever and Ashby job-board endpoints, and returns normalised rows: title, location, remote flag, employment type (contract/part-time/full-time), salary where exposed, description text, plus a "new/closed since last run" flag kept in the key-value store. Reuses the tested HUNT readers in `backend/src/hunt/jobs/sources/ats_boards.py` (Greenhouse, Lever, Ashby already implemented).
**Buyers:** recruiters and sourcing agencies, job-board builders, lead-gen people selling "companies hiring X", AI-agent builders who need a jobs tool.
**Demand evidence:**
- Category leader Career Site Job Listing API (fantastic-jobs): 9,201 total users, 1,645 users in 30 days, 166,208 succeeded runs in 30 days, 4.11 rating (14 reviews), $0.004-$0.012 per job [S2].
- Mid-tier ATS Jobs API (jobo.world): 896 users, 143 in 30 days, 21,796 runs in 30 days, $0.0013-$0.004 per job [S2].
- Bottom of the page-one list: 20-136 total users and 3-25 in 30 days (e.g. get_anything 52 / 4, shahidirfan 20 / 3) [S2].
- A multi-ATS actor by bovi shows 575 users, 91 monthly active, no ratings, $1.45-$1.50 per 1,000 [S14].
**Competition gap (honest):** at least 17 multi-ATS listings exist [S2][S15]. The gap is not proven. Candidate edges to test: employment-type normalisation so a "contract/freelance only" filter works across all three ATS, a first-class diff feed, and a slug-discovery helper. I did not verify whether the leader already offers an employment-type filter; check its input schema before building.
**Legal/ToS:** low. Greenhouse states job board data is public and GET needs no authentication [S16]. Lever states published postings are publicly viewable and "may be scraped by third parties" [S17]. Ashby's posting API example needs no key; its page states no terms either way [S18]. Do not touch Workday or LinkedIn. Return only job data, no applicant data.
**Build effort: S.** Stdlib `urllib` or `httpx`, the Apify SDK, a pytest suite against recorded fixtures.
**Revenue assumption:** 10-30 monthly users (7-20% of jobo.world's 143) x 5,000 jobs each x $0.002 = $100-$300 gross; 80% of profit after platform costs gives roughly $50-$250 net. Months 1-2 are likely $0-30 while the listing has no reviews.

## 2. Bulk email verifier
**What it does:** takes a list of addresses and returns valid/invalid/risky/unknown with reasons: RFC syntax, MX lookup, disposable-domain list, role accounts, free-provider flag, catch-all detection, optional live SMTP RCPT check. No charge for "unknown".
**Buyers:** outbound/cold-email operators and anyone running the Store's lead scrapers who needs to clean the output.
**Demand evidence:**
- michael.g Email Verifier & Validator: 2,470 users, 528 in 30 days, 161,759 runs in 30 days, 4.73 rating (37 reviews), tiered price from $0.0006 to $0.1 per result [S3].
- ryanclinton Bulk Email Verifier: 1,069 users, 217 in 30 days, 1,139 runs, no reviews, $0.005 per email [S4].
- pnda Email Verifier: 129 users, 102 in 30 days, 2,016 of 2,024 runs succeeded, $0.000855 per verified result at GOLD tier [S4]. This shows a newer entrant can win 100 monthly users.
- Lead-scraper buyers are huge (e.g. Leads Finder 23,415 users, 1,670 in 30 days [S3]), so the downstream need exists.
**Competition gap:** weak. At least 9 competitors, prices as low as $0.00025 per email [S4], leader rated 4.73 and a second rated 4.96. The only credible edge is accuracy and honesty (catch-all handling, free "unknown", clear confidence). Expect a price race.
**Legal/ToS:** no target site, so no scraping ToS. Risks: addresses are personal data under GDPR-style rules (process in memory, store nothing); SMTP probing can get the Apify egress IP blocked. Whether the platform allows outbound port 25 is not documented in what I read; competitors' live-SMTP runs succeed (pnda 2,016/2,024 [S4]), which suggests it works, but test before committing.
**Build effort: M.** `dnspython` (one small dep), `smtplib`, a maintained disposable list, greylisting and catch-all logic, rate limits per domain.
**Revenue assumption:** 20-60 monthly users x 3,000 emails x $0.0008 = $48-$144 gross; roughly $20-$100 net after the 20% commission and compute.

## 3. SEC Form D startup-funding leads feed
**What it does:** reads new Form D filings from EDGAR and returns one row per raise: issuer, state, industry group, offering amount, amount sold, date, exemption, filing URL. Keep it issuer-level; leave related-person names off by default.
**Buyers:** VC/angel scouts, B2B sellers targeting freshly funded startups, newsletter writers.
**Demand evidence:**
- Startup Funding Rounds Tracker (nexgendata, Form D + TechCrunch + YC): 192 users, 19 in 30 days, 130 runs in 30 days, no reviews, $0.08 per record [S5].
- SEC Form D Scraper (gocreative.ai): 15 users, 1 in 30 days, $0.008 per lead [S5]. SEC EDGAR Form D Scraper (logiover): 51 users, 6 in 30 days, $0.002-$0.0035 per result [S6].
- Adjacent: Crunchbase scraper by memo23 shows 500 users, 204 in 30 days, 13,204 runs, 5.0 rating, $0.008 per result [S5], so funding data sells.
**Competition gap:** moderate. The one priced-for-value actor has about 19 monthly users and no reviews; others are cheap clones. Edge: Form D joined with a "days since filing / likely round stage" signal and a daily "new since last run" feed.
**Legal/ToS:** low. SEC says EDGAR data is free to download, max 10 requests/second, and automated requests must declare a User-Agent with a contact [S19]. Related-person names in filings are personal data; excluded by default.
**Build effort: S-M.** Stdlib XML parsing of the EDGAR daily index and Form D XML, a User-Agent, a 10 req/s limiter.
**Revenue assumption:** 5-15 monthly users x ~100 records x $0.05 = $25-$75 gross at a price below nexgendata's $0.08; call it $20-$150 net if price is held near $0.08. Weakest evidence of the three.

## Excluded on purpose
- Government tenders (UK, EU TED, GCC, Brazil): every listing seen has 1-73 users and 0-6 in 30 days [S7]. Official APIs make it ToS-safe but demand is not shown.
- OSHA/FMCSA/SEC Form 4 and 13F wrappers: clone-saturated, 1-2 users per listing [S6][S8][S20].
- App-store reviews: real demand (3,189 users, 680 in 30 days) but a price floor of $0.0001 per review [S9]. Revenue per run is too low.
- YouTube transcripts, Reddit, Telegram, LinkedIn, Indeed, Google Maps: high traction but platform ToS forbid or restrict scraping, or they fall under the project's no-LinkedIn rule.

## Open items for Umesh (outward actions, not done here)
- Apify account, payout method and tax form are Umesh's to set up (option A); I did not touch them.
- Payout method for a stranger's money landing in an Indian bank with a FIRA is not covered by what I read; check Wise/PayPal receipt paths before milestone 1.

## Sources (all seen 2026-11-06)
- [S1] https://apify.com/store?sortBy=popularity (Top actors by popularity)
- [S2] https://api.apify.com/v2/store?search=ats%20jobs&limit=20&sortBy=popularity
- [S3] https://api.apify.com/v2/store?search=email%20verifier&limit=12&sortBy=popularity and https://api.apify.com/v2/store?search=website%20contact%20info%20email%20extractor&limit=12&sortBy=popularity
- [S4] https://api.apify.com/v2/store?search=email%20validation%20mx%20smtp&limit=12&sortBy=popularity
- [S5] https://api.apify.com/v2/store?search=startup%20funding&limit=12&sortBy=popularity
- [S6] https://api.apify.com/v2/store?search=insider%20trading%20form%204&limit=12&sortBy=popularity and https://api.apify.com/v2/store?search=sec%20edgar&limit=12&sortBy=popularity
- [S7] https://api.apify.com/v2/store?search=tenders&limit=15&sortBy=popularity and https://api.apify.com/v2/store?search=public%20procurement%20contracts%20finder&limit=12&sortBy=popularity
- [S8] https://api.apify.com/v2/store?search=fmcsa&limit=12&sortBy=popularity
- [S9] https://api.apify.com/v2/store?search=app%20store%20reviews&limit=12&sortBy=popularity
- [S10] https://help.apify.com/en/articles/8684010-how-does-actor-monetization-work
- [S11] https://docs.apify.com/actors/monetize/monthly-payouts and https://help.apify.com/en/articles/10057167-how-developer-payouts-work
- [S12] https://godberrystudios.com/posts/apify-pay-per-event-migration-playbook-2026/ (search snippet only; fetch 404)
- [S13] https://docs.apify.com/academy/build-and-publish/actor-ideas/actor-validation and https://docs.apify.com/actors/monetize
- [S14] https://apify.com/bovi/greenhouse-lever-ashby-job-scraper
- [S15] https://apify.com/k1ra/ats-jobs-scraper (54 users, 10 monthly, $2.00 per 1,000) and https://apify.com/egeusta/ats-job-scraper (2 users)
- [S16] https://docs.greenhouse.io/job-board.html
- [S17] https://github.com/lever/postings-api
- [S18] https://developers.ashbyhq.com/docs/public-job-posting-api
- [S19] https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data
- [S20] https://api.apify.com/v2/store?search=osha&limit=12&sortBy=popularity (returned unrelated top-12; OSHA listings seen via https://apify.com/nexgenwatch/osha-safety-search: 2 users, $13.40 per 1,000) and https://api.apify.com/v2/store?search=13F%20institutional%20holdings&limit=12&sortBy=popularity
