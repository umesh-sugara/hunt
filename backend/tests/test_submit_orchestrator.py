"""Submit orchestrator tests with mocked submitters + Playwright session."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.models import CriticVerdict, ResumeBlock, TailoredArtifact, TailoredResume
from hunt.jobs.models import Job
from hunt.submit.models import Application, SubmitStatus
from hunt.submit.orchestrator import run_daily_submits
from hunt.submit.platforms.base import SubmitResult
from hunt.submit.safety.kill_switch import set_user_kill


@pytest.fixture
def auto_submit_mode(monkeypatch):
    """Force AUTO_SUBMIT mode for tests that assert the click-submit path."""
    monkeypatch.setenv("SUBMIT_MODE", "auto_submit")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.fixture
def form_fill_mode(monkeypatch):
    """Force FORM_FILL_ONLY mode (default)."""
    monkeypatch.setenv("SUBMIT_MODE", "form_fill_only")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


async def _make_job(user_id: str, source: str, company: str, ext: str) -> Job:
    job = Job(
        user_id=user_id,
        source=source,
        external_id=ext,
        title="GenAI Engineer",
        company=company,
        url=f"https://example.test/{ext}",
        description="Need Python.",
        legitimacy_score=0.95,
        legitimacy_reasons=[],
        match_score=0.85,
        rank_score=0.9,
    )
    await job.insert()
    return job


async def _make_tailored_artifact(user_id: str, job_id: str, score: float = 0.92) -> TailoredArtifact:
    resume = TailoredResume(
        full_name="Umesh",
        headline="AI Engineer",
        summary="...",
        blocks=[ResumeBlock(heading="Skills", bullets=["Python"])],
    )
    doc = TailoredArtifact(
        user_id=user_id,
        job_id=job_id,
        resume=resume,
        cover_letter="...",
        critic_verdict=CriticVerdict(verdict="pass", score=score, issues=[]),
        revision_count=0,
    )
    await doc.insert()
    return doc


@asynccontextmanager
async def _mock_playwright_session(*_args, **_kwargs):
    yield MagicMock()


@pytest.fixture
def stub_active_hours(monkeypatch):
    monkeypatch.setattr(
        "hunt.submit.orchestrator.is_active",
        lambda platform: (True, ""),
    )


@pytest.fixture
def stub_playwright_session(monkeypatch):
    monkeypatch.setattr(
        "hunt.submit.orchestrator.PlaywrightSession",
        lambda *a, **kw: _mock_playwright_session(),
    )


@pytest.fixture
def zero_delay(monkeypatch):
    monkeypatch.setattr("hunt.submit.orchestrator.human_delay", AsyncMock())


@pytest.fixture
def stub_tailor(monkeypatch):
    async def fake_tailor(*, user_id: str, job_id: str):
        return await _make_tailored_artifact(user_id, job_id)

    monkeypatch.setattr("hunt.submit.orchestrator.tailor_with_critic", fake_tailor)


def _patch_submitter(name: str, *, status: SubmitStatus, error: str | None = None):
    """Replace one of the platform submitter classes in the registry."""
    submitter_instance = MagicMock()

    async def _submit(**kwargs):
        return SubmitResult(
            status=status,
            platform=name,
            confirmation_url="https://example.test/applied" if status == SubmitStatus.SUBMITTED else None,
            error=error,
        )

    submitter_instance.submit = _submit
    cls = MagicMock(return_value=submitter_instance)
    return cls


@pytest.mark.asyncio
async def test_kill_switch_exits_early(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor):
    await _make_job("u1", "naukri", "Test Co", "x1")
    await set_user_kill("u1", enabled=True, reason="paused for review")

    summary = await run_daily_submits(user_id="u1", target_total_today=10)
    assert summary.total_completed == 0
    assert summary.candidates_considered == 0  # bailed before fetching
    apps = await Application.find_all().to_list()
    assert len(apps) == 0


@pytest.mark.asyncio
async def test_form_fill_mode_prepares_jobs(form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch):
    """Default mode: orchestrator counts in `prepared`, not `submitted`. Job stays shortlisted."""
    j1 = await _make_job("u1", "naukri", "Acme", "x1")
    j2 = await _make_job("u1", "wellfound", "Beta Co", "x2")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri",
        _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT),
    )
    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "wellfound",
        _patch_submitter("wellfound", status=SubmitStatus.READY_FOR_SUBMIT),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=10)
    assert summary.mode == "form_fill_only"
    assert summary.prepared == 2
    assert summary.submitted == 0
    assert summary.failed == 0
    assert summary.total_completed == 2

    # Jobs STAY shortlisted — user marks 'applied' after they actually click
    j1_fresh = await Job.get(j1.id)
    j2_fresh = await Job.get(j2.id)
    assert j1_fresh.status == "shortlisted"
    assert j2_fresh.status == "shortlisted"


@pytest.mark.asyncio
async def test_auto_submit_mode_submits_jobs(auto_submit_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch):
    """Opt-in AUTO_SUBMIT: orchestrator counts in `submitted` + Job marked 'applied'."""
    j1 = await _make_job("u1", "naukri", "Acme", "x1")
    j2 = await _make_job("u1", "wellfound", "Beta Co", "x2")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri",
        _patch_submitter("naukri", status=SubmitStatus.SUBMITTED),
    )
    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "wellfound",
        _patch_submitter("wellfound", status=SubmitStatus.SUBMITTED),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=10)
    assert summary.mode == "auto_submit"
    assert summary.submitted == 2
    assert summary.prepared == 0
    assert summary.failed == 0

    j1_fresh = await Job.get(j1.id)
    j2_fresh = await Job.get(j2.id)
    assert j1_fresh.status == "applied"
    assert j2_fresh.status == "applied"

    apps = await Application.find(Application.user_id == "u1").to_list()
    assert len(apps) == 2
    assert all(a.status == SubmitStatus.SUBMITTED.value for a in apps)


@pytest.mark.asyncio
async def test_blacklisted_company_skipped(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch):
    from hunt.submit.safety.blacklist import seed_global_blacklist
    await seed_global_blacklist()

    # Anthropic is in the global seed
    await _make_job("u1", "naukri", "Anthropic", "x1")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri",
        _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=5)
    assert summary.total_completed == 0
    assert summary.skipped_blacklist == 1

    apps = await Application.find(Application.user_id == "u1").to_list()
    assert len(apps) == 1
    assert apps[0].status == SubmitStatus.BLACKLISTED.value
    assert apps[0].skip_reason == "blacklisted_pending_t3"


@pytest.mark.asyncio
async def test_captcha_pauses_platform(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch):
    await _make_job("u1", "naukri", "AlphaCo", "x1")
    await _make_job("u1", "naukri", "BetaCo", "x2")
    await _make_job("u1", "naukri", "GammaCo", "x3")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri",
        _patch_submitter("naukri", status=SubmitStatus.CAPTCHA),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=10)
    assert summary.submitted == 0
    assert "naukri" in summary.captcha_paused
    # Only first job was actually attempted; rest were skipped because platform was paused
    apps = await Application.find(Application.user_id == "u1").to_list()
    assert len(apps) == 1  # the captcha hit
    assert apps[0].status == SubmitStatus.CAPTCHA.value


@pytest.mark.asyncio
async def test_critic_low_score_blocks_submit(app, stub_active_hours, stub_playwright_session, zero_delay, monkeypatch):
    await _make_job("u1", "naukri", "Test Co", "x1")

    async def low_score_tailor(*, user_id: str, job_id: str):
        return await _make_tailored_artifact(user_id, job_id, score=0.55)

    monkeypatch.setattr("hunt.submit.orchestrator.tailor_with_critic", low_score_tailor)

    summary = await run_daily_submits(user_id="u1", target_total_today=5)
    assert summary.total_completed == 0
    assert summary.skipped_critic == 1

    apps = await Application.find(Application.user_id == "u1").to_list()
    assert len(apps) == 1
    assert apps[0].status == SubmitStatus.BLOCKED_BY_CRITIC.value


@pytest.mark.asyncio
async def test_rate_limit_skips(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch):
    # Saturate naukri (cap=25) — create 27 jobs
    for i in range(27):
        await _make_job("u1", "naukri", f"Co{i}", f"x{i}")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri",
        _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=100)
    assert summary.total_completed == 25  # capped
    assert summary.skipped_rate_limit == 2


@pytest.mark.asyncio
async def test_no_submitter_for_source(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor):
    """Jobs from sources without a T1 submitter (e.g. remotive) are skipped."""
    await _make_job("u1", "remotive", "RemoteCo", "x1")
    summary = await run_daily_submits(user_id="u1", target_total_today=5)
    assert summary.total_completed == 0
    assert summary.skipped_no_submitter == 1
