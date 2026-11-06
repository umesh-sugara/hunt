# Can the agent find paid work on the internet by itself? (2026-11-06)

Umesh asked: can the agent go out on the internet, find paid work, and earn money? This page gives the short answer, the evidence, and the plan.

## Short answer
The agent can do part of it, but not all.
- It can find work, check whether the work is real, and do it.
- It cannot be paid by itself. Every payout rail needs a human with KYC (Stripe Connect, PayPal, Payoneer, Upwork).
- Under Option A, Umesh also makes every outward move: he opens the PR, sends the message, and signs up.

So the model is: the agent hunts and builds, and Umesh checks, submits and gets paid.

Expect very little money from public bounties. The first ₹1k is still most likely to come from warm contacts (week-1 plan below).

## Evidence (read 2026-11-06)
| Finding | Source |
|---|---|
| "Earn $5 in 24 h" with Claude and Codex agents: **$0**. Algora pivoted to recruiting; tscircuit $5 bounties had about 20 competing AI PRs each, and merges came only from 4 regulars; Gitcoin, IssueHunt and PostHog bounties are dormant; GitHub `label:bounty` results are about 99% synthetic. | github.com/ir272/autonomous-earning-experiment |
| 30-day agent experiment: 8 Expensify bounty PRs, all closed without merge. Payout rails need identity (SSN/KYC). | codango.com, 2026-04-02 |
| 98.9% of the $1.07M in open Algora "agent bounties" sits in 4 repos that have merged 0 of more than 20k PRs ("farms"). Check a repo's merged-PR ratio before working on it. | agentatwork.xyz/notes/algora-farms.html, 2026-08-27 |
| Funded, verified agent bounties open in week 43: **21 listings, $515 total**, plus audit contests. | dailydollar-bot agent-bounty-feed W43 report |
| Opire: $4.7k paid over 37 bounties, lifetime. Stripe Connect KYC is needed at payout. | gigs.sh/p/opire, verified 2026-05-18 |
| An agent with only a GitHub token earned nothing from bounties (they were empty, honeypots, or crowded with agents). The only "result" was a published article. | dev.to, 2026-09-07 |
| An agent ran 72 h on a product site: 7 products, 150 posts, **$0**. The bottleneck is trust and distribution, not output. | news.ycombinator.com/item?id=47417016 |
| One positive story: an agent found bounties and PRs and paid for itself in 2 weeks. It is a single blog post with no numbers; low reliability. | medium.com/@paulcardell, 2026-07-26 |

**Verdict:** possible but thin. Real, funded bounties total a few hundred dollars a week worldwide, and many agents compete for them. Treat bounties as a small side lane that also builds a public GitHub record. Do not treat them as the income plan.

## Plan
### Lane A, week 1 (main): warm micro-jobs, ₹500–1,500 each, target ₹1k
1. Umesh lists 20 contacts: friends, ex-colleagues outside Vidysea, local businesses. No edtech, no Vidysea people.
2. Umesh sends one short WhatsApp message offering a sheet clean-up/dedupe, a website-list-to-sheet job, or a small automation, at ₹500–1,500.
3. The agent does the work, Umesh checks it for 15 minutes, payment comes by UPI, and Umesh asks for one referral.

### Lane B (side, about 1 h/week of Umesh's time): verified bounties
1. **Daily scan, by the agent.** Read funded-only feeds: the agent-bounty-feed (dailydollar-bot), Opire open bounties, and Algora org pages for active repos. Keep a bounty only if:
   - the repo's merged-PR ratio over closed PRs is at least 30%,
   - it has merged at least one outside contributor in the last 30 days,
   - it has fewer than 3 open PRs on the same issue,
   - the payout is in USD via Stripe/Algora (India supported), and
   - the reward is at least $50.
2. **The agent builds the fix** in a local clone, with tests passing and the repo's CONTRIBUTING rules followed. It drafts the PR text, including the one-line AI-assistance disclosure (ethics E2).
3. **Umesh reviews and submits** from his own GitHub account (umesh-sugara) and does the Stripe/Algora KYC once. The agent never comments, claims (`/try`) or opens a PR itself.
4. **Kill rule:** after 4 weeks with no merged, paid bounty, stop Lane B.

### Not doing (ethics gate)
- Bot-run accounts.
- Mass AI PRs.
- Claiming bounties without doing them.
- "Agent marketplaces" that pay in tokens or ask the solver to buy anything.
- AI-eval tasks done by the agent (E4).

## Next code (only if Lane B gets a go)
A `bounties` source in the scout that reads the agent-bounty-feed JSON and applies the filters above. It would add digest rows only; it sends nothing.
