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
    import asyncio
    import hashlib
    from contextlib import asynccontextmanager
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock
    from playwright.async_api import async_playwright
    from hunt.submit import orchestrator as submit_flow
    from hunt.submit.safety import scheduler
    from hunt.submit.models import Application
    from hunt.apply.models import TailoredArtifact
    from hunt.jobs.models import Job
    # Isolate persona and reset settings
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    fixture = json.loads(Path("tests/fixtures/sample_remotive.json").read_text())
    fixture['jobs'][0]['url'] = 'https://job-boards.greenhouse.io/acme/jobs/1001'
    fixture['jobs'][1]['company_name'] = 'Acme'

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)

    await client.post("/auth/signup", json={"email": "h@b.co", "password": "hunter2!"})
    user_id = (await client.get('/auth/me')).json()['id']
    assert (await client.post('/persona/ingest/linkedin', json={'raw':{
        'profile':{'firstName':'Fixture','lastName':'Applicant','headline':'Engineer'},
        'skills':['Python']}})).status_code == 201

    # Patch RemotiveSource to use MockTransport, and stub legitimacy
    fake_legit = {"score": 0.9, "reasons": ["ok"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake_legit), \
         patch("hunt.jobs.router.RemotiveSource", lambda *a, **k: __import__(
             "hunt.jobs.sources.remotive", fromlist=["RemotiveSource"]
         ).RemotiveSource(transport=transport)):
        r = await client.post("/jobs/hunt", json={"query": "python", "use_remotive": True, "use_linkedin": False})
    assert r.status_code == 201
    body = r.json()
    assert len(body) == 2
    assert all("rank_score" in j for j in body)
    assert all(j["status"] == "discovered" for j in body)

    r2 = await client.get("/jobs")
    assert r2.status_code == 200
    assert len(r2.json()) == 2

    selected = next(job for job in body if job['url'] == fixture['jobs'][0]['url'])
    other = next(job for job in body if job['id'] != selected['id'])
    assert (await client.post(f"/jobs/{selected['id']}/shortlist")).status_code == 200
    settings = get_settings()
    monkeypatch.setattr(settings, 'submit_mode', 'form_fill_only')
    monkeypatch.setattr(settings, 'submit_handoff_seconds', 10)
    monkeypatch.setattr(settings, 'submit_screenshot_dir', str(tmp_path/'screenshots'))
    class FixtureClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026,10,1,12,tzinfo=timezone.utc).astimezone(tz or timezone.utc)
    monkeypatch.setattr(scheduler, 'datetime', FixtureClock)
    fake_tailor = {'resume':{'full_name':'Fixture Applicant','headline':'Engineer',
        'contact_line':'h@b.co','summary':'Python engineer.',
        'blocks':[{'heading':'Skills','bullets':['Python']}]},'cover_letter':'Applying to Acme.'}
    fake_critic = {'no_fabrication': True, 'jd_keywords_top_third': True, 'cover_letter_specific': True,
                   'ats_structure_ok': True, 'no_overclaim': True, 'issues': []}
    admitted = []
    @asynccontextmanager
    async def browser_session(*args, **kwargs):
        admitted.append(args)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            async def intercept(route):
                if route.request.url != selected['url']:
                    await route.abort()
                    return
                await route.fulfill(content_type='text/html', body=(
                    '<div id="application_confirmation">Application received</div>'
                    if route.request.method == 'POST' else
                    '<form method="post"><label>Name<input name="name" required></label>'
                    '<label>Email<input name="email" type="email" required></label>'
                    '<input type="file" name="resume" required><button type="submit">Submit</button></form>'))
            await context.route('**/*', intercept)
            admitted.append(page)
            try:
                yield page
            finally:
                await browser.close()
    monkeypatch.setattr(submit_flow, 'PlaywrightSession', browser_session)
    with patch('hunt.apply.tailor.extract_json', new=AsyncMock(return_value=fake_tailor)), \
         patch('hunt.apply.critic.extract_json', new=AsyncMock(return_value=fake_critic)):
        run = await client.post('/submit/run', json={'target_total_today':1})
    assert run.status_code == 200, run.text
    assert not admitted and await Application.find({'status':'submitted'}).count() == 0
    reviews = (await client.get('/submit/reviews?status=pending')).json()
    assert len(reviews) == 1 and reviews[0]['job_id'] == selected['id']
    review = reviews[0]
    downloaded = await client.get(review['pdf_url'])
    assert downloaded.status_code == 200 and downloaded.content.startswith(b'%PDF')
    approved_hash = hashlib.sha256(downloaded.content).hexdigest()
    approval = asyncio.create_task(client.post(f"/submit/reviews/{review['id']}/approve"))
    try:
        async with asyncio.timeout(20):
            while len(admitted) < 2:
                assert not approval.done(), approval.result().text if approval.done() else ''
                await asyncio.sleep(.05)
            page = admitted[1]
            upload = page.locator('input[type="file"]')
            while not await upload.count() or not await upload.evaluate('el => el.files.length'):
                assert not approval.done()
                await asyncio.sleep(.05)
            from hunt.cockpit.models import AgentEvent
            while not await AgentEvent.find({'user_id':user_id,'kind':'submit_ready',
                    'payload.job_id':selected['id']}).count():
                assert not approval.done()
                await asyncio.sleep(.05)
            uploaded = await upload.evaluate('async el => Array.from(new Uint8Array(await el.files[0].arrayBuffer()))')
            assert hashlib.sha256(bytes(uploaded)).hexdigest() == approved_hash
            assert await Application.find({'status':'submitted'}).count() == 0
            assert await page.locator('input[name="email"]').input_value() == 'h@b.co'
            await page.click('button[type="submit"]')
            response = await approval
        assert response.status_code == 200, response.text
    finally:
        if not approval.done():
            approval.cancel()
            await asyncio.gather(approval, return_exceptions=True)
    rows = await Application.find({'user_id':user_id,'status':'submitted'}).to_list()
    assert len(rows) == 1
    row = rows[0]
    assert (row.job_id,row.tailored_artifact_id,row.review_id,row.platform,row.tier,row.submission_certainty) == (
        selected['id'],review['artifact_id'],review['id'],'greenhouse','T2_FORM','submitted')
    from beanie import PydanticObjectId
    assert (await Job.get(PydanticObjectId(selected['id']))).status == 'applied'
    assert (await Job.get(PydanticObjectId(other['id']))).status == 'discovered'
    artifact = await TailoredArtifact.get(PydanticObjectId(review['artifact_id']))
    assert hashlib.sha256(Path(artifact.pdf_path).read_bytes()).hexdigest() == approved_hash
    from hunt.email.models import EmailAccount, EmailMessage, Interview
    from hunt.email.gmail_client import FetchedMail
    await EmailAccount(user_id=user_id,email='h@b.co',access_token='fixture',
        refresh_token='fixture',token_expiry=datetime.now(timezone.utc)).insert()
    mail = FetchedMail(provider_message_id='e2e-receipt',thread_id='e2e-thread',
        from_addr='hr@acme.com',subject='Application received',snippet='Received',
        body_text='Acme received your application for Job ID 1001.',received_at=datetime.now(timezone.utc))
    with patch('hunt.email.sync.fetch_recent',return_value=[mail]), \
         patch('hunt.email.sync.credentials_from_record',lambda **kw:type('C',(),{'token':'fixture','expiry':None})()), \
         patch('hunt.email.classifier.extract_json_fast',return_value={'classification':'application_receipt','confidence':.99}):
        receipt = await client.post('/email/sync')
        replay = await client.post('/email/sync')
    assert receipt.status_code == replay.status_code == 200
    assert receipt.json()['new'] == 1 and replay.json()['new'] == 0
    messages = await EmailMessage.find({'user_id':user_id}).to_list()
    assert len(messages) == 1 and messages[0].matched_job_id == selected['id']
    assert await Interview.count() == 0
    assert (await Job.get(PydanticObjectId(selected['id']))).status == 'applied'
    assert (await Job.get(PydanticObjectId(other['id']))).status == 'discovered'
    assert await Application.find({'user_id':user_id,'status':'submitted'}).count() == 1
    assert hashlib.sha256(Path(artifact.pdf_path).read_bytes()).hexdigest() == approved_hash


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["new", "already", "foreign", "invalid", "applied", "race_applied", "race_shortlisted", "deleted"])
async def test_shortlist_owned_transition_without_db(monkeypatch, scenario):
    from types import SimpleNamespace
    from datetime import datetime, timezone
    from beanie import PydanticObjectId
    from fastapi import FastAPI
    from hunt.jobs import router as routes
    from hunt.jobs.models import Job
    from hunt.auth.dependencies import get_current_user
    identity = PydanticObjectId()
    row = SimpleNamespace(id=identity, user_id="owner", title="AI Engineer", company="Fixture",
        url="https://example.org/job", location=None, remote=True, description="Python",
        legitimacy_score=.9, legitimacy_reasons=[], match_score=.8, rank_score=.85,
        salary_min=None, salary_max=None, posted_at=None, discovered_at=datetime.now(timezone.utc),
        status="shortlisted" if scenario=="already" else "applied" if scenario=="applied" else "discovered")
    writes = []
    deleted = False
    async def find(condition):
        assert condition == {"_id": identity, "user_id": "owner"}
        return None if scenario=="foreign" or deleted else row
    async def update(condition, mutation):
        nonlocal deleted
        assert condition == {"_id": identity, "user_id": "owner", "status": "discovered"}
        assert mutation == {"$set": {"status": "shortlisted"}}
        writes.append(mutation)
        deleted = scenario=="deleted"
        row.status = "applied" if scenario=="race_applied" else "shortlisted"
        return SimpleNamespace(modified_count=0 if scenario.startswith("race") else 1)
    monkeypatch.setattr(Job, "find_one", find)
    monkeypatch.setattr(Job, "get_motor_collection", lambda: SimpleNamespace(update_one=update))
    app = FastAPI()
    app.include_router(routes.router, prefix="/jobs")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="owner")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as ac:
        response = await ac.post(f"/jobs/{'bad-id' if scenario=='invalid' else identity}/shortlist")
    expected = 404 if scenario in ("foreign", "invalid", "deleted") else 409 if scenario in ("applied", "race_applied") else 200
    assert response.status_code == expected
    assert len(writes) == int(scenario in ("new", "race_applied", "race_shortlisted", "deleted"))
    if expected==200:
        assert response.json()["status"] == "shortlisted"
        assert response.json()["id"] == str(identity)


@pytest.mark.asyncio
async def test_discovery_requires_selection_without_db(monkeypatch):
    from types import SimpleNamespace
    from hunt.jobs import orchestrator as flow
    from hunt.jobs.models import RawJob
    captured = []
    class FixtureJob:
        user_id = "user_id"
        source = "source"
        external_id = "external_id"
        @classmethod
        async def find_one(cls, *conditions):
            return None
        def __init__(self, **fields):
            self.__dict__.update(fields)
            self.id = "fixture-job"
        async def insert(self):
            captured.append(self)
    async def fetch(**kwargs):
        return [RawJob(source="fixture", external_id="1", title="AI Engineer", company="Fixture", url="https://example.org/job", description="Python")]
    async def emit(**kwargs):
        pass
    monkeypatch.setattr(flow, "Job", FixtureJob)
    monkeypatch.setattr(flow, "PersonaRepo", lambda uid: SimpleNamespace(fetch=lambda: {}))
    monkeypatch.setattr(flow, "score_legitimacy", lambda raw: (.9, ["fixture"]))
    monkeypatch.setattr(flow, "score_match", lambda *args: .8)
    from hunt.cockpit.bus import event_bus
    monkeypatch.setattr(event_bus, "emit", emit)
    result = await flow.hunt(user_id="owner", sources=[SimpleNamespace(name="fixture", fetch=fetch)])
    assert result == captured
    assert result[0].status == "discovered"
    assert result[0].user_id == "owner"


def test_job_out_carries_level_fields():
    from datetime import datetime, timezone
    from hunt.jobs.models import JobOut
    out = JobOut(id="1", title="t", company="c", url="u", location=None, remote=False, description="d",
                 legitimacy_score=.9, legitimacy_reasons=[], match_score=.8, rank_score=.8,
                 salary_min=None, salary_max=None, posted_at=None, discovered_at=datetime.now(timezone.utc),
                 status="shortlisted", years_required=8, seniority="architect", role_family="architect_staff")
    assert (out.years_required, out.seniority, out.role_family) == (8, "architect", "architect_staff")


@pytest.mark.asyncio
async def test_hunt_fills_level_fields_without_db(monkeypatch):
    from types import SimpleNamespace
    from hunt.jobs import orchestrator as flow
    from hunt.jobs.models import RawJob
    captured = []
    class FixtureJob:
        user_id = "user_id"; source = "source"; external_id = "external_id"
        @classmethod
        async def find_one(cls, *conditions):
            return None
        def __init__(self, **fields):
            self.__dict__.update(fields); self.id = "fixture-job"
        async def insert(self):
            captured.append(self)
    async def fetch(**kwargs):
        return [RawJob(source="fixture", external_id="1", title="Principal AI Architect", company="F",
                       url="https://example.org/job", description="10+ years of experience. LangGraph, Python.")]
    async def emit(**kwargs):
        pass
    monkeypatch.setattr(flow, "Job", FixtureJob)
    monkeypatch.setattr(flow, "PersonaRepo", lambda uid: SimpleNamespace(fetch=lambda: {}))
    monkeypatch.setattr(flow, "score_legitimacy", lambda raw: (.9, ["fixture"]))
    monkeypatch.setattr(flow, "score_match", lambda *args: .8)
    from hunt.cockpit.bus import event_bus
    monkeypatch.setattr(event_bus, "emit", emit)
    result = await flow.hunt(user_id="owner", sources=[SimpleNamespace(name="fixture", fetch=fetch)])
    assert result[0].years_required == 10
    assert result[0].seniority in {"architect", "principal"}
    assert result[0].role_family == "architect_staff"
