"""Platform submitter tests.

We don't launch a real browser here. Each test mocks `Page` (and `query_selector`
return values) to verify the shared flow's branching:
  - happy path → SubmitResult.status == SUBMITTED
  - captcha early-exit → status == CAPTCHA
  - confirmation failure → status == FAILED
  - timeout → status == FAILED with timeout error

Real-DOM selector tuning is verified later via live smoke (Phase E).
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.models import CriticVerdict, ResumeBlock, TailoredArtifact, TailoredResume
from hunt.jobs.models import Job
from hunt.submit.models import SubmitStatus
from hunt.submit.platforms.foundit import FounditSubmitter
from hunt.submit.platforms.indeed import IndeedSubmitter
from hunt.submit.platforms.linkedin import LinkedInEasyApplySubmitter
from hunt.submit.platforms.naukri import NaukriSubmitter
from hunt.submit.platforms.wellfound import WellfoundSubmitter


ALL_SUBMITTERS = [
    (NaukriSubmitter, "naukri"),
    (IndeedSubmitter, "indeed"),
    (WellfoundSubmitter, "wellfound"),
    (FounditSubmitter, "foundit"),
    (LinkedInEasyApplySubmitter, "linkedin_easy_apply"),
]


def _job() -> Job:
    # model_construct bypasses Beanie's __init__ collection-getter — these are
    # pure unit tests, no DB involvement, no lifespan needed.
    return Job.model_construct(
        user_id="u1",
        source="naukri",
        external_id="x1",
        title="GenAI Engineer",
        company="Test Co",
        url="https://example.test/jobs/1",
        description="Need Python + RAG.",
        location=None,
        remote=False,
        posted_at=None,
        salary_min=None,
        salary_max=None,
        legitimacy_score=0.95,
        legitimacy_reasons=[],
        match_score=0.85,
        rank_score=0.9,
        status="shortlisted",
    )


def _artifact() -> TailoredArtifact:
    resume = TailoredResume(
        full_name="Umesh",
        headline="AI Engineer",
        summary="...",
        blocks=[ResumeBlock(heading="Skills", bullets=["Python"])],
    )
    return TailoredArtifact.model_construct(
        user_id="u1",
        job_id="job1",
        tailored_artifact_id=None,
        resume=resume,
        cover_letter="...",
        critic_verdict=CriticVerdict(verdict="pass", score=0.92, issues=[]),
        revision_count=0,
        pdf_path=None,
    )


def _mock_page(
    *,
    captcha_present: bool = False,
    success: bool = True,
    questions: list[str] | None = None,
) -> MagicMock:
    """Build a MagicMock that simulates the Playwright Page contract used by the flow."""
    page = MagicMock()
    page.url = "https://example.test/jobs/1/applied"
    page.goto = AsyncMock()
    page.click = AsyncMock()
    page.set_input_files = AsyncMock()
    page.wait_for_selector = AsyncMock()
    page.screenshot = AsyncMock()
    page.evaluate = AsyncMock(return_value=True)
    page.keyboard = MagicMock()
    page.keyboard.type = AsyncMock()

    captcha_el = MagicMock() if captcha_present else None
    success_el = MagicMock() if success else None
    question_els: list[MagicMock] = []
    if questions:
        for q in questions:
            el = MagicMock()
            el.inner_text = AsyncMock(return_value=q)
            el.click = AsyncMock()
            question_els.append(el)

    async def _query_selector(selector: str):
        if "captcha" in selector.lower():
            return captcha_el
        if "success" in selector.lower() or "applied" in selector.lower() or "sent" in selector.lower():
            return success_el
        return None

    async def _query_selector_all(selector: str):
        if "question" in selector.lower() or "label" in selector.lower():
            return question_els
        if "answer" in selector.lower() or "input" in selector.lower():
            return question_els  # 1:1 pairing for the default _fill_answers
        return []

    page.query_selector = AsyncMock(side_effect=_query_selector)
    page.query_selector_all = AsyncMock(side_effect=_query_selector_all)
    return page


@pytest.fixture(autouse=True)
def _zero_humanlike_delay(monkeypatch):
    """Skip the humanlike sleep so tests stay fast."""
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.human_delay",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "hunt.submit.playwright_session._HUMAN_DELAY_RANGE",
        (0.0, 0.0),
    )


@pytest.fixture
def auto_submit_mode(monkeypatch):
    """Force AUTO_SUBMIT mode for tests that exercise the click-submit path."""
    monkeypatch.setenv("SUBMIT_MODE", "auto_submit")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.fixture
def form_fill_mode(monkeypatch):
    """Force FORM_FILL_ONLY mode (default but explicit for test clarity)."""
    monkeypatch.setenv("SUBMIT_MODE", "form_fill_only")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.mark.parametrize("submitter_cls,name", ALL_SUBMITTERS)
def test_each_submitter_has_required_selectors(submitter_cls, name):
    sel = submitter_cls.selectors
    assert sel.apply_button
    assert sel.submit_button
    assert sel.confirmation_success
    assert sel.confirmation_failure
    assert submitter_cls.platform_name == name


@pytest.mark.parametrize("submitter_cls,_", ALL_SUBMITTERS)
@pytest.mark.asyncio
async def test_form_fill_mode_returns_ready_for_submit(submitter_cls, _, form_fill_mode, monkeypatch):
    """Default mode — form filled, banner injected, NO submit click, status=READY_FOR_SUBMIT."""
    page = _mock_page(success=True)
    sub = submitter_cls()
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.READY_FOR_SUBMIT
    assert result.platform == submitter_cls.platform_name
    # evaluate() called to inject highlight banner
    assert page.evaluate.called


@pytest.mark.parametrize("submitter_cls,_", ALL_SUBMITTERS)
@pytest.mark.asyncio
async def test_auto_submit_mode_returns_submitted(submitter_cls, _, auto_submit_mode, monkeypatch):
    """Opt-in AUTO_SUBMIT mode — actually clicks submit, status=SUBMITTED on success."""
    page = _mock_page(success=True)
    sub = submitter_cls()
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.SUBMITTED
    assert result.platform == submitter_cls.platform_name
    assert result.confirmation_url


@pytest.mark.asyncio
async def test_naukri_captcha_returns_early():
    page = _mock_page(captcha_present=True)
    sub = NaukriSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.CAPTCHA
    assert result.error == "captcha_detected"


@pytest.mark.asyncio
async def test_failure_outcome_returns_failed(auto_submit_mode):
    """Confirmation-failure is only meaningful in AUTO_SUBMIT mode."""
    page = _mock_page(success=False)
    sub = WellfoundSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED
    assert "confirmation_failure" in (result.error or "")


@pytest.mark.asyncio
async def test_unexpected_exception_is_captured():
    page = _mock_page()
    page.goto = AsyncMock(side_effect=RuntimeError("network down"))
    sub = WellfoundSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED
    assert "RuntimeError" in (result.error or "")
    assert "network down" in (result.error or "")


@pytest.mark.asyncio
async def test_screening_questions_are_answered(form_fill_mode, monkeypatch, tmp_path):
    """Screening QA runs in both modes; verify in FORM_FILL_ONLY (the default)."""
    page = _mock_page(success=True, questions=["Years of Python?", "Notice period?"])

    fake_answers = {"Years of Python?": "4 years.", "Notice period?": "30 days."}

    async def fake_answer(**_kw):
        return fake_answers

    monkeypatch.setattr("hunt.submit.platforms._shared.answer_questions", fake_answer)
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )

    sub = NaukriSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.READY_FOR_SUBMIT
    assert result.screening_answers == fake_answers
