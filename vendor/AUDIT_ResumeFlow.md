# AUDIT — ResumeFlow

**Date:** 2026-05-12
**Upstream:** https://github.com/Ztrimus/job-llm
**Resolved commit:** bdc97a4c2f85e0c5eca5a0fc762798988c605c4b
**License:** MIT
**Star count at clone time:** unknown (PyPI badge present; project has ACM Digital Library paper: dl.acm.org/doi/10.1145/3626772.3657680)
**Last commit on default branch:** 2025-09-28

## What's there

ResumeFlow is an academic + Streamlit tool (`web_app.py`) for LLM-driven resume personalization. Core logic is the `zlm/` Python package: `AutoApplyModel` in `zlm/__init__.py` orchestrates a `resume_cv_pipeline(job_url, master_resume)` that (1) extracts the JD via URL scraping, (2) parses both resume and JD into Pydantic schemas, (3) generates tailored resume JSON via LLM, and (4) renders it through a Jinja2 LaTeX template to PDF. The `zlm/prompts/` directory holds `resume_prompt.py` (RESUME_WRITER_PERSONA, JOB_DETAILS_EXTRACTOR, CV_GENERATOR, RESUME_DETAILS_EXTRACTOR) and `sections_prompt.py` (per-section prompts: achievements, certifications, education, experience, projects, skills). The `zlm/templates/resume.tex.jinja` is a Jinja2-wrapped LaTeX resume template with custom delimiters (`\BLOCK{`, `\VAR{`). There is no python-docx usage — the output format is LaTeX → PDF only. No `.j2` files other than the `.tex.jinja` template.

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `ResumeFlow/zlm/prompts/resume_prompt.py` | Prompt | `RESUME_WRITER_PERSONA` is a battle-tested 15-year-expert persona prompt with ATS optimization rules and the 6-second rule heuristic; `JOB_DETAILS_EXTRACTOR` shows a structured JD→JSON extraction prompt that maps cleanly to HUNT's job-parsing step |
| `ResumeFlow/zlm/prompts/sections_prompt.py` | Prompt | Per-section prompts (achievements, certifications, education, experience, projects, skills) with Pydantic output format instructions; directly informs HUNT's section-level resume tailoring prompts |
| `ResumeFlow/zlm/schemas/sections_schemas.py` | Pydantic schemas | Clean Pydantic v2 models for each resume section (Education, WorkExperience, Project, Certification, Skills, Achievements); usable as a reference for HUNT's candidate profile schema |
| `ResumeFlow/zlm/schemas/job_details_schema.py` | Pydantic schema | `JobDetails` schema — the structured output shape for a parsed JD; informs HUNT's JD model |
| `ResumeFlow/zlm/templates/resume.tex.jinja` | LaTeX template | Jinja2-LaTeX template with `\VAR{}` variable substitution and `\BLOCK{}` conditionals; shows a complete ATS-safe LaTeX layout including FontAwesome icons and hyperref; portable to HUNT's PDF generation path if LaTeX is chosen |
| `ResumeFlow/zlm/utils/latex_ops.py` | PDF generator | `latex_to_pdf()` function: Jinja2 rendering + LaTeX escaping + pdflatex compilation; the `escape_for_latex()` helper covers all special characters correctly |

## What's NOT applicable

- Streamlit web app (`web_app.py`) — HUNT has Next.js cockpit
- Their LLM client wrappers (`zlm/utils/llm_models.py`: ChatGPT, Gemini, OllamaModel) — HUNT has its own
- Their URL scraper (`zlm/utils/data_extraction.py`) — HUNT uses its own JD enrichment pipeline
- Their similarity metrics (`zlm/utils/metrics.py`: jaccard, cosine, overlap) — not needed for HUNT's approach

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| `ResumeFlow/zlm/prompts/resume_prompt.py` | `backend/src/hunt/apply/prompts/resume_writer_prompts.py` | S |
| `ResumeFlow/zlm/prompts/sections_prompt.py` | `backend/src/hunt/apply/prompts/section_tailoring_prompts.py` | S |
| `ResumeFlow/zlm/schemas/sections_schemas.py` | `backend/src/hunt/apply/schemas/resume_sections.py` | S |
| `ResumeFlow/zlm/schemas/job_details_schema.py` | `backend/src/hunt/apply/schemas/job_details.py` | S |
| `ResumeFlow/zlm/utils/latex_ops.py` + `zlm/templates/resume.tex.jinja` | `backend/src/hunt/apply/latex_renderer.py` + `backend/src/hunt/apply/templates/resume.tex.jinja` | M |

## Risks

- **MIT License:** Fully permissive. No copyleft risk. Safe to copy verbatim with attribution.
- **Last commit September 2025:** Eight months without commits; academic project, likely maintenance-complete. No active development risk — the code is stable.
- **LaTeX dependency:** `latex_to_pdf()` requires a local `pdflatex` installation; this is a system dependency HUNT would need to manage in CI/production if using the LaTeX path.
- **Pydantic v1/v2 mix:** The schemas use `pydantic.Field` but the project's `pyproject.toml` may pin an older Pydantic — validate schema compatibility with HUNT's Beanie/Pydantic version before porting.
- **No docx support:** Despite the user's resume-quality complaint involving `.docx` editing, this repo has zero python-docx usage. LaTeX-only.

## Conclusion

Yes, worth porting. MIT license means zero legal friction. The highest-leverage port is the `resume_prompt.py` + `sections_prompt.py` pair: these are the most refined open-source LLM resume-tailoring prompts available and map directly to HUNT's section-level tailoring in `backend/src/hunt/apply/`. Port the two prompt files first (S effort each). The Pydantic schemas are a clean secondary port that will inform HUNT's candidate data model. The LaTeX template + `latex_ops.py` are optional — only pursue if HUNT decides to offer a LaTeX/PDF resume path in addition to HTML.
