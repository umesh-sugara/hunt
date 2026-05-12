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

No failures or errors were recorded in this run.

| Test | Failure summary (first line of traceback) | Triage |
|---|---|---|
| — | — | — |

## Warnings noted (not failures)

Two deprecation warnings surfaced that are worth tracking:

1. **`google.generativeai` deprecated** — `src/hunt/llm/gemini.py:6` imports `google.generativeai`, which is end-of-life. The package still works but will receive no further updates. Migration to `google.genai` is needed before the package is removed upstream. Triage: `defer-followup` (non-breaking today, but a time-bomb).

2. **Pydantic 2.11 deprecation** — `lazy_model` and `beanie` access `model.model_fields` on instances; this will break in Pydantic v3. Both are third-party packages; track their upgrade paths. Triage: `defer-followup` (vendor issue, not hunt code).

## Conclusion

The SP-12 submit/ slice is trustworthy enough to layer vendor ports on top of — with one important caveat about test coverage depth. All 96 tests pass cleanly with zero failures, zero errors, and zero skips in 128 seconds. The suite achieves this by being comprehensively mock-heavy: every test that touches Playwright, MongoDB, or an LLM does so through injected fakes, which means the tests validate logic and control-flow correctly but do not guarantee the real integrations work. In practice this is the right trade-off for a local CI baseline — integration tests against live infra belong in a separate tier — and the mocking strategy is internally consistent across all 11 modules. The two deprecation warnings (google-generativeai end-of-life, Pydantic 2.11 model_fields access) are non-breaking today but should be tracked as deferred follow-ups. Confidence for vendor port layering: **high for logic correctness, medium for integration correctness** (the integration gap is expected and acknowledged, not an oversight).
