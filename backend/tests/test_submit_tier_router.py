import os

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.apply.models import CriticVerdict
from hunt.jobs.models import Job
from hunt.submit.models import SubmitTier
from hunt.submit.safety.blacklist import seed_global_blacklist
from hunt.submit.tier_router import route


def _job(source: str = "naukri", company: str = "Acme Test") -> Job:
    return Job(
        user_id="u1",
        source=source,
        external_id="x1",
        title="Backend Engineer",
        company=company,
        url="https://example.test/jobs/1",
        description="...",
        legitimacy_score=0.95,
        legitimacy_reasons=[],
        match_score=0.85,
        rank_score=0.9,
    )


def _verdict(verdict: str = "pass", score: float = 0.92) -> CriticVerdict:
    return CriticVerdict(verdict=verdict, score=score, issues=[])


@pytest.mark.asyncio
async def test_critic_block_routes_to_skip(app):
    d = await route(user_id="u1", job=_job(), critic_verdict=_verdict("block", 0.2))
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "critic_block"


@pytest.mark.asyncio
async def test_critic_revise_routes_to_skip(app):
    d = await route(user_id="u1", job=_job(), critic_verdict=_verdict("revise", 0.6))
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "critic_revise"


@pytest.mark.asyncio
async def test_critic_low_score_blocks_even_on_pass(app):
    # CriticVerdict now downgrades pass+low score to revise on construction; model_construct bypasses
    # that so the router's own score defence stays covered.
    low = CriticVerdict.model_construct(verdict="pass", score=0.79, issues=[], flags_for_human=[])
    d = await route(user_id="u1", job=_job(), critic_verdict=low)
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "critic_score_below_submit_gate"


@pytest.mark.asyncio
async def test_t1_platform_with_clean_critic_routes_t1(app):
    d = await route(user_id="u1", job=_job(source="naukri"), critic_verdict=_verdict())
    assert d.tier == SubmitTier.T1_AUTO
    assert d.platform == "naukri"
    assert d.reason == ""


@pytest.mark.asyncio
async def test_linkedin_aliases_route_t1(app):
    for src in ("linkedin", "linkedin_easy_apply"):
        d = await route(user_id="u1", job=_job(source=src), critic_verdict=_verdict())
        assert d.tier == SubmitTier.T1_AUTO, src


@pytest.mark.asyncio
async def test_blacklisted_company_routes_to_skip_pending_t3(app):
    await seed_global_blacklist()
    d = await route(
        user_id="u1",
        job=_job(source="naukri", company="Anthropic"),
        critic_verdict=_verdict(),
    )
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "blacklisted_pending_t3"


@pytest.mark.asyncio
async def test_t2_platform_skipped_pending_sp13(app):
    d = await route(
        user_id="u1", job=_job(source="workday"), critic_verdict=_verdict()
    )
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "ats_destination_mismatch"


@pytest.mark.asyncio
async def test_unknown_platform_skipped_no_submitter(app):
    d = await route(
        user_id="u1", job=_job(source="remotive"), critic_verdict=_verdict()
    )
    assert d.tier == SubmitTier.SKIP
    assert d.reason == "no_submitter"


@pytest.mark.asyncio
async def test_critic_gate_runs_before_blacklist(app):
    """If critic blocks, we should not even check blacklist (clearer telemetry)."""
    await seed_global_blacklist()
    d = await route(
        user_id="u1",
        job=_job(source="naukri", company="Anthropic"),
        critic_verdict=_verdict("block", 0.2),
    )
    assert d.reason == "critic_block"


@pytest.mark.parametrize("source,url,expected", [
    ("url", "https://www.linkedin.com/jobs/view/1", "linkedin_easy_apply"),
    ("remotive", "https://in.indeed.com/viewjob?id=1#apply", "indeed"),
    ("url", "https://NAUKRI.COM:443/job", "naukri"),
    ("url", "https://wellfound.com/job", "wellfound"),
    ("url", "https://www.foundit.in/job", "foundit"),
    (" LinkedIn ", "https://example.test/job", "linkedin_easy_apply"),
    ("remotive", "https://company.test/careers", None),
    ("url", "https://linkedin.com.evil.test/job", None),
    ("url", "https://evil-linkedin.com/job", None),
    ("url", "https://linkedin.com@evil.test/job", None),
    ("url", "https://evil.test/?next=https://linkedin.com", None),
    ("linkedin", "javascript:alert(1)", None),
    ("linkedin", "file:///tmp/job", None),
    ("linkedin", "/jobs/1", None),
    ("linkedin", "https:///job", None),
    ("linkedin", "https://[invalid/job", None),
    ("linkedin", "https://linkedin.com:bad/job", None),
    ("linkedin", "https://user:pass@linkedin.com/job", None),
    ("linkedin", "https://linkedin.com/\njob", None),
    ("url", "", None),
])
def test_destination_resolution_preserves_source(source, url, expected):
    from hunt.submit.orchestrator import resolve_submit_platform
    original = source
    assert resolve_submit_platform(source, url) == expected
    assert source == original


@pytest.mark.asyncio
@pytest.mark.parametrize('source,url,expected',[
 ('remotive','https://job-boards.greenhouse.io/acme/jobs/42',SubmitTier.T2_FORM),
 ('lever','https://jobs.lever.co/acme/role',SubmitTier.T2_FORM),
 ('ashby','https://jobs.ashbyhq.com/acme/role',SubmitTier.T2_FORM),
 ('ashby','https://jobs.lever.co/acme/role',SubmitTier.SKIP),
 ('lever','https://jobs.lever.co.evil.test/acme/role',SubmitTier.SKIP),
 ('workday','https://acme.myworkdayjobs.com/role',SubmitTier.SKIP),
 ('remotive','https://acme.wd5.myworkdayjobs.com/Careers/job/India/AI_JR12345',SubmitTier.T2_FORM),
 ('workday','https://acme.wd5.myworkdayjobs.com.evil.test/Careers/job/India/AI_JR12345',SubmitTier.SKIP),
])
async def test_hosted_t2_routing_without_db(monkeypatch,source,url,expected):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router,'is_blacklisted',AsyncMock(return_value=False))
    job=SimpleNamespace(source=source,url=url,company='Fixture')
    result=await route(user_id='owner',job=job,critic_verdict=_verdict())
    assert result.tier==expected


# --- level_mismatch gate (no DB) --------------------------------------------------

@pytest.fixture
def level_gate_on(monkeypatch):
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "level_gate_enabled", lambda: True)


@pytest.mark.asyncio
async def test_level_gate_is_off_by_default_so_above_level_jobs_auto_route(monkeypatch):
    """Umesh 2026-11-06: no hard no; level only lowers rank (jobs.orchestrator._rank_score)."""
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "is_blacklisted", AsyncMock(return_value=False))
    d = await route(user_id="owner", job=_lvl_job("Staff Machine Learning Engineer", "10+ years."),
                    critic_verdict=_verdict(), persona_years=4.0)
    assert d.tier == SubmitTier.T1_AUTO


def _lvl_job(title, description, source="naukri"):
    from types import SimpleNamespace
    return SimpleNamespace(source=source, url="https://example.test/j", company="Fixture",
                           title=title, description=description)


@pytest.mark.asyncio
@pytest.mark.parametrize("title,description", [
    ("Enterprise AI Architect", "8-12 years of experience designing platforms."),
    ("AI Engineer", "7+ years of experience with Python."),
    ("Staff Machine Learning Engineer", "Lead ML platform."),
    ("Principal Engineer, GenAI", "Own the technical strategy."),
    ("Applied Scientist", "Train models."),
    ("Software Engineer Level 4", "Build services."),
    ("Pre-Sales Solutions Engineer", "5+ years pre-sales experience, customer demos."),
])
async def test_level_mismatch_routes_to_human_review_not_skip(level_gate_on, monkeypatch, title, description):
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "is_blacklisted", AsyncMock(return_value=False))
    d = await route(user_id="owner", job=_lvl_job(title, description), critic_verdict=_verdict(),
                    persona_years=4.0)
    assert d.tier == SubmitTier.HUMAN_REVIEW
    assert d.reason.startswith("level_mismatch")
    assert "4.0" in d.reason   # persona years shown for the human


@pytest.mark.asyncio
async def test_on_level_ai_engineer_is_not_level_gated(monkeypatch):
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "is_blacklisted", AsyncMock(return_value=False))
    d = await route(user_id="owner",
                    job=_lvl_job("Agentic AI Engineer", "3-5 years of experience with Python and LangGraph."),
                    critic_verdict=_verdict(), persona_years=4.0)
    assert d.tier == SubmitTier.T1_AUTO


@pytest.mark.asyncio
async def test_stored_job_level_fields_are_preferred(level_gate_on, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "is_blacklisted", AsyncMock(return_value=False))
    job = SimpleNamespace(source="naukri", url="https://example.test/j", company="F", title="Engineer",
                          description="...", years_required=9, seniority="senior", role_family="backend_ai")
    d = await route(user_id="owner", job=job, critic_verdict=_verdict())
    assert d.tier == SubmitTier.HUMAN_REVIEW and d.reason.startswith("level_mismatch")


@pytest.mark.asyncio
async def test_critic_gates_still_run_before_level_gate(monkeypatch):
    from unittest.mock import AsyncMock
    from hunt.submit import tier_router
    monkeypatch.setattr(tier_router, "is_blacklisted", AsyncMock(return_value=False))
    d = await route(user_id="owner", job=_lvl_job("AI Architect", "10+ years"),
                    critic_verdict=_verdict("block", 0.2))
    assert d.reason == "critic_block"
