# AUDIT — ApplyPilot

**Date:** 2026-05-12
**Upstream:** https://github.com/Pickle-Pixel/ApplyPilot
**Resolved commit:** 4a8d521f67f5139811c0a910ef37410f8e6d836a
**License:** AGPL-3.0
**Star count at clone time:** unknown (dynamic shield badge only in README)
**Last commit on default branch:** 2026-03-08

## What's there

ApplyPilot is a 6-stage autonomous job application pipeline: Discover → Enrich → Score → Tailor → Cover Letter → Auto-Apply. The Python package (`src/applypilot/`) is cleanly structured into `discovery/`, `scoring/`, `apply/`, and `config/` sub-packages. Discovery covers JobSpy (5 boards), a Workday CXS API scraper (`discovery/workday.py`), and a Playwright-based smart extractor (`discovery/smartextract.py`). The apply stage uses Claude Code as the browser agent: `apply/prompt.py` (624 lines) builds a full instruction prompt from the user's `profile.json`; `apply/launcher.py` spawns Chrome + Claude Code instances. Configuration lives in `config/employers.yaml` (48 Workday employer entries, 305 lines) and `config/sites.yaml` (181 lines, 40+ direct career sites, blocked-ATS list, SSO blocklist).

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `ApplyPilot/src/applypilot/config/employers.yaml` | Workday employer registry | 48 pre-mapped Workday tenant + site_id + base_url entries; directly seedings SP-12.2's Workday portal list without research overhead |
| `ApplyPilot/src/applypilot/config/sites.yaml` | ATS/site config | Blocked-ATS list (iBegin), blocked-SSO domains (Okta, Azure AD, Auth0), blocked-site patterns (Glassdoor, Accenture), and 40+ direct-search site URL templates — saves HUNT a full research pass |
| `ApplyPilot/src/applypilot/apply/prompt.py` | Agent prompt | 624-line form-fill prompt covering profile injection, location gating, salary negotiation, CAPTCHA detection, EEO defaults, dry-run flag, and the "check all pre-filled fields" heuristic; directly portable to HUNT's submit prompt builder |
| `ApplyPilot/src/applypilot/apply/chrome.py` | Browser adapter | CDP port management, multi-worker Chrome lifecycle, cleanup on exit; relevant to HUNT's Playwright session management |
| `ApplyPilot/src/applypilot/discovery/workday.py` | Workday scraper | CXS JSON API scraper (zero-browser, pure HTTP) with location filtering, YAML registry loading, and SQLite persistence; shows the API shape for Workday job search |
| `ApplyPilot/src/applypilot/discovery/smartextract.py` | JD extractor | Two-phase LLM extraction (JSON-LD → CSS selector → AI fallback) for arbitrary career sites; informs HUNT's enrichment layer |
| `ApplyPilot/profile.example.json` | Profile schema | Canonical profile shape (personal, work_auth, compensation, experience, availability, eeo_voluntary) that maps cleanly to HUNT's candidate model |

## What's NOT applicable

- Their 6-stage orchestration CLI (`pipeline.py`, `cli.py`, `main.py`) — HUNT uses SP-12 orchestrator
- Their SQLite database and `database.py` — HUNT uses Beanie/MongoDB
- Their LLM client (`llm.py`, `scoring/`) — HUNT has its own LLM client
- Their resume tailoring and cover-letter generation (scoring stage) — HUNT has its own pipeline
- Their wizard/onboarding UI (`wizard/`) — HUNT has Next.js cockpit
- Their JobSpy wrapper (`discovery/jobspy.py`) — HUNT's discovery layer is separate

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| `ApplyPilot/src/applypilot/config/employers.yaml` | `backend/src/hunt/submit/portals/workday_employers.yaml` | S |
| `ApplyPilot/src/applypilot/config/sites.yaml` | `backend/src/hunt/submit/portals/sites_blocklist.yaml` | S |
| `ApplyPilot/src/applypilot/apply/prompt.py` (sections: `_build_profile_summary`, `_build_screening_section`, `_build_hard_rules`, `_build_captcha_section`, `build_prompt`) | `backend/src/hunt/submit/prompt_builder.py` | M |
| `ApplyPilot/src/applypilot/discovery/workday.py` | `backend/src/hunt/apply/workday_scraper.py` | M |

## Risks

- **AGPL-3.0 COPYLEFT:** Any distribution of HUNT that incorporates ApplyPilot source code would require HUNT itself to be AGPL. This is the primary legal risk. Porting creative expression (prose prompts, algorithmic logic) may trigger copyleft even for non-literal adaptation.
- **Upstream health:** Last commit 2026-03-08, repo is ~3 months old with a single maintainer. Abandonment risk is moderate.
- **LinkedIn TOS / automation legality:** ApplyPilot's Workday scraper hits undocumented CXS APIs; tenants may rate-limit or block. The sites.yaml already documents known failures (iBegin CAPTCHA).
- **DOM/API brittleness:** The prompt instructs Claude Code to navigate forms autonomously — this strategy is resilient by design, but individual ATS DOM changes still break the flow.
- **Profile schema coupling:** `build_prompt` is tightly coupled to `profile.json` field names; reshaping to HUNT's candidate model requires careful field mapping.

## Conclusion

Yes, worth porting — specifically as a data-only + inspiration extraction, not a code copy. The single highest-leverage item is `employers.yaml`: 48 pre-validated Workday tenants that would otherwise require manual research for SP-12.2. Port that YAML verbatim (it's factual data, not creative expression, so AGPL copyleft risk is minimal for a pure data file). The `prompt.py` screening-question and CAPTCHA-handling sections are the next target — adapt the prose into HUNT's own prompt builder rather than importing the module, keeping HUNT's codebase clean of AGPL-licensed Python. Do not import or extend any ApplyPilot Python classes directly.
