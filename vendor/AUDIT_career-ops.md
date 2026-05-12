# AUDIT — career-ops

**Date:** 2026-05-12
**Upstream:** https://github.com/santifer/career-ops
**Resolved commit:** 8e554cc4437c3a58e813378abb9b35e2e08a007e
**License:** MIT
**Star count at clone time:** unknown (star-history chart in README; no badge with a count)
**Last commit on default branch:** 2026-05-06

## What's there

career-ops is a CLI-agnostic AI job search pipeline built entirely as Claude Code / Gemini / Codex AGENTS.md + markdown mode files. There is no Python or Go backend — the "orchestrator" is the AI coding CLI itself reading `modes/*.md` instructions. The system has: an A-G offer evaluation rubric (6 weighted dimensions: CV match, North Star alignment, comp, culture, red flags, legitimacy), a portal scanner (`scan.mjs`) that hits Greenhouse/Ashby/Lever APIs directly at zero LLM cost, Playwright-based PDF generation from an HTML CV template (`generate-pdf.mjs`), a LaTeX path (`generate-latex.mjs`), a per-job application tracker (`data/applications.md`), a STAR+R interview story bank, and a candidate profile config schema (`config/profile.example.yml`). The `modes/` directory has 15 markdown mode files covering the full pipeline. Last commit was 6 days ago — actively maintained.

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `career-ops/AGENTS.md` | Agent system prompt | Full system-prompt architecture: data contract (user layer vs system layer), scoring logic, archetype routing, update checker, onboarding checklist — shows how to structure a multi-mode agent system without a custom framework |
| `career-ops/modes/oferta.md` | Evaluation rubric | A-G scoring rubric with 6 weighted dimensions, archetype-specific proof-point selection, STAR+R story generation, and Block G posting-legitimacy check; directly applicable to HUNT's offer-scoring module |
| `career-ops/modes/auto-pipeline.md` | Pipeline mode | Step-by-step pipeline orchestration (JD extraction → evaluate → save report → generate PDF → draft application answers → update tracker); the "draft application answers" section (Paso 4) has a strong tone framework ("I'm choosing you" posture) that HUNT's form-answer generator should adopt |
| `career-ops/modes/_profile.template.md` | Profile template | Archetype table, adaptive framing matrix, exit narrative, cross-cutting advantage fields — the cleanest open-source candidate-persona schema for driving per-role personalization |
| `career-ops/config/profile.example.yml` | Config schema | YAML candidate config: personal info, target_roles with archetypes + fit level, narrative (headline, exit story, superpowers, proof points), compensation, location, cv output format — usable as a reference for HUNT's candidate profile YAML |
| `career-ops/scan.mjs` | Portal scanner | Zero-token Greenhouse/Ashby/Lever API scanner with YAML-driven company list, title-keyword filtering, dedup against history TSV, and parallel fetch — directly portable to HUNT's discovery layer as a lightweight companion to Workday scraping |
| `career-ops/modes/scan.md` | Scanner mode | Agent instructions for running the scanner, interpreting output, and appending to pipeline — shows the human-in-the-loop review step HUNT should enforce before auto-apply |

## What's NOT applicable

- Their PDF/LaTeX generation pipeline (`generate-pdf.mjs`, `generate-latex.mjs`, `templates/`) — HUNT has its own resume generation path
- Their dashboard TUI (`dashboard/`) — HUNT has Next.js cockpit
- Their multi-language README variants and localization — not needed
- Their interview-prep story bank accumulation (`modes/interview-prep.md`) — HUNT does not currently scope interview prep in SP-12.2

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| A-G rubric from `modes/oferta.md` | `backend/src/hunt/apply/scoring/offer_rubric.md` (agent instruction) | S |
| Draft-answer tone framework from `modes/auto-pipeline.md` Paso 4 | `backend/src/hunt/submit/prompts/form_answer_tone.md` | S |
| `config/profile.example.yml` schema | `backend/src/hunt/apply/schemas/candidate_profile.yaml` (reference) | S |
| `scan.mjs` (Greenhouse/Ashby/Lever zero-token scanner) | `backend/src/hunt/apply/portal_scanner.mjs` | M |

## Risks

- **MIT License:** Fully permissive. No copyleft risk. Safe to copy, adapt, or embed.
- **Node.js dependency:** `scan.mjs` and related scripts require Node.js + `js-yaml`; HUNT's backend is Python. Either port the scanner logic to Python or keep it as a Node sidecar.
- **Actively maintained:** Last commit 6 days ago. The system layer (`modes/_shared.md`, scripts) may change; don't pin implementation details from `_shared.md` — it is explicitly the "auto-updatable" system layer.
- **Archetype specificity:** The default archetypes (AI Platform Engineer, Agentic Workflows, etc.) are tuned to Santiago's AI/automation job search. HUNT will need to generalize or parameterize the rubric dimensions.
- **No auto-submit:** career-ops deliberately never submits applications ("Human-in-the-Loop"). This is a design philosophy, not a technical gap. HUNT SP-12.2 does auto-submit — the rubric and pipeline modes are still applicable but the submit step is HUNT's own.

## Conclusion

Yes, worth porting — specifically the evaluation rubric and the portal scanner. The A-G rubric in `modes/oferta.md` is the most structured open-source offer-scoring framework found across all 5 repos; port it as an agent instruction file (S effort). The `scan.mjs` Greenhouse/Ashby/Lever scanner is zero-LLM-token and covers the ATS portals that ApplyPilot's Workday scraper does not — together they give HUNT broad portal coverage. The draft-application-answer tone framework ("I'm choosing you" posture) in `auto-pipeline.md` Paso 4 is the single highest-leverage prose snippet for HUNT's form-answer generator — adapt it immediately as a system prompt section in `submit/prompts/`. MIT license means no friction at any porting depth.
