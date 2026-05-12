# AUDIT — Jobs_Applier_AI_Agent_AIHawk

**Date:** 2026-05-12
**Upstream:** https://github.com/feder-cr/Jobs_Applier_AI_Agent_AIHawk
**Resolved commit:** ae33178d7bafbbcccd6d71f55953cf1ab243423c
**License:** AGPL-3.0
**Star count at clone time:** unknown (README does not state a count; project was widely covered by TechCrunch, Business Insider, The Verge — estimated 10K+ at peak)
**Last commit on default branch:** 2025-11-16

## What's there

AIHawk is a LinkedIn Easy Apply bot with a multi-provider LLM layer (OpenAI, Claude, Gemini, HuggingFace, Perplexity, Ollama). The repo is in a **degraded state**: the README explicitly states "due to copyright considerations, we have removed all third-party provider plugins" — meaning the `ai_hawk.llm.prompts` module (which holds `numeric_question_template`, `salary_expectations_template`, `determine_section_template`, and 12 other question-routing templates) is **missing from the cloned tree**. The remaining code in `src/libs/llm_manager.py` (709 lines) shows the *architecture* of screening-question routing: it classifies each form question into one of 14 categories (Personal Info, Legal Authorization, Work Preferences, Salary, Education, etc.) and dispatches to a per-category chain. The `data_folder_example/` has the canonical YAML resume schema (`plain_text_resume.yaml`) and `work_preferences.yaml`. The cover-letter and resume-tailoring prompts survived in `src/libs/resume_and_cover_builder/cover_letter_prompt/strings_feder-cr.py` (51 lines) and `resume_job_description_prompt/strings_feder-cr.py` (169 lines).

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `Jobs_Applier_AI_Agent_AIHawk/src/libs/llm_manager.py` | Screening Q architecture | The 14-category question router (`answer_question_textual_wide_range`, `answer_question_numeric`, `answer_question_from_options`) is the clearest open-source blueprint for structured screening-Q dispatch; the pattern (classify → route → answer) is directly portable even without the missing prompt strings |
| `Jobs_Applier_AI_Agent_AIHawk/src/libs/resume_and_cover_builder/cover_letter_prompt/strings_feder-cr.py` | Cover letter prompt | A focused 3-paragraph cover letter prompt with JD analysis, ATS keyword strategy, and company-specific framing; good baseline for HUNT's cover letter generator |
| `Jobs_Applier_AI_Agent_AIHawk/src/libs/resume_and_cover_builder/resume_job_description_prompt/strings_feder-cr.py` | Resume tailoring prompts | Section-by-section prompts (header, education, experience, projects, achievements, certifications) with JD-alignment instructions; informs HUNT's per-section tailoring approach |
| `Jobs_Applier_AI_Agent_AIHawk/data_folder_example/plain_text_resume.yaml` | Resume YAML schema | Canonical flat-YAML profile shape with personal_information, education_details, experience_details, projects, certifications, languages — useful as a comparison point when designing HUNT's candidate profile schema |
| `Jobs_Applier_AI_Agent_AIHawk/data_folder_example/work_preferences.yaml` | Preferences schema | Location, experience level, job type, distance, company/title blacklist — covers the screening filter fields HUNT needs in its apply preferences model |

## What's NOT applicable

- `ai_hawk.llm.prompts` module — physically absent from the repo (removed due to copyright); do not attempt to reconstruct
- The LinkedIn Easy Apply browser driver — it is missing (removed with the plugins); HUNT uses Playwright via Claude-in-Chrome
- Their multi-provider LLM adapter chain (LangChain-based) — HUNT has its own LLM client
- Their auth / cookie management — HUNT's auth model is different
- Their Streamlit UI — HUNT has Next.js cockpit

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| Screening-Q router pattern from `llm_manager.py` (classify → 14-category dispatch → per-category chain) | `backend/src/hunt/submit/screening_router.py` | M |
| `cover_letter_prompt/strings_feder-cr.py` | `backend/src/hunt/apply/prompts/cover_letter_prompt.py` | S |
| `resume_job_description_prompt/strings_feder-cr.py` | `backend/src/hunt/apply/prompts/resume_tailoring_prompts.py` | S |

## Risks

- **AGPL-3.0 COPYLEFT:** Same risk as ApplyPilot — porting Python source that includes creative prompt strings could make HUNT AGPL. The cover-letter and resume-tailoring strings are borderline creative expression. Re-express them in HUNT's own words rather than copying verbatim.
- **DMCA history:** The project has an active DMCA dispute history (LinkedIn plugins removed "due to copyright considerations"). This signals the maintainer is under legal pressure; the upstream may be further stripped or taken down.
- **Incomplete codebase:** The missing `ai_hawk.llm.prompts` module means the `llm_manager.py` cannot run as-is — it will raise `ModuleNotFoundError` on import. The architecture is inspectable but not executable from this clone.
- **Last commit November 2025:** Six months of no commits; maintenance status uncertain given the legal situation.
- **LinkedIn TOS:** Automating LinkedIn Easy Apply violates LinkedIn's user agreement. HUNT should be aware of the same risk for any LinkedIn-facing automation.

## Conclusion

Inspiration-only. The repo is structurally damaged (missing its core prompts module) and carries AGPL + DMCA baggage. The single highest-leverage takeaway is the 14-category screening-question dispatch *pattern* in `llm_manager.py` — the idea of classifying a free-form question into a named category and routing it to a specialized chain is directly applicable to HUNT's submit flow without copying any code. Reconstruct the prompt strings from scratch in HUNT. Do not import or copy any AIHawk Python modules. For the cover-letter and tailoring prompts, treat them as prior art to understand the approach, then write HUNT's own versions.
