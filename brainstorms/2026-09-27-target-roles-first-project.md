# Target roles + first portfolio project — grill notes

**Date:** 2026-09-27
**Goal of session:** Decide which roles are Umesh's REAL targets for a 1-2 month switch, and which portfolio project to build first.
**Disciplines on:** strict-mode · critical-analysis · blindspot-analysis
**Status:** complete (7 Qs + 1 blindspot + pre-mortem + devil's advocate)

## Baseline / current understanding

> Surface read before grilling — to be validated/overturned by Q&A. Starting hypothesis, not ground truth.

- ~3.75 yrs full-time (Paytm 2023-01 → Idcube → Google via GlobalLogic → Vidysea Founding GenAI Engineer, 2025-08→now); ~4.3 incl. 2022 internships.
- Current 22L CTC, ~18.5L in-hand (almost all fixed). Target 40L+; will accept 35L+ if fixed-heavy.
- 30-day notice. Wants to switch ASAP (1-2 months). Delhi NCR + remote preferred; anywhere in the world only if really worth it.
- Stated priority: OpenAI Applied AI Engineer (Delhi) #1, Adobe high. Shortlist also: Adobe Agentic Outcome Engineer, Adobe ML Engineer 3 (fraud), The Luxury Closet Sr AI/ML (Delhi), remote-direct Jeeves / Simbian.
- Says he has really used LangGraph/CrewAI, LoRA/QLoRA, PyTorch/TF, MCP/Claude SDK — verification of drives + both GitHub accounts running in background.
- Candidate projects: (A) LoRA/QLoRA fine-tune an SLM on Kaggle fake-job-postings, wired into HUNT `jobs/legitimacy.py`, with eval harness (~4 wks). (B) From-scratch TinyStories SLM (brain `slm-build-from-scratch.md`).
- Profile graph: `D:/hunt/data/persona/profile_facts.yaml` (Kuzu career layer).
- Brain: `concepts/ai/vaibhav-sisinty-ai-tools-jobs.md` — ATS filters first; tailored resume per role; volume + personalization.
- **Tension already visible:** a 4-week project vs a 1-2 month switch — the project can only help interviews that happen after week 3-4.

## Summary / key decisions

- **Primary driver = money**, then brand, then the work (Q1).
- **A guaranteed ₹55L beats waiting on OpenAI** (Q2) → plan around the highest-probability 40L+ offer; OpenAI is a parallel shot.
- **Target is a role type, not 8 postings** (Q3, amended): every matching AI/ML/Agentic role worldwide incl. FAANG/big tech, maximum volume — "it's a probability game". NCR/remote still preferred for accepting; each application tailored per JD. Locations: India any city, India-remote, UAE/EU, US (US = slow path).
- **Headline: "AI Engineer | Agentic Systems | ML"** (Q4b); resumes tailored per JD.
- **Everything in parallel** (Q5): Umesh builds + learns; Claude runs applications. Publish personal work only (no Vidysea/student data).
- **Apply mode = ramp, quality first** (Q7): ATS career sites high volume; LinkedIn/Naukri ~15-25/day; match-score gate; first ~10 human-approved then auto; cold email ~10-20/day from personal account. ~40-80/day total.

## Q&A log

### Q1 — Why is OpenAI #1?
- **Asked:** Money, brand, work, or learning? Recommended guess: brand + work, money as a 40L floor.
- **Captured:**
  - **Ranking** — "Money > Brand > Work — all 3 in this order." Guess was WRONG: money is the primary driver.
- **Pushback:** Load-bearing assumption — "OpenAI pays the most in India" is unverified (zero India comp data). If money is #1, the real target is *highest guaranteed cash*, and OpenAI is only #1 if its India offer beats the alternatives. Tested in Q2.
- **Flags:** OpenAI India comp still unknown.

### Q2 — ₹55L Adobe offer in hand vs OpenAI still interviewing
- **Asked:** 7-day deadline on a ₹55L fixed-heavy Adobe offer, OpenAI mid-process with no number. Recommended: take Adobe.
- **Captured:**
  - **Decision rule** — Take the guaranteed offer. Consistent with Q1 (money first).
  - **Implication** — OpenAI is a parallel dream application, NOT the anchor the project/prep plan optimizes for. The anchor is "highest-probability 40L+ offer within 1-2 months".
- **Pushback:** Internal-consistency check passed (Q1 ↔ Q2 agree). Next probe: funnel size — can 8 specific postings produce a 40L+ offer in 1-2 months?
- **Flags:** —

### Q3 — Target list: 8 postings or a role type?
- **Asked:** Funnel math: ~4 of 8 postings clear 40L × ~10% conversion ≈ 0.4 offers. Recommended: a role type, 30-50 applications in 6 weeks, the 8 as top picks.
- **Captured:**
  - **Target = role type** — "Applied AI / GenAI / Agentic AI Engineer at a product company or GCC, 40L+ (35L+ fixed-heavy), Delhi-NCR or remote." 30-50 applications over ~6 weeks.
  - **The 8 postings** stay as the top-priority subset.
- **Pushback:** Cost-of-being-wrong — 30-50 applications need tailored resumes at volume; that is exactly what HUNT's tailor+critic pipeline exists for, but it needs LinkedIn cookie refresh (Phase 8) to submit. Hidden dependency flagged.
- **Flags:** HUNT submit path blocked on cookie refresh — volume target depends on it (or on manual applying).

### Q4 — Lead identity (resume + LinkedIn headline)
- **Asked:** One identity: Applied AI/Agentic (recommended) vs ML Engineer vs two versions.
- **Captured:**
  - **First answer (vague)** — "meri profile se match hona chaiye: AI, ML, data science, software engineer with AI, FDE and all."
  - **Valid part** — the resume should match each role; HUNT already tailors a resume per JD from master.yaml, so per-job resumes CAN cover AI/ML/DS/SWE/FDE.
- **Pushback:** Strict mode — "all of them" is not a lead. The LinkedIn headline is ONE public line that recruiter search and ATS title-matching rank on; five titles read as a generalist. Also: data science is the weakest evidence (self-rated beginner, no eval'd DS project) — leading with it invites DS-depth questions. Re-asked, narrowed to the headline's FIRST title only (Q4b).
- **Flags:** vague first answer, re-asked.
- **Q4b (resolved):** LinkedIn headline = **"AI Engineer | Agentic Systems | ML"**. Resumes stay tailored per JD across AI/ML/DS/SWE/FDE. Consistent with evidence (LangGraph, MCP, HUNT strongest).

### Q3 amendment (user, mid-turn) — maximum volume, worldwide
- **Captured (verbatim gist):** "Requirement jahan jahan match ho rahi hai worldwide har jagah apply kar de — it's the game of probability… maximum possible me apply kar de… Google, Microsoft, koi bhi top FAANG and everything."
  - **Volume** — no cap; apply to every matching role (replaces "30-50 in 6 weeks").
  - **Geography** — worldwide, incl. FAANG / big tech.
- **Pushback:** (1) Internal consistency — earlier: "Delhi NCR + remote preferred; anywhere only if really worth it". Reconciled as: apply worldwide, but an offer outside NCR/remote must clear a higher bar. (2) Counterexample — volume only raises offers if each application still passes ATS; that means a tailored resume per JD (HUNT tailor+critic), not one resume sprayed. (3) LinkedIn automation at high volume = account-ban risk (HeyReach, Mar 2026) → keep human-approved submit.
- **Flags:** "apply kar de" — actually submitting applications is an outward-facing action; needs explicit go + a working submit path (cookie refresh). Not started.

### Q5 — What comes first?
- **Asked:** Recommended: week 1 publish existing personal work (HUNT README, SLM_Model + eval) and start applying; LoRA flagship weeks 2-4. Warned: Vidysea/student-data work can't go public.
- **Captured:**
  - **Answer** — "Job apply + publishing + improving and building — all parallel."
  - **Implied order inside parallel** — publishing is instant proof; building is interview story.
- **Pushback:** Load-bearing assumption — "all parallel" assumes enough hours alongside a full-time Vidysea job. Asked in Q6.
- **Flags:** Publish boundary — personal repos only (HUNT, SLM_Model, WhisperFlow, mission_raj, EditPDF). counsellor_validation_judge (student data) and GoogleAiSearch matcher (likely Vidysea data) stay private; describe them on the resume, don't publish.

### Q6 — Hours per week
- **Asked:** Hours/week beyond Vidysea for applying + projects.
- **Captured:**
  - **Division of labour** — Umesh does development + learning himself (6-7 projects already in progress in his directory). **Applying is fully delegated to Claude Code.**
  - **Access he will give** — browser access to GitHub, LinkedIn, Indeed, Naukri; personal email (NOT the Vidysea account) for cold emailing.
  - **Volume target** — "din ke 150 to 200 applies", across platforms as per openings.
  - Hours number itself not given — implies ~0 hrs on applying, time goes to building.
- **Pushback:** (see Q7) Supply: genuinely matching 40L+ AI roles worldwide probably post in the tens per day, not 150-200 → hitting 150-200 means applying to non-matching roles. Account risk: LinkedIn/Naukri detect bot behaviour (HeyReach ban, Mar 2026); a banned LinkedIn is the main recruiter channel lost. Quality: 150-200/day can't each get a tailored + critic-checked resume. Cold email at volume from personal Gmail → spam-flagged. HUNT's own design (form_fill_only default, rate limits, active hours, confidence ramp) exists for exactly this.
- **Flags:** Playwright MCP failed to connect this session — browser automation not currently available to me. Submitting/sending = outward actions; first batches must be human-reviewed.

### Q7 — Auto-apply operating mode
- **Asked:** Ramp quality-first vs 150-200/day accept-risk vs max on career sites only.
- **Captured:**
  - **Decision: Ramp, quality first.** Company career sites / ATS (Workday, Greenhouse, Lever) = high volume (no account-ban risk). LinkedIn + Naukri capped ~15-25/day, human-paced. Every job must pass the match-score gate. Umesh approves the first ~10 packets, then trusted-auto (= the 2026-05-31 confidence-ramp spec). Cold email ~10-20/day, personalised, from personal account only.
  - **Realistic total** ~40-80 applications/day (replaces 150-200).
- **Pushback:** Contradiction with Q6 (150-200/day) resolved in favour of Q7 — see Contradictions tracker.
- **Flags:** Needs: confidence-ramp build (Phase 3), LinkedIn cookie refresh, Naukri/Indeed/career-site adapters, Playwright MCP reconnect, personal-email connector.

## Blindspot probes

### Blindspot probe — Hidden dependencies (visa / work authorization)
- **Probed:** "Worldwide" onsite roles need a work visa. US onsite = H-1B lottery (once a year, ~1-in-4 odds, start ~Oct next year) → near-zero chance inside a 1-2 month window. UAE/EU (Blue Card) sponsor faster; remote-from-India needs no visa. Which of these count?
- **User's response:** All four: India onsite (any city), remote from India, UAE/EU onsite, US onsite too.
- **Resolution:** Apply everywhere. Expectation set: US onsite is a 1-2 year path (H-1B lottery or L-1 via a big-tech India office), not a 1-2 month win; the fast money is India onsite + India-remote for foreign companies + UAE. Applications should filter for "visa sponsorship" on US/EU onsite postings to avoid wasted volume. **Blindspot confirmed** (US timing).

## Contradictions tracker

- **Q6 says** 150-200 applications/day; **Q7 says** ramp quality-first ~40-80/day. **Resolution:** Q7 wins (user chose it after the supply / ban / quality pushback). 150-200 stays an aspiration only if matching supply actually exists on safe channels.
- **Baseline says** "Delhi NCR + remote preferred"; **Q3 amendment says** worldwide incl. US. **Resolution:** apply worldwide; accepting outside NCR/remote needs a higher bar.

## Open flags

- ☑ GitHub verification done (2026-09-27): umeshsugara-ai private `SLM_Model` = REAL QLoRA SFT (peft/trl/bitsandbytes) + from-scratch nanoGPT-style UniSLM with own PyTorch training loop (2026-07). LangGraph = requirements-only; MCP = consumer-only; TensorFlow/CrewAI = none. `umeshsugara` account is empty. **This reframes project choice: (B) from-scratch already exists privately — becomes "publish + evaluate", not "build".**
- ☑ Local-drive verification done: LangGraph STRONG (Captain, DedupeCountries, 600Universities, ceoAvatar, tracker, mission_raj — HITL interrupt, checkpointers, subgraphs). MCP STRONG (2 authored TS servers in D:/vc + Python server). PyTorch STRONG (counsellor MLP trainer + **GoogleAiSearch cross-encoder fine-tune with dev F1 — untracked in git**). LoRA only in GitHub SLM_Model. CrewAI/TensorFlow/claude_agent_sdk = none. **Caveat: 70-95% of commits are Claude co-authored → interview risk: must be able to explain every line.**
- ☐ SECURITY: live n8n API JWT committed in plaintext in private repo `umeshsugara-ai/n8n/.mcp.json` — rotate the key.
- ☐ OpenAI India comp unknown.

## Pre-mortem (added at session end)

- **User's answer (verbatim):** "maine apply hi nhi kiya and no interview calls." → The #1 risk is the machine never running / applications never going out. Everything below is ordered to kill this first.
- **Claude's failure mode 2 — calls come, interviews fail:** 70-95% of repo commits are Claude co-authored; a deep-dive interviewer asks "why this checkpointer / why this LoRA rank / what was your F1 baseline". Mitigation: one-page "explain-it" note per showcased project, rehearsed. (User response: not yet — surface at next session.)
- **Claude's failure mode 3 — offers land at 28-35L:** 3.75 yrs YOE often maps to mid-level bands. Mitigation: negotiate on market band + fixed-cash framing, run 2+ processes simultaneously so offers compete. (User response: not yet.)

### Devil's advocate — attack on Q7 (ramp)
- **Attack:** The ramp adds a human-approval step. Umesh has already said he won't spend time applying, and his own pre-mortem is "I never applied". The approval queue could sit unreviewed for a week → zero applications → the predicted failure.
- **Defense:** Only the first ~10 packets need approval, which is one ~1-hour sitting. Career-site/ATS applications and job discovery don't wait on it. Rule added: if the queue sits >48h, Claude pings (Telegram/email) instead of silently waiting.

## Next moves

1. **Unblock the machine (kills pre-mortem #1), in this order:** reconnect Playwright MCP → LinkedIn cookie refresh (`scripts/refresh_cookies.py`) → build the confidence-ramp review queue (Phase 3, spec 2026-05-31) → add career-site (Workday/Greenhouse/Lever) + Naukri + Indeed adapters → personal-email connector for cold email.
2. **Resume:** draft the ground-reality update (user said "yes, draft it"): headline "AI Engineer | Agentic Systems | ML"; add HUNT, WhisperFlow, mission_raj, EditPDF, ceoAvatar, LangGraph/MCP/PyTorch evidence; drop CrewAI + TensorFlow; fix Text-to-SQL claim + project dates. User reviews before use.
3. **Publish (personal only):** HUNT README; make SLM_Model public with an eval write-up. counsellor_validation_judge + GoogleAiSearch matcher stay private.
4. **Build in parallel:** LoRA fake-job flagship (weeks 2-4).
5. **Security:** rotate the n8n API key committed in `umeshsugara-ai/n8n/.mcp.json`.
6. **Graph:** update `data/persona/profile_facts.yaml` with these decisions (headline, locations, apply mode).
7. **Decisions log** entry.
