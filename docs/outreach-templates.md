# Outreach templates — referral asks, hiring-manager DMs, recruiter replies

Built 2026-09-28 from the outreach research (see chat) and the persona graph. Every number below
comes from `data/resume/master.yaml` (BGV-safe). Do not add a number that is not in the resume.

## Draft and send discipline

Read `data/outreach/ledger.csv` before outreach. Editing a draft does not authorize sending or resending it. Preserve historical sent messages and statuses in the ledger; never resend an already-sent message because its draft was shortened.

## Rules that decide whether a message works

1. **Connection first for strangers.** Use a short connection note; ask for a referral after they accept or reply.
2. **Keep referral DMs concise.** Maximum 3 short sentences; aim for 35–45 words excluding the job URL, and prefer shorter when all essentials fit. Include name, company/role, job ID, a direct referral ask and “Resume attached.” An experience line is optional.
3. **Details only on request.** Do not include metrics, tech-stack lists, quick-fit paragraphs or referral-form blurbs unless the recipient asks. Connection notes must be at most 200 characters; follow-ups must be one short sentence. Check final counts after substituting placeholders.
4. **Target mid-level ICs in the same role**, not VPs or HR. They get referral bonuses and know
   the hiring manager.
5. **Follow up once at day 5–7 (startups) or 7–14 (large companies); stop after 2 follow-ups.**
6. **Pace:** LinkedIn ~15–25 messages a day, under ~100 connection requests a week. Personal
   email only, never the Vidysea account.

## Metric bank (use only when the recipient requests supporting details)

| JD asks for | Use this line |
|---|---|
| Agents / GenAI / LLM apps | Led AI-agent localization automation for Google's Content Team (CrewAI + Gemini): USD 1M saved, 5 new languages in Google Search |
| Data / ETL / pipelines at scale | Orchestrated 4 LLM browsers over 100+ portals: 3.5M raw records → 100K+ verified institutions |
| Voice / conversational AI | Shipped a voice-AI counsellor used by 1,400+ students (real-time STT/TTS, Gemini + Claude fallback, strict JSON schemas) |
| Product / recommendation | Launched Pathlynks career library: 59,000+ careers with AI-personalized recommendations (live) |
| ML in production / fintech / fraud | Paytm fraud-analysis automation: 6 h/day saved per analyst, +300% team efficiency, ML scoring on AWS in real-time payment flows |
| Performance recognition | Best Employee Jan 2025 (of 18 AI engineers, Google via GlobalLogic); Best Employee 2023 (of 76, Paytm) |

## T1 — Connect note to a same-role employee (≤200 chars)

> Hi {Name}, I’m interested in the {Role} role at {Company} ({ID}) and would like to connect.

## T2 — Referral ask (after they accept / reply)

> Hi {Name}, I applied for {Role} at {Company} ({ID}) and have 4 years of AI/ML experience. Would you be open to referring me for this role? Resume attached.
>
> {URL}

The experience line is optional; keep the final message within 3 sentences and 45 words excluding the URL. Send a referral-form blurb only if requested.

## T3 — Hiring-manager DM (ask for a conversation)

> Hi {Name}, I applied for {Role} at {Company} ({ID}) and have 4 years of AI/ML experience. Would you be open to a brief chat about the role? Resume attached.
>
> {URL}

## T4 — Follow-up 1 (day 5–14)

> Hi {Name}, could you let me know whether a referral for {Role} ({ID}) is possible?

## T5 — Follow-up 2 (final, one week later)

> Hi {Name}, following up once more on {Role} ({ID}); thank you for considering my request.

## T6 — Reply to a recruiter / staffing-agency InMail

Decide first: is it a real req at a target company, and does the YOE band fit (~4 yrs)? Agencies
forward your CTC to the client. **Current CTC is always quoted as 22 LPA** (never the fixed split
unless explicitly asked); lead with expected.

> Hi {Name}, thanks for reaching out. I'm interested in the {Company} {Role} role.
> Quick context: ~4 years in AI engineering (Google via GlobalLogic: AI agents, USD 1M saved;
> now Founding AI Engineer building agentic/RAG systems). I see the band is {X–Y} yrs. Could you
> confirm the level this maps to (Consultant / Sr Consultant) and the budget range?
> Current CTC: ₹22 LPA · Expected: ₹{ECTC}L · Notice: 30 days · Location: {pref}, open to {options}.
> Resume attached.
