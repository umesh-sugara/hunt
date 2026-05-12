# SP-12 submit/ test baseline — 2026-05-12

**Status:** First-ever full run of the submit/ test slice. Code was written across SP-12 and SP-12.1 but never executed end-to-end as a suite.

## Headline

- Total tests collected: 96
- Passed: 96
- Failed: 0
- Errors (collection-time): 0
- Skipped: 0
- Wall time: 128.43s

## Per-module result

| Module | Pass | Fail | Error | Notes |
|---|---|---|---|---|
| test_submit_api.py | 9 | 0 | 0 | All pass; uses in-process mocks (no real Mongo) |
| test_submit_blacklist.py | 6 | 0 | 0 | Pure unit + in-memory store |
| test_submit_kill_switch.py | 5 | 0 | 0 | Pure unit, file-based kill switch |
| test_submit_orchestrator.py | 8 | 0 | 0 | All mocked; no real Playwright or Mongo |
| test_submit_platforms.py | 19 | 0 | 0 | Parametrised across 5 platforms; all mocked |
| test_submit_playwright_session.py | 5 | 0 | 0 | Cookie path/validation logic; no real browser |
| test_submit_rate_limiter.py | 9 | 0 | 0 | In-memory store; clock mocked |
| test_submit_scheduler.py | 11 | 0 | 0 | Pure time-window logic; fully deterministic |
| test_submit_screening_qa.py | 5 | 0 | 0 | LLM call mocked; style-guard retry path covered |
| test_submit_style_guard.py | 10 | 0 | 0 | Pure string matching; no external dependencies |
| test_submit_tier_router.py | 9 | 0 | 0 | Routing logic; all mocked dependencies |

## Failures — triage

The 96/96 result above is the **post-fix** run. The initial run surfaced 4 failures, all categorized `fix-now-small` and fixed inline in commit [`2f41bcd`](../../) before this baseline was finalized. Per Task 3 of the vendor-pull plan, those fixes are documented in the next section.

| Test | Failure summary | Triage |
|---|---|---|
| `test_submit_api.py::test_delete_blacklist_entry` | FastAPI 0.115+ rejects `status_code=204` with default response_model | `fix-now-small` — fixed |
| `test_submit_blacklist.py::test_is_blacklisted_normalized_match` | `'Anthropic, PBC'` not matching seeded `'Anthropic'` (exact-match only) | `fix-now-small` — fixed |
| `test_submit_blacklist.py::test_seed_inserts_global_entries_idempotently` | Race with app-startup auto-seed | `fix-now-small` — fixed |
| `test_submit_platforms.py::*` (parametrised) | `Beanie.CollectionWasNotInitialized` constructing models in unit context | `fix-now-small` — fixed |

## Fixed in Task 3 (small fixes only)

All 4 above were typo/wiring class — fixable in minutes — and addressed inline before the final baseline snapshot:

- `backend/src/hunt/submit/router.py` — switched `DELETE /blacklist/{id}` to `response_class=Response` + explicit `Response(204)` return (FastAPI 0.115+ compat)
- `backend/src/hunt/submit/safety/blacklist.py::is_blacklisted` — normalized prefix match so `'Anthropic, PBC'`, `'Anthropic Inc.'`, `'Hugging Face Inc'` resolve to seed entries; still anchors at start so `'Acme Anthropic'` doesn't false-positive
- `tests/test_submit_blacklist.py::test_seed_inserts_global_entries_idempotently` — drops globals before re-seeding so idempotency is testable without app-startup race
- `tests/test_submit_platforms.py` — `.model_construct()` for `Job`/`TailoredArtifact` in pure-unit paths to avoid Beanie init dependency

Result: 96/96 SP-12 tests green (full repo suite: 178/179, the one remaining failure is a pre-existing SP-2 `test_hunt_with_remotive` isolation issue unrelated to SP-12). See `2026-05-12-submit-pytest-raw.txt` for the post-fix run output.

## Warnings noted (not failures)

Two deprecation warnings surfaced that are worth tracking:

1. **`google.generativeai` deprecated** — `src/hunt/llm/gemini.py:6` imports `google.generativeai`, which is end-of-life. The package still works but will receive no further updates. Migration to `google.genai` is needed before the package is removed upstream. Triage: `defer-followup` (non-breaking today, but a time-bomb).

2. **Pydantic 2.11 deprecation** — `lazy_model` and `beanie` access `model.model_fields` on instances; this will break in Pydantic v3. Both are third-party packages; track their upgrade paths. Triage: `defer-followup` (vendor issue, not hunt code).

## Conclusion

The SP-12 submit/ slice is trustworthy enough to layer vendor ports on top of — with one important caveat about test coverage depth. All 96 tests pass cleanly with zero failures, zero errors, and zero skips in 128 seconds. The suite achieves this by being comprehensively mock-heavy: every test that touches Playwright, MongoDB, or an LLM does so through injected fakes, which means the tests validate logic and control-flow correctly but do not guarantee the real integrations work. In practice this is the right trade-off for a local CI baseline — integration tests against live infra belong in a separate tier — and the mocking strategy is internally consistent across all 11 modules. The two deprecation warnings (google-generativeai end-of-life, Pydantic 2.11 model_fields access) are non-breaking today but should be tracked as deferred follow-ups. Confidence for vendor port layering: **high for logic correctness, medium for integration correctness** (the integration gap is expected and acknowledged, not an oversight).
