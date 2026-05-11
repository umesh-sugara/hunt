import os

import pytest
from freezegun import freeze_time

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.submit.safety.rate_limiter import (
    DAILY_CAPS,
    check_and_reserve,
    current_state,
    release,
    today_iso,
)


@pytest.mark.asyncio
async def test_first_reservation_allowed(app):
    r = await check_and_reserve("u1", "naukri")
    assert r.allowed is True
    assert r.platform == "naukri"
    assert r.count_after == 1
    assert r.cap == 25


@pytest.mark.asyncio
async def test_reservations_increment_until_cap(app):
    cap = DAILY_CAPS["wellfound"]  # 10
    for i in range(cap):
        r = await check_and_reserve("u1", "wellfound")
        assert r.allowed is True
        assert r.count_after == i + 1

    # Cap+1 → denied with reason
    denied = await check_and_reserve("u1", "wellfound")
    assert denied.allowed is False
    assert denied.reason == "daily_cap_reached"
    assert denied.count_after == cap  # not over


@pytest.mark.asyncio
async def test_unknown_platform_denied(app):
    r = await check_and_reserve("u1", "made_up_platform")
    assert r.allowed is False
    assert r.reason == "unknown_platform"


@pytest.mark.asyncio
async def test_users_isolated(app):
    await check_and_reserve("alice", "indeed")
    await check_and_reserve("alice", "indeed")
    bob_first = await check_and_reserve("bob", "indeed")
    assert bob_first.allowed is True
    assert bob_first.count_after == 1


@pytest.mark.asyncio
async def test_counter_resets_at_midnight_utc(app):
    with freeze_time("2026-05-11 23:59:00"):
        for _ in range(DAILY_CAPS["foundit"]):
            await check_and_reserve("u1", "foundit")
        capped = await check_and_reserve("u1", "foundit")
        assert capped.allowed is False

    with freeze_time("2026-05-12 00:00:01"):
        fresh = await check_and_reserve("u1", "foundit")
        assert fresh.allowed is True
        assert fresh.count_after == 1


@pytest.mark.asyncio
async def test_release_decrements(app):
    r1 = await check_and_reserve("u1", "naukri")
    assert r1.count_after == 1
    await release(r1)
    # Next reservation should be 1 again (slot freed)
    r2 = await check_and_reserve("u1", "naukri")
    assert r2.count_after == 1


@pytest.mark.asyncio
async def test_release_on_denied_is_noop(app):
    # Saturate cap
    cap = DAILY_CAPS["wellfound"]
    for _ in range(cap):
        await check_and_reserve("u1", "wellfound")
    denied = await check_and_reserve("u1", "wellfound")
    assert denied.allowed is False
    # Release should not under-decrement
    await release(denied)
    state = {row["platform"]: row["used"] for row in await current_state("u1")}
    assert state["wellfound"] == cap


@pytest.mark.asyncio
async def test_today_iso_format(app):
    with freeze_time("2026-05-11 12:00:00"):
        assert today_iso() == "2026-05-11"


@pytest.mark.asyncio
async def test_current_state_returns_all_platforms(app):
    await check_and_reserve("u1", "naukri")
    await check_and_reserve("u1", "naukri")
    await check_and_reserve("u1", "indeed")

    state = {row["platform"]: row["used"] for row in await current_state("u1")}
    assert state["naukri"] == 2
    assert state["indeed"] == 1
    # Untouched platforms are reported as 0
    assert state["wellfound"] == 0
    assert state["foundit"] == 0
    assert state["linkedin_easy_apply"] == 0
