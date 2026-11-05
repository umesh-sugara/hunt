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
@pytest.mark.parametrize("job_status", ["applied", "shortlisted"])
async def test_sync_classifies_invite_creates_interview(client, monkeypatch, job_status):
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
        match_score=0.8, rank_score=0.85, status=job_status,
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
        repeated = await client.post("/email/sync")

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

    assert repeated.status_code == 200 and repeated.json()["new"] == 0 and repeated.json()["invites"] == 0
    linked = str(job.id) if job_status == "applied" else None
    assert items[0]["job_id"] == linked
    refreshed = await Job.get(job.id)
    assert refreshed.status == ("interview" if job_status == "applied" else "shortlisted")
    from hunt.email.models import EmailMessage, Interview
    messages = await EmailMessage.find({"user_id":user_id}).to_list()
    interviews = await Interview.find({"user_id":user_id}).to_list()
    assert len(messages) == len(interviews) == 1
    assert messages[0].matched_job_id == linked


@pytest.mark.asyncio
async def test_receipts_link_progressed_owned_jobs_without_status_change(client):
    from hunt.jobs.models import Job
    from hunt.email.models import EmailAccount, EmailMessage, Interview
    from hunt.email.gmail_client import FetchedMail
    from hunt.submit.models import Application
    await client.post('/auth/signup', json={'email':'receipts@b.co','password':'hunter2!'})
    user_id = (await client.get('/auth/me')).json()['id']
    await EmailAccount(user_id=user_id, email='receipts@b.co', access_token='fixture',
        refresh_token='fixture', token_expiry=datetime.now(timezone.utc)).insert()
    jobs, mails = [], []
    statuses = ['applied','interview','offer','rejected','ghosted','discovered','shortlisted','applied']
    for index, status in enumerate(statuses):
        job = Job(user_id='foreign-owner' if index == 7 else user_id, source='manual',
            external_id=f'REQ{index:04}', title='Engineer', company='Acme Corp',
            url=f'https://careers.example/jobs/{index}', description='Fixture', status=status,
            legitimacy_score=.9, match_score=.8, rank_score=.85)
        await job.insert()
        jobs.append(job)
        mails.append(FetchedMail(provider_message_id=f'receipt-{index}', thread_id=f'thread-{index}',
            from_addr='hr@acme.com', subject='Application received', snippet='Application received',
            body_text=f'Acme received your application for Job ID REQ{index:04}.',
            received_at=datetime.now(timezone.utc)))
    before_applications = await Application.count()
    with patch('hunt.email.sync.fetch_recent', return_value=mails), \
         patch('hunt.email.sync.credentials_from_record', lambda **kw: type('C', (), {'token':'fixture','expiry':None})()), \
         patch('hunt.email.classifier.extract_json_fast', return_value={
             'classification':'application_receipt','confidence':.99,'interview':{'scheduled_at':'invalid'}}):
        result = await client.post('/email/sync')
        repeated = await client.post('/email/sync')
    assert result.status_code == 200 and result.json()['new'] == 8 and result.json()['invites'] == 0
    assert repeated.status_code == 200 and repeated.json()['new'] == repeated.json()['invites'] == 0
    messages = await EmailMessage.find({'user_id':user_id}).to_list()
    by_id = {message.provider_message_id:message for message in messages}
    assert len(messages) == 8
    for index, job in enumerate(jobs):
        assert by_id[f'receipt-{index}'].classification == 'application_receipt'
        assert by_id[f'receipt-{index}'].matched_job_id == (str(job.id) if index < 5 else None)
        assert (await Job.get(job.id)).status == statuses[index]
    assert await Interview.count() == 0
    assert await Application.count() == before_applications


@pytest.mark.parametrize("origin", ["javascript:alert(1)", "https://user:secret@example.com", "https://example.com/nested", "https://example.com?q=1", "https://example.com#fragment"])
def test_frontend_origin_invalid_without_db(origin):
    from hunt.config import Settings
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(_env_file=None,MONGODB_URI="mongodb://localhost:27017",AUTH_SECRET="fixture",FRONTEND_BASE_URL=origin)


@pytest.mark.asyncio
@pytest.mark.parametrize("origin", [None, "https://cockpit.example/"])
async def test_oauth_callback_fixed_origin_one_use_without_db(monkeypatch, origin):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from fastapi import HTTPException
    from hunt.config import Settings
    from hunt.email import router
    args={} if origin is None else {"FRONTEND_BASE_URL":origin}
    settings=Settings(_env_file=None,MONGODB_URI="mongodb://localhost:27017",AUTH_SECRET="fixture",**args)
    monkeypatch.setattr(router,"get_settings",lambda:settings)
    exchange=Mock(return_value=(SimpleNamespace(token="fake",refresh_token="fake"),"fixture@example.com",datetime.now(timezone.utc)))
    monkeypatch.setattr(router,"exchange_code",exchange)
    existing=SimpleNamespace(save=AsyncMock())
    class Accounts:
        class Field:
            def __eq__(self, other): return other
        user_id=Field()
        find_one=AsyncMock(return_value=existing)
    monkeypatch.setattr(router,"EmailAccount",Accounts)
    monkeypatch.setattr(router,"_OAUTH_STATE",{"fixture-state":"owner"})
    response=await router.oauth_callback(None,code="fake-code",state="fixture-state")
    expected="http://localhost:3000" if origin is None else "https://cockpit.example"
    assert response.headers["location"]==expected+"/dashboard?email_connected=1"
    assert exchange.call_count==1 and existing.save.await_count==1
    for invalid in ("fixture-state","unknown-state"):
        with pytest.raises(HTTPException) as error:
            await router.oauth_callback(None,code="fake-code",state=invalid)
        assert error.value.status_code==400
    assert exchange.call_count==1 and existing.save.await_count==1
