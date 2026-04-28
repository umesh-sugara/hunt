import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest


@pytest.mark.asyncio
async def test_list_jobs_requires_auth(client):
    r = await client.get("/jobs")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_hunt_with_remotive_persists_and_lists(client, monkeypatch, tmp_path):
    # Isolate persona and reset settings
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    fixture = json.loads(Path("tests/fixtures/sample_remotive.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)

    await client.post("/auth/signup", json={"email": "h@b.co", "password": "hunter2!"})

    # Patch RemotiveSource to use MockTransport, and stub legitimacy
    fake_legit = {"score": 0.9, "reasons": ["ok"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake_legit), \
         patch("hunt.jobs.router.RemotiveSource", lambda *a, **k: __import__(
             "hunt.jobs.sources.remotive", fromlist=["RemotiveSource"]
         ).RemotiveSource(transport=transport)):
        r = await client.post("/jobs/hunt", json={"query": "python", "use_remotive": True})
    assert r.status_code == 201
    body = r.json()
    assert len(body) == 2
    assert all("rank_score" in j for j in body)

    r2 = await client.get("/jobs")
    assert r2.status_code == 200
    assert len(r2.json()) == 2
