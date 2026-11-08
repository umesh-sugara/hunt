"""Submit orchestrator tests with mocked submitters + Playwright session."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.models import CriticVerdict, ResumeBlock, TailoredArtifact, TailoredResume
from hunt.jobs.models import Job
from hunt.submit.models import Application, SubmitStatus, SubmitTier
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
    cls.platform_name = name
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
async def test_submit_flow_renders_tailored_pdf_before_platform_upload(
    form_fill_mode,
    app,
    stub_active_hours,
    stub_playwright_session,
    zero_delay,
    stub_tailor,
    monkeypatch,
    tmp_path,
):
    monkeypatch.chdir(tmp_path)
    job = await _make_job("u1", "linkedin", "PDF Co", "x-pdf")

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "linkedin_easy_apply",
        _patch_submitter("linkedin_easy_apply", status=SubmitStatus.READY_FOR_SUBMIT),
    )

    summary = await run_daily_submits(user_id="u1", target_total_today=1)
    assert summary.prepared == 1

    artifact = await TailoredArtifact.find_one(TailoredArtifact.user_id == "u1")
    assert artifact is not None
    assert artifact.job_id == str(job.id)
    assert artifact.pdf_path == str(Path("data/resumes/u1") / str(job.id) / f"{artifact.id}.pdf")
    assert Path(artifact.pdf_path).exists()
    assert Path(artifact.pdf_path).read_bytes().startswith(b"%PDF")


@pytest.mark.asyncio
async def test_pdf_render_failure_releases_reservation_and_skips_platform(
    form_fill_mode,
    app,
    stub_active_hours,
    stub_playwright_session,
    zero_delay,
    stub_tailor,
    monkeypatch,
):
    await _make_job("u1", "linkedin", "Broken PDF Co", "x-broken-pdf")
    submitter = MagicMock()
    submitter.submit = AsyncMock()
    submitter_cls = MagicMock(return_value=submitter)
    submitter_cls.platform_name = "linkedin_easy_apply"

    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "linkedin_easy_apply",
        submitter_cls,
    )
    monkeypatch.setattr(
        "hunt.submit.orchestrator.ensure_resume_pdf",
        AsyncMock(side_effect=RuntimeError("render boom")),
    )
    release = AsyncMock()
    monkeypatch.setattr("hunt.submit.orchestrator.rate_limiter.release", release)

    summary = await run_daily_submits(user_id="u1", target_total_today=1)
    assert summary.failed == 1
    assert summary.total_completed == 0
    release.assert_awaited_once()
    submitter.submit.assert_not_awaited()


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


# ---------------------------------------------------------------------------
# Review queue / confidence ramp (spec 2026-05-31-auto-apply-confidence-ramp)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _trusted_by_default(monkeypatch):
    """Pre-ramp tests exercise the submit path directly: treat every platform as trusted.

    Review-queue tests opt back in with the `review_first` fixture.
    """
    async def _trusted(user_id: str, platform: str) -> str:
        return "trusted_auto"

    monkeypatch.setattr("hunt.submit.orchestrator.platform_phase", _trusted)


@pytest.fixture
def review_first(monkeypatch):
    from hunt.config import get_settings
    from hunt.submit import review

    # The ramp is the form_fill_only/default behaviour; auto_submit mode bypasses it (see tests below).
    monkeypatch.setenv("SUBMIT_MODE", "form_fill_only")
    monkeypatch.setenv("ATS_AUTO_SUBMIT", "false")
    get_settings.cache_clear()  # type: ignore[attr-defined]
    monkeypatch.setattr("hunt.submit.orchestrator.platform_phase", review.platform_phase)
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


def _registry():
    return __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY


async def _seed_approvals(user_id: str, platform: str, n: int) -> None:
    from hunt.submit.models import ResumePacketReview

    for i in range(n):
        await ResumePacketReview(
            user_id=user_id, job_id=f"seed-{platform}-{i}", artifact_id=f"a{i}",
            platform=platform, company=f"Seed {i}", title="AI Engineer", status="approved",
        ).insert()


@pytest.mark.asyncio
async def test_review_first_queues_packet_and_never_calls_submitter(
    review_first, form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.safety import rate_limiter

    await _make_job("u1", "naukri", "Acme", "r1")
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    summary = await run_daily_submits(user_id="u1", target_total_today=5)

    assert summary.queued_for_review == 1
    assert summary.total_completed == 0
    submitter_cls.assert_not_called()
    reviews = await ResumePacketReview.find_all().to_list()
    assert len(reviews) == 1
    assert reviews[0].status == "pending"
    assert reviews[0].platform == "naukri"
    assert reviews[0].company == "Acme"
    assert reviews[0].critic_score == pytest.approx(0.92)
    # Nothing was submitted, so the day's quota is untouched
    reservation = await rate_limiter.check_and_reserve("u1", "naukri")
    assert reservation.count_after == 1


@pytest.mark.asyncio
async def test_review_first_does_not_requeue_same_job(
    review_first, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview

    await _make_job("u1", "naukri", "Acme", "r1")
    monkeypatch.setitem(_registry(), "naukri", _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT))

    await run_daily_submits(user_id="u1", target_total_today=5)
    second = await run_daily_submits(user_id="u1", target_total_today=5)

    assert second.queued_for_review == 0
    assert second.skipped_in_review == 1
    assert await ResumePacketReview.find_all().count() == 1


@pytest.mark.asyncio
async def test_platform_turns_trusted_after_threshold_and_submits(
    review_first, form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview

    await _seed_approvals("u1", "naukri", 10)
    await _make_job("u1", "naukri", "Acme", "t1")
    monkeypatch.setitem(_registry(), "naukri", _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT))

    summary = await run_daily_submits(user_id="u1", target_total_today=5)

    assert summary.queued_for_review == 0
    assert summary.prepared == 1
    auto = await ResumePacketReview.find(ResumePacketReview.status == "auto").to_list()
    assert len(auto) == 1 and auto[0].company == "Acme"


@pytest.mark.asyncio
async def test_trust_is_per_platform(review_first, app):
    from hunt.submit.review import platform_phase

    await _seed_approvals("u1", "naukri", 10)
    assert await platform_phase("u1", "naukri") == "trusted_auto"
    assert await platform_phase("u1", "indeed") == "review_first"
    assert await platform_phase("u2", "naukri") == "review_first"


@pytest.mark.asyncio
async def test_serious_reject_drops_platform_back_to_review_first(review_first, app):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.review import platform_phase, reject

    await _seed_approvals("u1", "naukri", 10)
    bad = ResumePacketReview(
        user_id="u1", job_id="j-bad", artifact_id="a-bad", platform="naukri",
        company="Bad Co", title="AI Engineer", status="pending",
    )
    await bad.insert()

    await reject("u1", str(bad.id), notes="invented a metric", serious=True)
    assert await platform_phase("u1", "naukri") == "review_first"

    # Ten fresh approvals after the incident restore trust
    await _seed_approvals("u1", "naukri", 10)
    assert await platform_phase("u1", "naukri") == "trusted_auto"


@pytest.mark.asyncio
async def test_non_serious_reject_keeps_trust(review_first, app):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.review import platform_phase, reject

    await _seed_approvals("u1", "naukri", 10)
    r = ResumePacketReview(
        user_id="u1", job_id="j-x", artifact_id="a-x", platform="naukri",
        company="Meh Co", title="AI Engineer", status="pending",
    )
    await r.insert()
    await reject("u1", str(r.id), notes="not interested in this company", serious=False)
    assert await platform_phase("u1", "naukri") == "trusted_auto"


@pytest.mark.asyncio
async def test_attempt_single_blocks_unapproved_packet_in_review_first(
    review_first, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.orchestrator import attempt_single

    job = await _make_job("u1", "naukri", "Acme", "s1")
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    app_doc = await attempt_single(user_id="u1", job_id=str(job.id))

    submitter_cls.assert_not_called()
    assert app_doc is not None
    assert app_doc.status == SubmitStatus.AWAITING_REVIEW.value


@pytest.mark.asyncio
async def test_attempt_single_with_approved_review_submits(
    review_first, form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.orchestrator import attempt_single

    job = await _make_job("u1", "naukri", "Acme", "s2")
    artifact = await _make_tailored_artifact("u1", str(job.id))
    review = ResumePacketReview(
        user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), platform="naukri",
        company="Acme", title="GenAI Engineer", status="approved",
    )
    await review.insert()
    monkeypatch.setitem(_registry(), "naukri", _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT))

    app_doc = await attempt_single(
        user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), review_id=str(review.id)
    )
    assert app_doc.status == SubmitStatus.READY_FOR_SUBMIT.value


@pytest.mark.asyncio
async def test_attempt_single_rejects_review_that_is_not_approved(
    review_first, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.orchestrator import attempt_single

    job = await _make_job("u1", "naukri", "Acme", "s3")
    artifact = await _make_tailored_artifact("u1", str(job.id))
    review = ResumePacketReview(
        user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), platform="naukri",
        company="Acme", title="GenAI Engineer", status="rejected",
    )
    await review.insert()
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    app_doc = await attempt_single(
        user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), review_id=str(review.id)
    )
    submitter_cls.assert_not_called()
    assert app_doc.status == SubmitStatus.AWAITING_REVIEW.value


@pytest.mark.asyncio
async def test_confidence_summary_counts(review_first, app):
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.review import confidence_summary

    await _seed_approvals("u1", "naukri", 3)
    await ResumePacketReview(
        user_id="u1", job_id="p1", artifact_id="ap", platform="indeed",
        company="P", title="t", status="pending",
    ).insert()

    rows = {r.platform: r for r in await confidence_summary("u1")}
    assert rows["naukri"].approved == 3
    assert rows["naukri"].threshold == 10
    assert rows["naukri"].phase == "review_first"
    assert rows["indeed"].pending == 1
    assert set(rows) == {"naukri", "indeed", "wellfound", "foundit", "linkedin_easy_apply", "greenhouse", "lever", "ashby", "workday"}


def test_keyword_overlap():
    from hunt.submit.review import keyword_overlap

    matched, missing = keyword_overlap(
        "We need Python, LangGraph, RAG and Kubernetes experience.",
        "Built RAG pipelines in Python with LangGraph agents.",
    )
    assert {"python", "langgraph", "rag"} <= set(matched)
    assert "kubernetes" in missing


@pytest.mark.asyncio
async def test_approved_job_is_not_requeued_or_resubmitted(
    review_first, form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    """form_fill_only leaves the job 'shortlisted'; an approved packet must still block it."""
    from hunt.submit import review
    from hunt.submit.models import ResumePacketReview

    await _make_job("u1", "naukri", "Acme", "r1")
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    await run_daily_submits(user_id="u1", target_total_today=5)
    pending = await ResumePacketReview.find_one(ResumePacketReview.status == "pending")
    await review.approve("u1", str(pending.id))
    await _seed_approvals("u1", "naukri", 10)  # platform now trusted

    again = await run_daily_submits(user_id="u1", target_total_today=5)

    assert again.skipped_in_review == 1
    assert again.prepared == 0
    submitter_cls.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_approvals_only_one_wins(app):
    import asyncio

    from hunt.submit import review
    from hunt.submit.models import ResumePacketReview

    doc = ResumePacketReview(
        user_id="u1", job_id="j1", artifact_id="a1", platform="naukri",
        company="Acme", title="AI Engineer",
    )
    await doc.insert()

    results = await asyncio.gather(
        review.approve("u1", str(doc.id)),
        review.approve("u1", str(doc.id)),
        return_exceptions=True,
    )

    wins = [r for r in results if isinstance(r, ResumePacketReview)]
    losses = [r for r in results if isinstance(r, review.ReviewStateError)]
    assert len(wins) == 1 and len(losses) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('platform',['naukri','greenhouse','lever','ashby'])
@pytest.mark.parametrize("case", ["foreign_owner", "wrong_job", "block", "revise", "low", "nan", "wrong_review_artifact", "wrong_review_platform"])
async def test_single_packet_safety_prevents_browser_without_mongo(case,platform):
    """Independent invalid-packet oracle: no browser/PDF work and quota returned."""
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.submit import orchestrator as flow

    jid, aid = PydanticObjectId(), PydanticObjectId()
    job = SimpleNamespace(id=jid, user_id="owner", source="naukri", company="Acme", url="https://www.naukri.com/job")
    job.source=platform
    job.url={'naukri':'https://www.naukri.com/job','greenhouse':'https://job-boards.greenhouse.io/acme/jobs/42','lever':'https://jobs.lever.co/acme/role','ashby':'https://jobs.ashbyhq.com/acme/role'}[platform]
    artifact = SimpleNamespace(id=aid, user_id="owner", job_id=str(jid),
                               critic_verdict=SimpleNamespace(verdict="pass", score=0.95))
    review = SimpleNamespace(status="approved", job_id=str(jid), artifact_id=str(aid), platform=platform)
    if case == "foreign_owner": artifact.user_id = "other"
    if case == "wrong_job": artifact.job_id = str(PydanticObjectId())
    if case in ("block", "revise"): artifact.critic_verdict.verdict = case
    if case == "low": artifact.critic_verdict.score = 0.1
    if case == "nan": artifact.critic_verdict.score = float("nan")
    if case == "wrong_review_artifact": review.artifact_id = str(PydanticObjectId())
    if case == "wrong_review_platform": review.platform = "indeed"
    reservation = SimpleNamespace(allowed=True)
    with (
        patch.object(flow.Job, "get", AsyncMock(return_value=job)),
        patch("hunt.apply.models.TailoredArtifact.get", AsyncMock(return_value=artifact)),
        patch.object(flow, "is_killed", AsyncMock(return_value=(False, ""))),
        patch.object(flow, "is_active", return_value=(True, "")),
        patch.object(flow, "is_blacklisted", AsyncMock(return_value=False)),
        patch.object(flow.rate_limiter, "check_and_reserve", AsyncMock(return_value=reservation)),
        patch.object(flow.rate_limiter, "release", AsyncMock()) as release,
        patch.object(flow, "get_owned", AsyncMock(return_value=review)),
        patch.object(flow, "_persist_skip", AsyncMock()) as skip,
        patch.object(flow, "PlaywrightSession") as browser,
        patch.object(flow, "ensure_resume_pdf", AsyncMock()) as pdf,
    ):
        await flow.attempt_single(user_id="owner", job_id=str(jid), artifact_id=str(aid), review_id=str(PydanticObjectId()))
        browser.assert_not_called()
        pdf.assert_not_awaited()
        release.assert_awaited_once_with(reservation)
        skip.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["naukri","greenhouse","lever","ashby"])
@pytest.mark.parametrize("outcome", ["submitted", "handoff_timeout", "browser_error", "pdf_error", "cancel"])
async def test_durable_packet_claim_real_mongo(app, monkeypatch, outcome, platform):
    import asyncio
    from contextlib import asynccontextmanager
    from hunt.submit import orchestrator as flow
    from hunt.submit.models import Application
    from hunt.submit.platforms.base import SubmitResult
    from hunt.apply.models import TailoredArtifact, TailoredResume, CriticVerdict
    job=await _make_job("u1",platform,"Acme","durable")
    packet=TailoredArtifact(user_id="u1",job_id=str(job.id),resume=TailoredResume(full_name="Fixture",headline="AI",summary="Fixture",blocks=[]),cover_letter="Fixture",critic_verdict=CriticVerdict(verdict="pass",score=.9))
    await packet.insert()
    entered,release=asyncio.Event(),asyncio.Event()
    calls=[]
    class Submitter:
        async def submit(self,**kwargs):
            calls.append(kwargs);entered.set();await release.wait()
            if outcome=="browser_error": raise RuntimeError("unknown provider detail")
            if outcome=="cancel": raise asyncio.CancelledError()
            return SubmitResult(status=SubmitStatus.SUBMITTED if outcome=="submitted" else SubmitStatus.READY_FOR_SUBMIT,
                platform=platform,error="handoff_timeout" if outcome=="handoff_timeout" else None)
    @asynccontextmanager
    async def session(*args): yield object()
    monkeypatch.setattr(flow,"PlaywrightSession",session)
    renderer=AsyncMock()
    if outcome=="pdf_error": renderer.side_effect=OSError()
    monkeypatch.setattr(flow,"ensure_resume_pdf",renderer)
    first=asyncio.create_task(flow._execute_packet(user_id="u1",job=job,artifact=packet,platform=platform,submitter_cls=Submitter))
    if outcome!="pdf_error":
        await asyncio.wait_for(entered.wait(),15)
        second=await flow._execute_packet(user_id="u1",job=job,artifact=packet,platform=platform,submitter_cls=Submitter)
        assert second is None
        release.set()
    if outcome=="cancel":
        with pytest.raises(asyncio.CancelledError): await first
    else: await first
    rows=await Application.find({"user_id":"u1","job_id":str(job.id)}).to_list()
    assert len(rows)==1
    row=rows[0]
    assert row.tier == ("T1_AUTO" if platform=="naukri" else "T2_FORM")
    if outcome=="pdf_error":
        assert row.submission_certainty=="not_submitted" and not row.active_claim and not calls
    else:
        assert row.active_claim and len(calls)==1
        assert row.submission_certainty==("submitted" if outcome=="submitted" else "unknown")
        again=await flow._execute_packet(user_id="u1",job=job,artifact=packet,platform=platform,submitter_cls=Submitter)
        assert again is None


@pytest.mark.asyncio
async def test_daily_single_share_durable_claim_real_mongo(app,monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from hunt.submit import orchestrator as flow
    from hunt.submit.models import Application
    from hunt.submit.platforms.base import SubmitResult
    from hunt.apply.models import TailoredArtifact, TailoredResume, CriticVerdict
    job=await _make_job("u1","naukri","Acme","daily-single")
    packet=TailoredArtifact(user_id="u1",job_id=str(job.id),resume=TailoredResume(full_name="Fixture",headline="AI",summary="Fixture",blocks=[]),cover_letter="Fixture",critic_verdict=CriticVerdict(verdict="pass",score=.9))
    await packet.insert()
    entered,release=asyncio.Event(),asyncio.Event();calls=[]
    class Submitter:
        platform_name="naukri"
        async def submit(self,**kwargs):
            calls.append(kwargs);entered.set();await release.wait()
            return SubmitResult(status=SubmitStatus.SUBMITTED,platform="naukri")
    @asynccontextmanager
    async def session(*args): yield object()
    monkeypatch.setitem(flow.SUBMITTER_REGISTRY,"naukri",Submitter)
    monkeypatch.setattr(flow,"PlaywrightSession",session)
    monkeypatch.setattr(flow,"ensure_resume_pdf",AsyncMock())
    monkeypatch.setattr(flow,"tailor_with_critic",AsyncMock(return_value=packet))
    monkeypatch.setattr(flow,"platform_phase",AsyncMock(return_value=flow.TRUSTED_AUTO))
    monkeypatch.setattr(flow,"already_reviewed",AsyncMock(return_value=False))
    monkeypatch.setattr(flow,"is_killed",AsyncMock(return_value=(False,"")))
    monkeypatch.setattr(flow,"is_blacklisted",AsyncMock(return_value=False))
    monkeypatch.setattr(flow,"is_active",lambda _: (True,""))
    monkeypatch.setattr(flow.rate_limiter,"check_and_reserve",AsyncMock(return_value=SimpleNamespace(allowed=True)))
    monkeypatch.setattr(flow.rate_limiter,"release",AsyncMock())
    monkeypatch.setattr(flow,"human_delay",AsyncMock())
    daily=asyncio.create_task(flow.run_daily_submits(user_id="u1",target_total_today=1))
    await asyncio.wait_for(entered.wait(),15)
    try:
        other=await flow.attempt_single(user_id="u1",job_id=str(job.id),artifact_id=str(packet.id))
        assert other is None
    finally: release.set()
    summary=await daily
    assert summary.submitted==1 and len(calls)==1
    assert await Application.find({"user_id":"u1","job_id":str(job.id)}).count()==1


def test_retry_history_barriers_without_mongo():
    from types import SimpleNamespace
    from hunt.submit.orchestrator import _history_blocks
    def row(**kwargs): return SimpleNamespace(id="old",active_claim=False,submission_certainty="not_submitted",retry_started=False,retry_child_id=None,**kwargs)
    safe=row()
    unknown=row();unknown.submission_certainty="unknown"
    resolved=row();resolved.retry_started=True;resolved.retry_child_id="child"
    claimed=row();claimed.retry_started=True
    assert _history_blocks([unknown,safe])
    assert not _history_blocks([resolved,safe])
    assert _history_blocks([claimed,safe])
    assert not _history_blocks([claimed,safe],retry_of="old")


@pytest.mark.asyncio
async def test_partial_unique_admission_collision_real_mongo(app,monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from contextlib import asynccontextmanager
    from hunt.submit import orchestrator as flow
    from hunt.submit.models import Application
    from hunt.submit.platforms.base import SubmitResult
    job=await _make_job("u1","naukri","Acme","collision")
    packet=SimpleNamespace(id=job.id)
    original_find=Application.find
    arrived=0;both=asyncio.Event();calls=[]
    def find(*args,**kwargs):
        query=original_find(*args,**kwargs)
        async def to_list():
            nonlocal arrived
            rows=await query.to_list()
            arrived+=1
            if arrived<=2:
                if arrived==2: both.set()
                await asyncio.wait_for(both.wait(),15)
            return rows
        return SimpleNamespace(to_list=to_list)
    class Submitter:
        async def submit(self,**kwargs):
            calls.append(kwargs)
            return SubmitResult(status=SubmitStatus.READY_FOR_SUBMIT,platform="naukri")
    @asynccontextmanager
    async def session(*args): yield object()
    monkeypatch.setattr(Application,"find",find)
    monkeypatch.setattr(flow,"PlaywrightSession",session)
    monkeypatch.setattr(flow,"ensure_resume_pdf",AsyncMock())
    indexes=await Application.get_motor_collection().index_information()
    assert indexes["unique_active_application"]["unique"] is True
    assert indexes["unique_active_application"]["partialFilterExpression"]=={"active_claim":True}
    results=await asyncio.gather(*[flow._execute_packet(user_id="u1",job=job,artifact=packet,platform="naukri",submitter_cls=Submitter) for _ in range(2)])
    assert sum(result is not None for result in results)==1 and len(calls)==1
    indexes=await Application.get_motor_collection().index_information()
    assert indexes["unique_active_application"]["unique"] is True
    assert indexes["unique_active_application"]["partialFilterExpression"]=={"active_claim":True}

@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['trusted', 'empty', 'missing_ids', 'pdf_failure', 'cancel_tailor', 'wrong_artifact', 'changed_job'])
async def test_scheduled_preparation_without_db(monkeypatch, scenario):
    import asyncio
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.submit import orchestrator as flow
    identity = PydanticObjectId()
    job = SimpleNamespace(id=identity, user_id='owner', status='shortlisted', source='naukri',
        url='https://naukri.com/fixture', title='AI Engineer', company='Fixture', description='Python')
    artifact = SimpleNamespace(id=PydanticObjectId(), user_id='other' if scenario=='wrong_artifact' else 'owner', job_id=str(identity), critic_verdict=SimpleNamespace(verdict='pass', score=.9))
    calls = []
    class Query:
        def find(self, condition):
            assert condition == {'_id': {'$in': [] if scenario=='empty' else [identity]}}
            calls.append('admission_filter')
            return self
        def sort(self, *args): return self
        def limit(self, *args): return self
        async def to_list(self): return [] if scenario=='empty' else [job]
    async def get_job(identity):
        return None if scenario=='changed_job' else job
    fake_jobs = SimpleNamespace(user_id='user_id', status='status', rank_score=1, find=lambda *args: Query(), get=get_job)
    async def killed(*args): return False, ''
    async def blacklisted(*args): return False
    async def reviewed(*args): return False
    async def reserve(*args): return SimpleNamespace(allowed=True)
    async def release(*args): calls.append('release')
    async def tailor(**kwargs):
        calls.append('tailor')
        if scenario=='cancel_tailor': raise asyncio.CancelledError()
        return artifact
    async def pdf(value):
        assert value is artifact
        calls.append('pdf')
        if scenario=='pdf_failure': raise RuntimeError('fixture')
    async def record(**kwargs):
        assert kwargs['status']=='pending'
        assert kwargs['artifact'] is artifact
        calls.append('pending')
        return SimpleNamespace(id='review')
    async def forbidden(*args, **kwargs): raise AssertionError('Trusted phase/browser must not be called')
    async def emit(**kwargs): pass
    monkeypatch.setattr(flow, 'Job', fake_jobs)
    monkeypatch.setattr(flow, '_flagged_job_ids', AsyncMock(return_value=[]))
    monkeypatch.setattr(flow, 'is_killed', killed)
    monkeypatch.setattr(flow, 'is_active', lambda platform: (True,''))
    monkeypatch.setattr(flow, 'is_blacklisted', blacklisted)
    monkeypatch.setattr(flow, 'already_reviewed', reviewed)
    monkeypatch.setattr(flow.rate_limiter, 'check_and_reserve', reserve)
    monkeypatch.setattr(flow.rate_limiter, 'release', release)
    monkeypatch.setattr(flow, 'tailor_with_critic', tailor)
    monkeypatch.setattr(flow, 'ensure_resume_pdf', pdf)
    monkeypatch.setattr(flow, 'record_packet', record)
    monkeypatch.setattr(flow, 'platform_phase', forbidden)
    monkeypatch.setattr(flow, '_execute_packet', forbidden)
    monkeypatch.setattr(flow.event_bus, 'emit', emit)
    args = dict(user_id='owner', target_total_today=1, prepare_only=True)
    if scenario!='missing_ids': args['admitted_job_ids'] = [] if scenario=='empty' else [str(identity)]
    if scenario=='missing_ids':
        with pytest.raises(ValueError): await flow.run_daily_submits(**args)
        assert calls==[]
    elif scenario=='cancel_tailor':
        with pytest.raises(asyncio.CancelledError): await flow.run_daily_submits(**args)
        assert calls==['admission_filter','tailor','release']
    else:
        summary = await flow.run_daily_submits(**args)
        assert summary.submitted==summary.prepared==0
        assert summary.queued_for_review==int(scenario=='trusted')
        assert summary.failed==int(scenario in ('pdf_failure','wrong_artifact','changed_job'))
        if scenario=='trusted': assert calls==['admission_filter','tailor','release','pdf','pending']
        if scenario=='empty': assert calls==['admission_filter']
        if scenario in ('pdf_failure','wrong_artifact','changed_job'): assert 'pending' not in calls
        if scenario in ('wrong_artifact','changed_job'): assert 'pdf' not in calls


# --- level gate wired into the submit flow (no DB) --------------------------------------

def _level_job(title, description):
    from types import SimpleNamespace
    return SimpleNamespace(id="507f1f77bcf86cd799439011", user_id="u1", source="naukri",
                           url="https://www.naukri.com/job-listings-x", company="Acme", title=title,
                           description=description, years_required=None, seniority=None, role_family=None)


def _wire_level_flow(monkeypatch, job, existing=None):
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "level_gate_enabled", lambda: True)   # these tests pin the opt-in gate
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from hunt.submit import orchestrator as orch
    persisted = []
    async def persist(**kwargs):
        persisted.append(kwargs)
        return SimpleNamespace(**kwargs)
    monkeypatch.setattr(orch.Job, "get", AsyncMock(return_value=job))
    monkeypatch.setattr(orch, "_persist_skip", persist)
    monkeypatch.setattr(orch, "is_killed", AsyncMock(return_value=(False, None)))
    monkeypatch.setattr(orch, "is_active", lambda platform: (True, None))
    monkeypatch.setattr(orch, "is_blacklisted", AsyncMock(return_value=False))
    monkeypatch.setattr(orch, "PersonaRepo", lambda uid: SimpleNamespace(fetch=lambda: None), raising=False)
    reserve = AsyncMock(return_value=SimpleNamespace(allowed=False, reason="daily_cap_reached"))
    monkeypatch.setattr(orch.rate_limiter, "check_and_reserve", reserve)
    fake_application = SimpleNamespace(user_id="user_id", job_id="job_id", status="status",
                                       find_one=AsyncMock(return_value=existing))
    monkeypatch.setattr(orch, "Application", fake_application)
    return orch, persisted, reserve


@pytest.mark.asyncio
async def test_attempt_single_routes_architect_to_human_review_before_reservation(monkeypatch):
    job = _level_job("Enterprise AI Architect", "8-12 years of experience designing platforms.")
    orch, persisted, reserve = _wire_level_flow(monkeypatch, job)
    await orch.attempt_single(user_id="u1", job_id=job.id)
    assert persisted[0]["tier"] == SubmitTier.HUMAN_REVIEW
    assert persisted[0]["status"] == SubmitStatus.NEEDS_HUMAN_REVIEW
    assert persisted[0]["skip_reason"].startswith("level_mismatch")
    reserve.assert_not_called()          # no reservation, no tailoring, no submit


@pytest.mark.asyncio
async def test_attempt_single_on_level_job_proceeds_past_level_gate(monkeypatch):
    job = _level_job("Agentic AI Engineer", "3-5 years of experience with Python and LangGraph.")
    orch, persisted, reserve = _wire_level_flow(monkeypatch, job)
    await orch.attempt_single(user_id="u1", job_id=job.id)
    reserve.assert_awaited_once()        # got past the level gate to the rate limiter
    assert persisted[0]["status"] == SubmitStatus.RATE_LIMITED


@pytest.mark.asyncio
async def test_attempt_single_human_approved_packet_skips_level_gate(monkeypatch):
    job = _level_job("Enterprise AI Architect", "8-12 years of experience designing platforms.")
    orch, persisted, reserve = _wire_level_flow(monkeypatch, job)
    await orch.attempt_single(user_id="u1", job_id=job.id, review_id="507f1f77bcf86cd799439012")
    reserve.assert_awaited_once()        # a person already approved this exact packet


# --- round 3: level-flagged jobs do not consume slots or write duplicates (2026-10-04) -----

@pytest.mark.asyncio
async def test_attempt_single_returns_existing_needs_human_review_row_instead_of_duplicating(monkeypatch):
    from types import SimpleNamespace
    existing = SimpleNamespace(id="existing-row", status="needs_human_review")
    job = _level_job("Enterprise AI Architect", "8-12 years of experience designing platforms.")
    orch, persisted, reserve = _wire_level_flow(monkeypatch, job, existing=existing)
    result = await orch.attempt_single(user_id="u1", job_id=job.id)
    assert result is existing
    assert persisted == []                 # no second row
    reserve.assert_not_called()


@pytest.mark.asyncio
async def test_attempt_single_writes_row_when_none_exists(monkeypatch):
    job = _level_job("Enterprise AI Architect", "8-12 years of experience designing platforms.")
    orch, persisted, _ = _wire_level_flow(monkeypatch, job, existing=None)
    await orch.attempt_single(user_id="u1", job_id=job.id)
    assert len(persisted) == 1
    orch.Application.find_one.assert_awaited_once()


@pytest.mark.asyncio
async def test_daily_candidate_query_excludes_jobs_already_flagged_for_review(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from beanie import PydanticObjectId
    from hunt.submit import orchestrator as flow
    flagged_id = PydanticObjectId()
    conditions = []
    class Query:
        def find(self, condition):
            conditions.append(condition)
            return self
        def sort(self, *args): return self
        def limit(self, *args): return self
        async def to_list(self): return []
    fake_jobs = SimpleNamespace(user_id="user_id", status="status", rank_score=1, find=lambda *args: Query())
    monkeypatch.setattr(flow, "Job", fake_jobs)
    attempted_id = PydanticObjectId()
    monkeypatch.setattr(flow, "_flagged_job_ids", AsyncMock(return_value=[flagged_id]))
    # Jobs already attempted (held claim / possibly submitted) are excluded too, before any tailoring.
    monkeypatch.setattr(flow, "_attempted_job_ids", AsyncMock(return_value=[attempted_id]))
    monkeypatch.setattr(flow, "is_killed", AsyncMock(return_value=(False, "")))
    monkeypatch.setattr(flow.event_bus, "emit", AsyncMock())
    summary = await flow.run_daily_submits(user_id="u1", target_total_today=2)
    assert {"_id": {"$nin": [flagged_id, attempted_id]}} in conditions
    assert summary.candidates_considered == 0


@pytest.mark.asyncio
async def test_flagged_job_ids_reads_needs_human_review_rows(monkeypatch):
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.submit import orchestrator as flow
    ids = [PydanticObjectId(), PydanticObjectId()]
    rows = [SimpleNamespace(job_id=str(i)) for i in ids] + [SimpleNamespace(job_id="not-an-object-id")]
    seen = []
    class Query:
        async def to_list(self): return rows
    def find(*conds):
        seen.extend(conds)
        return Query()
    fake_app = SimpleNamespace(user_id="user_id", status="status", find=find)
    monkeypatch.setattr(flow, "Application", fake_app)
    out = await flow._flagged_job_ids("u1")
    assert out == ids and len(seen) == 2


@pytest.mark.asyncio
async def test_provider_quota_pauses_without_failing_jobs(app, stub_active_hours, stub_playwright_session, zero_delay, monkeypatch):
    await _make_job("u1", "naukri", "AlphaCo", "x1")
    await _make_job("u1", "naukri", "BetaCo", "x2")
    calls = []

    class ResourceExhausted(Exception):
        pass

    async def quota_tailor(*, user_id: str, job_id: str):
        calls.append(job_id)
        raise ResourceExhausted("429 quota")

    monkeypatch.setattr("hunt.submit.orchestrator.tailor_with_critic", quota_tailor)
    summary = await run_daily_submits(user_id="u1", target_total_today=5)
    assert len(calls) == 1 and summary.provider_limited     # stopped at the first quota error
    assert await Application.find(Application.user_id == "u1").to_list() == []   # both jobs stay queued


@pytest.mark.asyncio
async def test_tailor_bug_is_recorded_so_it_is_not_retried(app, stub_active_hours, stub_playwright_session, zero_delay, monkeypatch):
    await _make_job("u1", "naukri", "AlphaCo", "x1")

    async def broken_tailor(*, user_id: str, job_id: str):
        raise ValueError("bad model output")

    monkeypatch.setattr("hunt.submit.orchestrator.tailor_with_critic", broken_tailor)
    await run_daily_submits(user_id="u1", target_total_today=5)
    apps = await Application.find(Application.user_id == "u1").to_list()
    assert len(apps) == 1 and apps[0].status == "failed" and apps[0].skip_reason == "tailor_failed:ValueError"


@pytest.mark.asyncio
async def test_llm_limit_while_filling_form_leaves_job_queued(app, monkeypatch):
    """A screening-answer LLM call that hits quota or a bridge timeout comes before Submit: no
    failed row, no held claim, and the job can be tried again next cycle."""
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock
    from hunt.submit import orchestrator as flow
    from hunt.submit.models import Application
    from hunt.apply.models import TailoredArtifact, TailoredResume, CriticVerdict
    job = await _make_job("u1", "greenhouse", "Acme", "bridge")
    packet = TailoredArtifact(user_id="u1", job_id=str(job.id), resume=TailoredResume(
        full_name="Fixture", headline="AI", summary="Fixture", blocks=[]), cover_letter="Fixture",
        critic_verdict=CriticVerdict(verdict="pass", score=.9))
    await packet.insert()
    class LLMBridgeTimeout(Exception):
        pass
    class Submitter:
        async def submit(self, **kwargs):
            raise LLMBridgeTimeout("no session")
    @asynccontextmanager
    async def session(*args): yield object()
    monkeypatch.setattr(flow, "PlaywrightSession", session)
    monkeypatch.setattr(flow, "ensure_resume_pdf", AsyncMock())
    out = await flow._execute_packet(user_id="u1", job=job, artifact=packet, platform="greenhouse",
                                     submitter_cls=Submitter)
    assert out is None
    assert await Application.find({"user_id": "u1", "job_id": str(job.id)}).count() == 0



@pytest.mark.asyncio
async def test_job_already_in_the_ledger_is_skipped(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch, tmp_path):
    from hunt.config import get_settings
    ledger = tmp_path / "ledger.csv"
    ledger.write_text("date,contact,company,role,channel,direction,message_summary,status,next_followup,notes\n"
                      "2026-11-05,,Acme Ledger,GenAI Engineer,greenhouse,outbound,,submitted,,\n", encoding="utf-8")
    monkeypatch.setenv("OUTREACH_LEDGER_PATH", str(ledger))
    get_settings.cache_clear()  # type: ignore[attr-defined]
    await _make_job("u1", "naukri", "Acme Ledger", "led1")
    monkeypatch.setitem(
        __import__("hunt.submit.orchestrator", fromlist=["SUBMITTER_REGISTRY"]).SUBMITTER_REGISTRY,
        "naukri", _patch_submitter("naukri", status=SubmitStatus.SUBMITTED))
    try:
        summary = await run_daily_submits(user_id="u1", target_total_today=5)
    finally:
        get_settings.cache_clear()  # type: ignore[attr-defined]
    assert summary.total_completed == 0
    assert summary.skipped_duplicate == 1
    apps = await Application.find(Application.user_id == "u1").to_list()
    assert [(a.status, a.skip_reason) for a in apps] == [(SubmitStatus.DUPLICATE.value, "already_applied_ledger")]



@pytest.mark.asyncio
async def test_attempt_single_skips_a_job_in_the_ledger_even_when_approved(
    review_first, form_fill_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch, tmp_path
):
    from hunt.config import get_settings
    from hunt.submit.models import ResumePacketReview
    from hunt.submit.orchestrator import attempt_single

    ledger = tmp_path / "ledger.csv"
    ledger.write_text("date,contact,company,role,channel,direction,message_summary,status,next_followup,notes\n"
                      "2026-11-05,,Acme Ledger,GenAI Engineer,greenhouse,outbound,,submitted,,\n", encoding="utf-8")
    monkeypatch.setenv("OUTREACH_LEDGER_PATH", str(ledger))
    get_settings.cache_clear()  # type: ignore[attr-defined]
    job = await _make_job("u1", "naukri", "Acme Ledger", "led2")
    artifact = await _make_tailored_artifact("u1", str(job.id))
    review = ResumePacketReview(
        user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), platform="naukri",
        company="Acme Ledger", title="GenAI Engineer", status="approved",
    )
    await review.insert()
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.READY_FOR_SUBMIT)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)
    try:
        app_doc = await attempt_single(
            user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id), review_id=str(review.id))
    finally:
        get_settings.cache_clear()  # type: ignore[attr-defined]
    submitter_cls.assert_not_called()
    assert (app_doc.status, app_doc.skip_reason) == (SubmitStatus.DUPLICATE.value, "already_applied_ledger")


@pytest.mark.asyncio
async def test_ledger_duplicate_is_recorded_once_across_runs(app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch, tmp_path):
    from hunt.config import get_settings
    ledger = tmp_path / "ledger.csv"
    ledger.write_text("date,contact,company,role,channel,direction,message_summary,status,next_followup,notes\n"
                      "2026-11-05,,Acme Ledger,GenAI Engineer,greenhouse,outbound,,submitted,,\n", encoding="utf-8")
    monkeypatch.setenv("OUTREACH_LEDGER_PATH", str(ledger))
    get_settings.cache_clear()  # type: ignore[attr-defined]
    await _make_job("u1", "naukri", "Acme Ledger", "led3")
    monkeypatch.setitem(_registry(), "naukri", _patch_submitter("naukri", status=SubmitStatus.SUBMITTED))
    try:
        await run_daily_submits(user_id="u1", target_total_today=5)
        await run_daily_submits(user_id="u1", target_total_today=5)
    finally:
        get_settings.cache_clear()  # type: ignore[attr-defined]
    assert len(await Application.find(Application.user_id == "u1").to_list()) == 1


# ---------------------------------------------------------------------------
# Job applications are exempt from the approval ramp when SUBMIT_MODE=auto_submit
# (CLAUDE.md "Minimal human dependency", 2026-11-02)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_submit_critic_pass_submits_without_pending_packet(
    review_first, auto_submit_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview

    await _make_job("u1", "naukri", "Acme", "a1")
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.SUBMITTED)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    summary = await run_daily_submits(user_id="u1", target_total_today=5)

    assert summary.queued_for_review == 0
    assert summary.submitted == 1
    submitter_cls.assert_called()
    assert await ResumePacketReview.find(ResumePacketReview.status == "pending").count() == 0
    assert await ResumePacketReview.find(ResumePacketReview.status == "auto").count() == 1


@pytest.mark.asyncio
async def test_form_fill_only_still_records_pending_packet(
    review_first, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.models import ResumePacketReview

    await _make_job("u1", "naukri", "Acme", "f1")
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.SUBMITTED)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    summary = await run_daily_submits(user_id="u1", target_total_today=5)

    assert summary.queued_for_review == 1
    assert summary.submitted == 0
    submitter_cls.assert_not_called()
    assert await ResumePacketReview.find(ResumePacketReview.status == "pending").count() == 1


@pytest.mark.asyncio
async def test_platform_phase_auto_submit_mode(review_first, auto_submit_mode, monkeypatch, app):
    from hunt.config import get_settings
    from hunt.submit.review import platform_phase

    # Non-hosted platforms: SUBMIT_MODE alone decides
    assert await platform_phase("u1", "naukri") == "trusted_auto"
    # Hosted ATS also needs ATS_AUTO_SUBMIT
    for ats in ("greenhouse", "lever", "ashby", "workday"):
        assert await platform_phase("u1", ats) == "review_first"
    monkeypatch.setenv("ATS_AUTO_SUBMIT", "true")
    get_settings.cache_clear()  # type: ignore[attr-defined]
    for ats in ("greenhouse", "lever", "ashby", "workday"):
        assert await platform_phase("u1", ats) == "trusted_auto"


@pytest.mark.asyncio
async def test_platform_phase_form_fill_only_ignores_ats_flag(review_first, monkeypatch, app):
    from hunt.config import get_settings
    from hunt.submit.review import platform_phase

    monkeypatch.setenv("ATS_AUTO_SUBMIT", "true")
    get_settings.cache_clear()  # type: ignore[attr-defined]
    assert await platform_phase("u1", "greenhouse") == "review_first"
    assert await platform_phase("u1", "naukri") == "review_first"


@pytest.mark.asyncio
async def test_requeue_blocked_by_critic_makes_job_eligible_again(app):
    from datetime import datetime, timedelta, timezone

    from hunt.submit.orchestrator import _attempted_job_ids, requeue_blocked_by_critic

    since = datetime.now(timezone.utc) - timedelta(hours=1)
    blocked = await _make_job("u1", "naukri", "Blocked Co", "b1")
    other_status = await _make_job("u1", "naukri", "Failed Co", "b2")
    other_user = await _make_job("u2", "naukri", "Other User Co", "b3")
    old = await _make_job("u1", "naukri", "Old Co", "b4")

    def _row(user, job, status, when=None, certainty="not_submitted"):
        kw = {"attempted_at": when} if when else {}
        return Application(user_id=user, job_id=str(job.id), tier="skip", status=status,
                           platform="naukri", skip_reason="critic_block", submission_certainty=certainty, **kw)

    await _row("u1", blocked, "blocked_by_critic").insert()
    await _row("u1", other_status, "failed").insert()
    await _row("u2", other_user, "blocked_by_critic").insert()
    await _row("u1", old, "blocked_by_critic", when=since - timedelta(days=3)).insert()

    assert str(blocked.id) in {str(i) for i in await _attempted_job_ids("u1")}

    assert await requeue_blocked_by_critic("u1", since) == 1

    attempted = {str(i) for i in await _attempted_job_ids("u1")}
    assert str(blocked.id) not in attempted          # eligible again
    assert str(other_status.id) in attempted         # untouched
    assert str(old.id) in attempted                  # before `since`: untouched
    assert str(other_user.id) in {str(i) for i in await _attempted_job_ids("u2")}  # other user untouched
    # History is preserved (status change, not a delete)
    row = await Application.find_one(Application.job_id == str(blocked.id))
    assert row is not None and row.status == "requeued" and "critic_block" in (row.skip_reason or "")
    # Idempotent
    assert await requeue_blocked_by_critic("u1", since) == 0


# ---------------------------------------------------------------------------
# flags_for_human: a pass the critic flagged for a person is never auto-submitted
# (same rule as apply/orchestrator.py), on both the daily cycle and attempt_single
# ---------------------------------------------------------------------------


async def _flagged_artifact(user_id: str, job_id: str, flags: list[str]) -> TailoredArtifact:
    artifact = await _make_tailored_artifact(user_id, job_id)
    artifact.critic_verdict = CriticVerdict(verdict="pass", score=0.95, issues=[], flags_for_human=flags)
    await artifact.save()
    return artifact


@pytest.mark.asyncio
async def test_auto_submit_cycle_does_not_submit_pass_flagged_for_human(
    review_first, auto_submit_mode, app, stub_active_hours, stub_playwright_session, zero_delay, monkeypatch
):
    job = await _make_job("u1", "naukri", "Flagged Co", "fl1")

    async def fake_tailor(*, user_id: str, job_id: str):
        return await _flagged_artifact(user_id, job_id, ["JD asks 10+ years", "second"])

    monkeypatch.setattr("hunt.submit.orchestrator.tailor_with_critic", fake_tailor)
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.SUBMITTED)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    summary = await run_daily_submits(user_id="u1", target_total_today=5)

    assert summary.submitted == 0
    submitter_cls.assert_not_called()
    row = await Application.find_one(Application.job_id == str(job.id))
    assert row is not None
    assert row.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value
    assert row.tier == SubmitTier.HUMAN_REVIEW.value
    assert row.skip_reason == "critic_flags_for_human:JD asks 10+ years"
    assert row.submission_certainty == "not_submitted"


@pytest.mark.asyncio
async def test_attempt_single_does_not_submit_pass_flagged_for_human(
    review_first, auto_submit_mode, app, stub_active_hours, stub_playwright_session, zero_delay, monkeypatch
):
    from hunt.submit.orchestrator import attempt_single

    job = await _make_job("u1", "naukri", "Flagged Co", "fl2")
    artifact = await _flagged_artifact("u1", str(job.id), ["JD asks 10+ years"])
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.SUBMITTED)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    result = await attempt_single(user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id))

    submitter_cls.assert_not_called()
    assert result is not None
    assert result.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value
    assert result.skip_reason == "critic_flags_for_human:JD asks 10+ years"


@pytest.mark.asyncio
async def test_attempt_single_submits_pass_without_flags(
    review_first, auto_submit_mode, app, stub_active_hours, stub_playwright_session, zero_delay, stub_tailor, monkeypatch
):
    from hunt.submit.orchestrator import attempt_single

    job = await _make_job("u1", "naukri", "Clean Co", "fl3")
    artifact = await _make_tailored_artifact("u1", str(job.id))
    submitter_cls = _patch_submitter("naukri", status=SubmitStatus.SUBMITTED)
    monkeypatch.setitem(_registry(), "naukri", submitter_cls)

    result = await attempt_single(user_id="u1", job_id=str(job.id), artifact_id=str(artifact.id))

    submitter_cls.assert_called()
    assert result is not None and result.status == SubmitStatus.SUBMITTED
