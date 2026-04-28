import os
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")
os.environ.setdefault("GOOGLE_CLIENT_ID", "fake")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "fake")


@pytest.mark.asyncio
async def test_email_status_requires_auth(client):
    r = await client.get("/email/status")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_email_status_unconnected(client):
    await client.post("/auth/signup", json={"email": "e@b.co", "password": "hunter2!"})
    r = await client.get("/email/status")
    assert r.status_code == 200
    assert r.json()["connected"] is False


@pytest.mark.asyncio
async def test_sync_classifies_invite_creates_interview(client, monkeypatch):
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]

    await client.post("/auth/signup", json={"email": "sync@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    # Pre-create a Job for matching
    from hunt.jobs.models import Job
    job = Job(
        user_id=user_id, source="manual", external_id="x1",
        title="Backend Engineer", company="Acme Corp", url="https://acme.com",
        description="...", legitimacy_score=0.9, legitimacy_reasons=["ok"],
        match_score=0.8, rank_score=0.85,
    )
    await job.insert()

    # Pre-create an EmailAccount so sync proceeds
    from hunt.email.models import EmailAccount
    await EmailAccount(
        user_id=user_id,
        email="user@example.com",
        access_token="fake-token",
        refresh_token="fake-refresh",
        token_expiry=datetime.now(timezone.utc),
    ).insert()

    # Mock Gmail fetch + classification
    from hunt.email.gmail_client import FetchedMail
    fake_mail = FetchedMail(
        provider_message_id="m-1",
        thread_id="t-1",
        from_addr="recruiter@acme.com",
        subject="Interview at Acme - Round 1",
        snippet="Thanks for applying...",
        body_text="We'd like to interview you next week.",
        received_at=datetime.now(timezone.utc),
    )
    fake_classification = {
        "classification": "interview_invite", "confidence": 0.95,
        "interview": {"company": "Acme Corp", "role": "Backend",
                      "scheduled_at": "2026-05-05T15:00:00+00:00",
                      "format": "video", "link": "https://zoom.us/j/12345"},
    }

    with patch("hunt.email.sync.fetch_recent", return_value=[fake_mail]), \
         patch("hunt.email.sync.credentials_from_record", lambda **kw: type("C", (), {"token": "fake-token", "expiry": None})()), \
         patch("hunt.email.classifier.extract_json_fast", return_value=fake_classification):
        r = await client.post("/email/sync")

    assert r.status_code == 200
    body = r.json()
    assert body["new"] == 1
    assert body["invites"] == 1

    iv = await client.get("/interviews")
    assert iv.status_code == 200
    items = iv.json()
    assert len(items) == 1
    assert items[0]["company"] == "Acme Corp"
    assert items[0]["format"] == "video"
