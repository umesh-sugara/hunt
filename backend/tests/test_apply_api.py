import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")


@pytest.mark.asyncio
async def test_tailor_requires_auth(client):
    r = await client.post("/apply/somejobid/tailor")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_tailor_full_flow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    # Sign up + create persona
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    await client.post("/persona/ingest/linkedin", json={"raw": {
        "profile": {"firstName": "Alice", "lastName": "Test", "headline": "Engineer"},
        "skills": ["Python"],
    }})

    # Insert a fake Job manually
    from hunt.jobs.models import Job
    me = (await client.get("/auth/me")).json()
    job = Job(
        user_id=me["id"],
        source="manual", external_id="x1",
        title="Backend Engineer", company="Foo", url="https://foo.co/jobs/1",
        description="Looking for a Python engineer.",
        legitimacy_score=0.9, legitimacy_reasons=["clear"],
        match_score=0.8, rank_score=0.85,
    )
    await job.insert()

    fake_tailor = {
        "resume": {
            "full_name": "Alice Test",
            "headline": "Engineer",
            "contact_line": "a@b.co",
            "summary": "Python backend engineer.",
            "blocks": [{"heading": "Skills", "bullets": ["Python"]}],
        },
        "cover_letter": "Dear hiring manager, I am applying to Foo for the Backend role.",
    }
    fake_critic = {"verdict": "pass", "score": 0.92, "issues": []}

    with patch("hunt.apply.tailor.extract_json", new=AsyncMock(return_value=fake_tailor)), \
         patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake_critic)):
        r = await client.post(f"/apply/{job.id}/tailor")

    assert r.status_code == 201
    body = r.json()
    assert body["resume"]["full_name"] == "Alice Test"
    assert body["critic_verdict"]["verdict"] == "pass"
    assert body["pdf_url"] == f"/apply/{job.id}/resume.pdf"

    # Confirm PDF can be downloaded
    r2 = await client.get(f"/apply/{job.id}/resume.pdf")
    assert r2.status_code == 200
    assert r2.headers["content-type"] == "application/pdf"
    assert r2.content[:4] == b"%PDF"
