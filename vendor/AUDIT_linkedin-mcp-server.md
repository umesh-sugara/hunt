# AUDIT — linkedin-mcp-server

**Date:** 2026-05-12
**Upstream:** https://github.com/stickerdaniel/linkedin-mcp-server
**Resolved commit:** a67d867d969842895f501d157e6c7cbfb86a501b
**License:** Apache-2.0
**Star count at clone time:** unknown (CI/release badges present; PyPI package `linkedin-scraper-mcp` is active)
**Last commit on default branch:** 2026-05-10

## What's there

A FastMCP server that wraps a Patchright (stealth Playwright) browser session to scrape LinkedIn and expose it as MCP tools. Auth is persistent-profile / cookie-based (stored in `~/.linkedin-mcp/`). The server is tool-registry style: `tools/person.py`, `tools/company.py`, `tools/job.py`, `tools/messaging.py`, `tools/feed.py` each register tools onto a `FastMCP` instance. A `SequentialToolExecutionMiddleware` serializes all tool calls (no concurrent LinkedIn requests). Key tools: `search_jobs`, `get_job_details`, `get_person_profile`, `get_company_profile`, `get_company_employees`, `search_people`, `send_message`, `get_inbox`. Auth uses browser profile cloning per worker, not OAuth or the LinkedIn API — the server explicitly states it uses a "real browser session" and does not exploit undocumented APIs.

## High-value files (for HUNT)

| File in vendor/ | Type | Why useful |
|---|---|---|
| `linkedin-mcp-server/linkedin_mcp_server/tools/job.py` | Tool spec | `search_jobs` and `get_job_details` tool signatures show what LinkedIn data is extractable per job (sections map, innerText extraction strategy) — informs HUNT's LinkedIn job-data contract |
| `linkedin-mcp-server/linkedin_mcp_server/sequential_tool_middleware.py` | Rate-limit pattern | Serializing all LinkedIn tool calls via middleware is the correct approach to avoid session warnings; HUNT should adopt the same pattern |
| `linkedin-mcp-server/linkedin_mcp_server/authentication.py` | Auth pattern | Cookie-based persistent profile with `--login` flow and clone-per-worker is the safest browser-auth pattern for LinkedIn; HUNT can mirror this approach |

## What's NOT applicable

- The FastMCP server itself — HUNT routes through Claude-in-Chrome, not an MCP server sidecar
- Their Docker deployment (`Dockerfile`, `docker-compose.yml`) — HUNT runs natively
- Their scraping implementation details (`scraping/extractor.py`, `scraping/fields.py`) — HUNT will use Claude-in-Chrome's DOM tools, not custom extractors
- Their `get_inbox` / `send_message` tools — HUNT does not perform LinkedIn outreach in SP-12.2

## Port targets in HUNT

| vendor/ file | HUNT destination | Effort estimate |
|---|---|---|
| Auth pattern from `authentication.py` (profile clone, `--login` flow, cookie portability) | `backend/src/hunt/apply/linkedin_session.py` | M |
| Sequential middleware pattern from `sequential_tool_middleware.py` | `backend/src/hunt/apply/browser_middleware.py` | S |

## Risks

- **Apache-2.0:** Permissive license. No copyleft risk. Safe to read, adapt, and incorporate patterns.
- **LinkedIn TOS:** The README acknowledges LinkedIn prohibits automated tools. The server is careful ("real browser session, not undocumented APIs") but TOS risk remains for any LinkedIn automation.
- **Rate-limit exposure:** The server warns that LinkedIn may issue warnings for high automation volume. HUNT must implement its own rate limits on top; the server has none built in.
- **Auth brittleness:** Persistent browser profiles expire; LinkedIn may force re-auth. The `--login` flow requires interactive browser access — cannot be automated in CI.
- **Patchright dependency:** Uses Patchright (stealth Playwright fork) to evade bot detection. This is a dependency HUNT would need to evaluate independently if adopting the browser-auth pattern.

## Conclusion

This repo is an evaluator, not a primary port target. HUNT already has Claude-in-Chrome for LinkedIn navigation, which is a functionally equivalent and already-established path. The main value from this audit is the architectural confirmation that: (1) cookie-based persistent profile is the right auth model for LinkedIn, (2) sequential tool serialization is necessary to avoid session warnings. Port those two patterns as lightweight adapters in `backend/src/hunt/apply/`. Do not replace Claude-in-Chrome with the MCP server — the overhead of running a sidecar MCP process is not justified given the existing capability. Apache-2.0 means there is no license barrier to any level of adoption.
