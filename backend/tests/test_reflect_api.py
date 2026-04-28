import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_reflections_require_auth(client):
    r = await client.get("/reflections/stats")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_stats_returns_zero_for_new_user(client):
    await client.post("/auth/signup", json={"email": "r@b.co", "password": "hunter2!"})
    r = await client.get("/reflections/stats")
    assert r.status_code == 200
    assert r.json()["total_jobs"] == 0


@pytest.mark.asyncio
async def test_digest_with_jobs(client):
    await client.post("/auth/signup", json={"email": "rd@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    for i in range(3):
        await Job(
            user_id=user_id, source="remotive", external_id=f"r{i}",
            title=f"Eng {i}", company=f"Co{i}", url=f"https://x.co/{i}",
            description="…", legitimacy_score=0.9, legitimacy_reasons=["ok"],
            match_score=0.8, rank_score=0.85,
            status=["interview", "rejected", "shortlisted"][i],
        ).insert()

    fake_digest = {
        "headline": "You have 1 interview from 2 applications.",
        "insights": ["Remote roles are converting better than onsite."],
        "next_focus": "Tailor 3 more applications this week."
    }

    with patch("hunt.reflect.digest.extract_json", new=AsyncMock(return_value=fake_digest)):
        r = await client.get("/reflections/digest")

    assert r.status_code == 200
    body = r.json()
    assert body["headline"] == "You have 1 interview from 2 applications."
    assert body["stats"]["total_jobs"] == 3
    assert body["threshold_suggestion"]["match_threshold"] >= 0.5
