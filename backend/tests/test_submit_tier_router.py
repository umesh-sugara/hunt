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
    d = await route(user_id="u1", job=_job(), critic_verdict=_verdict("pass", 0.79))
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
    assert d.reason == "t2_pending"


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
