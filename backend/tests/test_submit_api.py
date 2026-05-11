"""Submit API E2E tests."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")


@asynccontextmanager
async def _mock_playwright_session(*_a, **_k):
    yield MagicMock()


@pytest.mark.asyncio
async def test_run_requires_auth(client):
    r = await client.post("/submit/run", json={"target_total_today": 5})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_kill_switch_get_and_set(client):
    await client.post("/auth/signup", json={"email": "s@b.co", "password": "hunter2!"})

    r1 = await client.get("/submit/kill-switch")
    assert r1.status_code == 200
    assert r1.json()["enabled"] is False

    r2 = await client.post("/submit/kill-switch", json={"enabled": True, "reason": "pausing"})
    assert r2.status_code == 200
    assert r2.json()["enabled"] is True
    assert r2.json()["reason"] == "pausing"

    r3 = await client.get("/submit/kill-switch")
    assert r3.json()["enabled"] is True


@pytest.mark.asyncio
async def test_run_with_kill_switch_returns_empty_summary(client, monkeypatch):
    await client.post("/auth/signup", json={"email": "k@b.co", "password": "hunter2!"})
    await client.post("/submit/kill-switch", json={"enabled": True, "reason": "x"})

    r = await client.post("/submit/run", json={"target_total_today": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["submitted"] == 0


@pytest.mark.asyncio
async def test_rate_limits_endpoint_lists_all_platforms(client):
    await client.post("/auth/signup", json={"email": "r@b.co", "password": "hunter2!"})

    r = await client.get("/submit/rate-limits")
    assert r.status_code == 200
    body = r.json()
    platforms = {row["platform"] for row in body}
    assert platforms == {"naukri", "indeed", "wellfound", "foundit", "linkedin_easy_apply"}
    for row in body:
        assert row["used"] == 0
        assert row["cap"] > 0


@pytest.mark.asyncio
async def test_blacklist_global_visible_after_signup(client):
    await client.post("/auth/signup", json={"email": "bl@b.co", "password": "hunter2!"})

    r = await client.get("/submit/blacklist")
    assert r.status_code == 200
    entries = r.json()
    # Global seed is inserted on app startup
    names = {e["company_name_display"].lower() for e in entries}
    assert "anthropic" in names
    assert "openai" in names
    # All globals are flagged
    for e in entries:
        assert isinstance(e["is_global"], bool)


@pytest.mark.asyncio
async def test_blacklist_add_per_user(client):
    await client.post("/auth/signup", json={"email": "a1@b.co", "password": "hunter2!"})

    r = await client.post("/submit/blacklist", json={"company_name": "Sketchy Corp"})
    assert r.status_code == 201
    body = r.json()
    assert body["company_name_display"] == "Sketchy Corp"
    assert body["is_global"] is False

    # Idempotent — second add returns same entry
    r2 = await client.post("/submit/blacklist", json={"company_name": "Sketchy Corp"})
    assert r2.status_code == 201
    assert r2.json()["id"] == body["id"]


@pytest.mark.asyncio
async def test_blacklist_delete_user_entry(client):
    await client.post("/auth/signup", json={"email": "d@b.co", "password": "hunter2!"})
    add = await client.post("/submit/blacklist", json={"company_name": "Bad Co"})
    entry_id = add.json()["id"]

    r = await client.delete(f"/submit/blacklist/{entry_id}")
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_blacklist_cannot_delete_global(client):
    await client.post("/auth/signup", json={"email": "g@b.co", "password": "hunter2!"})

    bl_list = await client.get("/submit/blacklist")
    globals_ = [e for e in bl_list.json() if e["is_global"]]
    assert globals_
    target_id = globals_[0]["id"]

    r = await client.delete(f"/submit/blacklist/{target_id}")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_applications_listing(client, monkeypatch):
    await client.post("/auth/signup", json={"email": "ap@b.co", "password": "hunter2!"})

    # Listing with no apps yet
    r = await client.get("/submit/applications")
    assert r.status_code == 200
    assert r.json() == []
