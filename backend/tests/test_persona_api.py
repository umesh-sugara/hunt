import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest


@pytest.mark.asyncio
async def test_get_persona_requires_auth(client):
    r = await client.get("/persona")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_ingest_linkedin_persists(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    await client.post("/auth/signup", json={"email": "p@b.co", "password": "hunter2!"})
    raw = json.loads(Path("tests/fixtures/sample_linkedin.json").read_text())
    r = await client.post("/persona/ingest/linkedin", json={"raw": raw})
    assert r.status_code == 201
    body = r.json()
    assert body["full_name"] == "Alice Example"
    assert {s["name"] for s in body["skills"]} == {"Python", "Rust"}


@pytest.mark.asyncio
async def test_ingest_resume_text_persists(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    fake_llm = {
        "full_name": "Bob",
        "headline": None,
        "location": None,
        "summary": None,
        "skills": [{"name": "Python"}],
        "experiences": [],
        "projects": [],
        "educations": [],
        "extracurriculars": [],
        "certifications": [],
    }

    await client.post("/auth/signup", json={"email": "rt@b.co", "password": "hunter2!"})
    with patch("hunt.ingest.resume.extract_json", new=AsyncMock(return_value=fake_llm)):
        files = {"file": ("resume.txt", b"Bob\nSkills: Python", "text/plain")}
        r = await client.post("/persona/ingest/resume", files=files)
    assert r.status_code == 201
    assert r.json()["full_name"] == "Bob"
