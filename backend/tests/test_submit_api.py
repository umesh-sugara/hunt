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
    assert platforms == {"naukri", "indeed", "wellfound", "foundit", "linkedin_easy_apply", "greenhouse", "lever", "ashby", "workday"}
    for row in body:
        assert row["used"] == 0
        assert row["cap"] > 0
        if row["platform"] in {"greenhouse", "lever", "ashby", "workday"}:
            assert row["cap"] == 10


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


async def _signup_and_user_id(client, email: str) -> str:
    await client.post("/auth/signup", json={"email": email, "password": "hunter2!"})
    me = await client.get("/auth/me")
    return me.json()["id"]


async def _pending_review(user_id: str, platform: str = "naukri"):
    from hunt.submit.models import ResumePacketReview

    r = ResumePacketReview(
        user_id=user_id, job_id="job-1", artifact_id="art-1", platform=platform,
        company="Acme", title="AI Engineer", status="pending",
        critic_verdict="pass", critic_score=0.9,
    )
    await r.insert()
    return r


@pytest.mark.asyncio
async def test_reviews_list_and_approve_triggers_submit(client, monkeypatch):
    uid = await _signup_and_user_id(client, "rv@b.co")
    review = await _pending_review(uid)
    calls = []

    async def fake_attempt_single(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr("hunt.submit.router.attempt_single", fake_attempt_single)

    r = await client.get("/submit/reviews", params={"status": "pending"})
    assert r.status_code == 200
    assert [row["id"] for row in r.json()] == [str(review.id)]

    r2 = await client.post(f"/submit/reviews/{review.id}/approve", json={})
    assert r2.status_code == 200
    assert r2.json()["status"] == "approved"
    assert calls and calls[0]["review_id"] == str(review.id)
    assert calls[0]["artifact_id"] == "art-1"


@pytest.mark.asyncio
async def test_reject_and_request_edit_do_not_submit(client, monkeypatch):
    uid = await _signup_and_user_id(client, "rj@b.co")
    r1 = await _pending_review(uid)
    r2 = await _pending_review(uid)
    calls = []

    async def fake_attempt_single(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr("hunt.submit.router.attempt_single", fake_attempt_single)

    a = await client.post(f"/submit/reviews/{r1.id}/reject", json={"notes": "made-up metric", "serious": True})
    b = await client.post(f"/submit/reviews/{r2.id}/request-edit", json={"notes": "drop the Kafka line"})
    assert a.json()["status"] == "rejected" and a.json()["serious"] is True
    assert b.json()["status"] == "edit_requested"
    assert calls == []

    # Already decided packets can't be approved afterwards
    c = await client.post(f"/submit/reviews/{r1.id}/approve", json={})
    assert c.status_code == 409


@pytest.mark.asyncio
async def test_review_of_other_user_is_404(client):
    await _signup_and_user_id(client, "own@b.co")
    other = await _pending_review("someone-else")
    r = await client.post(f"/submit/reviews/{other.id}/approve", json={})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_confidence_endpoint(client):
    await _signup_and_user_id(client, "cf@b.co")
    r = await client.get("/submit/confidence")
    assert r.status_code == 200
    rows = r.json()
    assert {row["platform"] for row in rows} == {"naukri", "indeed", "wellfound", "foundit", "linkedin_easy_apply", "greenhouse", "lever", "ashby", "workday"}
    assert all(row["phase"] == "review_first" and row["threshold"] == 10 for row in rows)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["success", "block", "low", "nan", "pdf_failure", "provider_failure", "publish_failure", "recover_publish", "wrong_job", "lost_claim", "timeout", "cancel"])
async def test_edit_regeneration_without_db(monkeypatch, scenario):
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from datetime import datetime, timezone
    import asyncio
    from hunt.submit import review as queue
    from hunt.submit.models import ResumePacketReview
    from hunt.jobs.models import Job
    from hunt.apply.models import TailoredArtifact
    from hunt.submit.orchestrator import attempt_single
    parent_id, job_id, artifact_id, child_id = [str(PydanticObjectId()) for _ in range(4)]
    publishing = scenario == "recover_publish"
    parent = SimpleNamespace(id=PydanticObjectId(parent_id), user_id="owner", job_id=job_id,
        artifact_id="original", platform="naukri", status="edit_requested", notes="Emphasize relevant projects",
        edit_state="publishing" if publishing else None, edit_token="old", edit_started_at=None,
        edit_error=None, replacement_review_id=child_id if publishing else None,
        replacement_artifact_id=artifact_id if publishing else None)
    artifact = SimpleNamespace(id=PydanticObjectId(artifact_id), user_id="owner", job_id=job_id,
        critic_verdict=SimpleNamespace(verdict="block" if scenario=="block" else "pass",
        score=0.79 if scenario=="low" else float("nan") if scenario=="nan" else 0.8))
    job = SimpleNamespace(id=PydanticObjectId(job_id), user_id="other" if scenario=="wrong_job" else "owner")
    children = {}
    async def owned(user, identity):
        return parent if identity==parent_id and user=="owner" else children.get(identity)
    updates=[]
    async def update(condition, mutation):
        updates.append((condition,mutation))
        if "edit_token" in condition and condition["edit_token"] != parent.edit_token:
            return SimpleNamespace(modified_count=0)
        if scenario=="lost_claim" and mutation["$set"].get("edit_state")=="publishing":
            parent.edit_token="new-worker"
            return SimpleNamespace(modified_count=0)
        for key,value in mutation["$set"].items(): setattr(parent,key,value)
        return SimpleNamespace(modified_count=1)
    collection=SimpleNamespace(update_one=AsyncMock(side_effect=update))
    tailor=AsyncMock(return_value=artifact)
    if scenario=="provider_failure": tailor.side_effect=RuntimeError("secret-provider-message")
    if scenario=="timeout": tailor.side_effect=TimeoutError()
    if scenario=="cancel": tailor.side_effect=asyncio.CancelledError()
    render=AsyncMock()
    if scenario=="pdf_failure": render.side_effect=OSError()
    async def record(**kwargs):
        if scenario=="publish_failure": raise OSError()
        child=SimpleNamespace(id=PydanticObjectId(kwargs["review_id"]), user_id=kwargs["user_id"],
            job_id=str(kwargs["job"].id), artifact_id=str(kwargs["artifact"].id),
            parent_review_id=kwargs["parent_review_id"], platform=kwargs["platform"], status=kwargs["status"])
        children[str(child.id)]=child
        return child
    recorder=AsyncMock(side_effect=record)
    monkeypatch.setattr(queue,"get_owned",owned)
    monkeypatch.setattr(ResumePacketReview,"get_motor_collection",lambda:collection)
    monkeypatch.setattr(Job,"get",AsyncMock(return_value=job))
    monkeypatch.setattr(TailoredArtifact,"get",AsyncMock(return_value=artifact))
    monkeypatch.setattr("hunt.apply.orchestrator.tailor_with_critic",tailor)
    monkeypatch.setattr("hunt.apply.pdf.ensure_resume_pdf",render)
    monkeypatch.setattr(queue,"record_packet",recorder)
    submit=AsyncMock()
    monkeypatch.setattr("hunt.submit.orchestrator.attempt_single",submit)
    if scenario=="cancel":
        with pytest.raises(asyncio.CancelledError): await queue.regenerate_edit("owner",parent_id)
    else:
        result=await queue.regenerate_edit("owner",parent_id)
        assert result is parent
    submit.assert_not_awaited()
    assert parent.artifact_id=="original" and parent.status=="edit_requested"
    if scenario in ("success","recover_publish"):
        assert parent.edit_state=="completed" and len(children)==1
        child=next(iter(children.values()))
        assert child.status=="pending" and child.artifact_id==artifact_id
        assert child.parent_review_id==parent_id
        if publishing: tailor.assert_not_awaited()
        else: assert tailor.await_args.kwargs["reviewer_notes"]==[parent.notes]
    elif scenario=="publish_failure":
        assert parent.edit_state=="publishing" and parent.replacement_artifact_id==artifact_id
        assert parent.replacement_review_id and parent.edit_error
    elif scenario=="lost_claim":
        assert parent.edit_token=="new-worker" and not children
    else:
        assert parent.edit_state=="failed" and parent.edit_error and not children
        assert "secret-provider-message" not in parent.edit_error


@pytest.mark.asyncio
async def test_edit_blank_notes_without_db(monkeypatch):
    from hunt.submit import review
    decision=AsyncMock()
    monkeypatch.setattr(review,"_decide",decision)
    with pytest.raises(review.ReviewStateError): await review.request_edit("owner","id","  ")
    decision.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("state,age,error,allowed", [("running",0,None,False),("running",181,None,True),("publishing",0,None,False),("publishing",181,None,True),("publishing",0,"Interrupted",True),("completed",181,None,False)])
async def test_edit_claim_concurrency_without_db(monkeypatch,state,age,error,allowed):
    from types import SimpleNamespace
    from datetime import datetime,timezone,timedelta
    from beanie import PydanticObjectId
    from hunt.submit import review
    from hunt.submit.models import ResumePacketReview
    from hunt.jobs.models import Job
    parent=SimpleNamespace(id=PydanticObjectId(),user_id="owner",job_id=str(PydanticObjectId()),
        status="edit_requested",notes="Relevant projects",edit_state=state,edit_token="current",
        edit_started_at=datetime.now(timezone.utc)-timedelta(seconds=age),edit_error=error,
        replacement_review_id=str(PydanticObjectId()),replacement_artifact_id=str(PydanticObjectId()))
    def matches(query):
        for key,value in query.items():
            if key=="$or":
                if not any(matches(branch) for branch in value): return False
            else:
                actual=getattr(parent,"id" if key=="_id" else key,None)
                if isinstance(value,dict):
                    if "$lt" in value and (actual is None or actual>=value["$lt"]): return False
                    if "$ne" in value and actual==value["$ne"]: return False
                elif actual!=value: return False
        return True
    async def update(query,mutation):
        if not matches(query): return SimpleNamespace(modified_count=0)
        for key,value in mutation["$set"].items(): setattr(parent,key,value)
        return SimpleNamespace(modified_count=1)
    collection=SimpleNamespace(update_one=AsyncMock(side_effect=update))
    monkeypatch.setattr(ResumePacketReview,"get_motor_collection",lambda:collection)
    monkeypatch.setattr(review,"get_owned",AsyncMock(return_value=parent))
    job_fetch=AsyncMock(return_value=None)
    monkeypatch.setattr(Job,"get",job_fetch)
    if allowed:
        await review.regenerate_edit("owner",str(parent.id))
        job_fetch.assert_awaited_once()
    else:
        with pytest.raises(review.ReviewStateError): await review.regenerate_edit("owner",str(parent.id))
        job_fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_regeneration_real_mongo(client, monkeypatch, tmp_path):
    import asyncio
    from hunt.apply.models import TailoredArtifact, TailoredResume, CriticVerdict
    from hunt.apply.pdf import ensure_resume_pdf
    from hunt.jobs.models import Job
    from hunt.submit.models import ResumePacketReview
    from hunt.submit import review as queue
    uid=await _signup_and_user_id(client,"edit-work@b.co")
    job=Job(user_id=uid,source="naukri",external_id="edit-work",title="AI Engineer",company="Fixture Co",
        url="https://www.naukri.com/job-listings-fixture",description="Python AI",legitimacy_score=.9,match_score=.9,rank_score=.9)
    await job.insert()
    monkeypatch.chdir(tmp_path)
    original=TailoredArtifact(user_id=uid,job_id=str(job.id),resume=TailoredResume(full_name="Fixture",headline="Original",summary="Original packet",blocks=[]),cover_letter="Original",critic_verdict=CriticVerdict(verdict="pass",score=.9))
    await original.insert()
    original_path=await ensure_resume_pdf(original)
    original_bytes=original_path.read_bytes()
    parent=await queue.record_packet(user_id=uid,job=job,artifact=original,platform="naukri",status="pending")
    entered,release=asyncio.Event(),asyncio.Event()
    calls=[]
    async def tailor(**kwargs):
        calls.append(kwargs);entered.set();await release.wait()
        child=TailoredArtifact(user_id=uid,job_id=str(job.id),resume=TailoredResume(full_name="Fixture",headline="Edited",summary="Edited packet",blocks=[]),cover_letter="Edited",critic_verdict=CriticVerdict(verdict="pass",score=.8))
        await child.insert();return child
    monkeypatch.setattr("hunt.apply.orchestrator.tailor_with_critic",tailor)
    submit=AsyncMock()
    monkeypatch.setattr("hunt.submit.router.attempt_single",submit)
    first=asyncio.create_task(client.post(f"/submit/reviews/{parent.id}/request-edit",json={"notes":"Emphasize Python projects"}))
    await asyncio.wait_for(entered.wait(),15)
    try:
        busy=await client.post(f"/submit/reviews/{parent.id}/regenerate")
        assert busy.status_code==409
        working=(await client.get("/submit/reviews?working=true")).json()
        assert working[0]["edit_state"]=="running"
    finally:
        release.set()
    response=await first
    assert response.status_code==200 and response.json()["edit_state"]=="completed"
    child_id=response.json()["replacement_review_id"]
    child=await queue.get_owned(uid,child_id)
    assert child.status=="pending" and child.artifact_id!=str(original.id)
    assert child.parent_review_id==str(parent.id)
    assert original_path.read_bytes()==original_bytes
    assert await TailoredArtifact.find({"user_id":uid}).count()==2
    assert await ResumePacketReview.find({"user_id":uid}).count()==2
    assert calls[0]["reviewer_notes"]==["Emphasize Python projects"] and calls[0]["submit_after_pass"] is False
    submit.assert_not_awaited()
    retry=await client.post(f"/submit/reviews/{parent.id}/regenerate")
    assert retry.status_code==409
    listing=(await client.get("/submit/reviews?working=true")).json()
    replacement=next(row for row in listing if row["id"]==child_id)
    assert replacement["pdf_url"].endswith("artifact_id="+child.artifact_id)


@pytest.mark.asyncio
async def test_guarded_retry_api_real_mongo(client,monkeypatch):
    import asyncio
    from hunt.jobs.models import Job
    from hunt.apply.models import TailoredArtifact,TailoredResume,CriticVerdict
    from hunt.submit.models import Application,ResumePacketReview
    uid=await _signup_and_user_id(client,"retry-work@b.co")
    job=Job(user_id=uid,source="naukri",external_id="retry-work",title="AI",company="Fixture",url="https://www.naukri.com/job-fixture",description="Python",legitimacy_score=.9,match_score=.9,rank_score=.9)
    await job.insert()
    packet=TailoredArtifact(user_id=uid,job_id=str(job.id),resume=TailoredResume(full_name="Fixture",headline="AI",summary="Fixture",blocks=[]),cover_letter="Fixture",critic_verdict=CriticVerdict(verdict="pass",score=.9))
    await packet.insert()
    review=ResumePacketReview(user_id=uid,job_id=str(job.id),artifact_id=str(packet.id),platform="naukri",company="Fixture",title="AI",status="approved")
    await review.insert()
    source=Application(user_id=uid,job_id=str(job.id),tailored_artifact_id=str(packet.id),review_id=str(review.id),platform="naukri",tier="SKIP",status="outside_hours",submission_certainty="not_submitted")
    await source.insert()
    monkeypatch.setattr("hunt.submit.orchestrator.is_killed",AsyncMock(return_value=(False,"")))
    monkeypatch.setattr("hunt.submit.orchestrator.is_active",lambda _: (False,"outside hours"))
    browser=MagicMock()
    monkeypatch.setattr("hunt.submit.orchestrator.PlaywrightSession",browser)
    listing=(await client.get("/submit/applications")).json()
    assert listing[0]["retry_eligible"] and listing[0]["review_id"]==str(review.id)
    results=await asyncio.gather(*[client.post(f"/submit/applications/{source.id}/retry") for _ in range(2)])
    assert sorted(r.status_code for r in results)==[200,409]
    child_response=next(r.json() for r in results if r.status_code==200)
    assert child_response["retry_of"]==str(source.id) and child_response["submission_certainty"]=="not_submitted"
    browser.assert_not_called()
    rows=await Application.find({"user_id":uid}).to_list()
    assert len(rows)==2
    latest=next(r for r in rows if str(r.id)==child_response["id"])
    assert latest.tailored_artifact_id==str(packet.id) and latest.review_id==str(review.id)
    assert (await Application.get(source.id)).status=="outside_hours"
    assert (await ResumePacketReview.get(review.id)).status=="approved"
    assert (await client.post(f"/submit/applications/{source.id}/retry")).status_code==409
    assert (await client.get("/submit/applications")).json()[0]["retry_eligible"]
    legacy=Application(user_id=uid,job_id=str(job.id),tailored_artifact_id=str(packet.id),platform="naukri",tier="T1_AUTO",status="failed")
    await legacy.insert()
    assert (await client.post(f"/submit/applications/{legacy.id}/retry")).status_code==409
    assert (await client.post(f"/submit/applications/{latest.id}/retry")).status_code==409
    assert (await client.post("/submit/applications/malformed/retry")).status_code==404

@pytest.mark.asyncio
async def test_daily_schedule_api_without_db(monkeypatch):
    from types import SimpleNamespace
    from datetime import datetime, timezone, timedelta
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from hunt.auth.models import User, UserSettings
    from hunt.auth.dependencies import get_current_user
    from hunt.submit import router as routes
    owner=SimpleNamespace(id='owner', settings=UserSettings(portal_blacklist=['preserve'],threshold_overrides={'match':.9}))
    writes=[]
    async def update(condition, mutation):
        assert condition=={'_id':'owner'}
        assert mutation['$inc']=={'settings.daily_revision':1}
        assert all(key.startswith('settings.daily_') for key in mutation['$set'])
        writes.append(mutation)
        for key,value in mutation['$set'].items(): setattr(owner.settings,key.split('.',1)[1],value)
        owner.settings.daily_revision+=1
        return SimpleNamespace(matched_count=1)
    async def get(identity):
        assert identity=='owner'
        return owner
    monkeypatch.setattr(User,'get_motor_collection',lambda:SimpleNamespace(update_one=update))
    monkeypatch.setattr(User,'get',get)
    now=datetime.now(timezone.utc)
    run=SimpleNamespace(id='run',date_ist='2026-10-01',schedule_revision=1,phase='prepare',state='running',active=True,
        lease_expires_at=(now-timedelta(seconds=1)).replace(tzinfo=None),created_at=now,finished_at=None,
        summary={'queued_for_review':2,'secret':'hidden','failed':False},error='token=do-not-return',token='hidden-claim')
    class Query:
        def sort(self,*args): return self
        def limit(self,value):
            assert value==50
            return self
        async def to_list(self): return [run]
    def find(condition):
        assert condition=={'user_id':'owner'}
        return Query()
    monkeypatch.setattr(routes,'DailyRun',SimpleNamespace(find=find,created_at=1))
    app=FastAPI()
    app.include_router(routes.router,prefix='/submit')
    app.dependency_overrides[get_current_user]=lambda:owner
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://fixture') as ac:
        response=await ac.get('/submit/schedule')
        assert response.status_code==200 and not response.json()['daily_enabled']
        assert response.json()['worker_liveness']=='disabled'
        assert response.json()['worker_liveness_scope']=='local_process'
        assert 'portal_blacklist' not in response.json()
        for body in ({'daily_hour_ist':24},{'daily_sources':['unknown']},{'daily_sources':['remotive','remotive']},{'daily_enabled':True,'daily_sources':[]}):
            assert (await ac.put('/submit/schedule',json=body)).status_code==422
        assert writes==[]
        response=await ac.put('/submit/schedule',json={'daily_enabled':True,'daily_query':'  AI engineer  ','daily_prepare_limit':2})
        assert response.status_code==200
        assert response.json()['daily_query']=='AI engineer' and response.json()['daily_revision']==1
        assert owner.settings.portal_blacklist==['preserve'] and owner.settings.threshold_overrides=={'match':.9}
        response=await ac.get('/submit/daily-runs')
        assert response.status_code==200
        result=response.json()[0]
        assert result['state']=='interrupted' and result['stored_state']=='running'
        assert result['summary']=={'queued_for_review':2}
        assert 'token' not in result and 'do-not-return' not in response.text
        assert (await ac.get('/submit/daily-runs?limit=101')).status_code==422
    app.dependency_overrides.clear()
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://fixture') as ac:
        assert (await ac.get('/submit/schedule')).status_code==401

@pytest.mark.asyncio
@pytest.mark.parametrize('configured,task_done,expected',[(False,False,'disabled'),(True,None,'stopped'),(True,True,'stopped'),(True,False,'running')])
async def test_daily_local_liveness_without_db(monkeypatch,configured,task_done,expected):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from httpx import ASGITransport,AsyncClient
    from hunt.auth.models import UserSettings
    from hunt.auth.dependencies import get_current_user
    from hunt.submit.router import router
    from hunt import config
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(daily_worker_enabled=configured))
    app=FastAPI()
    app.include_router(router,prefix='/submit')
    app.state.daily_worker_task=None if task_done is None else SimpleNamespace(done=lambda:task_done)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id='owner',settings=UserSettings())
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://fixture') as client:
        response=await client.get('/submit/schedule')
    assert response.status_code==200
    assert response.json()['worker_liveness']==expected
    assert response.json()['worker_liveness_scope']=='local_process'
    assert not response.json()['daily_enabled']


@pytest.mark.asyncio
async def test_listing_never_probes_the_network_and_retry_reports_an_unverified_destination(client, monkeypatch):
    from hunt.jobs.models import Job
    from hunt.apply.models import TailoredArtifact, TailoredResume, CriticVerdict
    from hunt.submit import orchestrator as orch
    from hunt.submit.models import Application, ResumePacketReview
    uid = await _signup_and_user_id(client, "probe-list@b.co")
    job = Job(user_id=uid, source="remotive", external_id="probe-list", title="AI Engineer", company="Acme",
              url="https://careers.acme.com/roles?gh_jid=4455667", description="Python", status="shortlisted",
              legitimacy_score=.9, match_score=.9, rank_score=.9)
    await job.insert()
    packet = TailoredArtifact(user_id=uid, job_id=str(job.id), resume=TailoredResume(full_name="Fixture", headline="AI", summary="Fixture", blocks=[]),
                              cover_letter="Fixture", critic_verdict=CriticVerdict(verdict="pass", score=.9))
    await packet.insert()
    review = ResumePacketReview(user_id=uid, job_id=str(job.id), artifact_id=str(packet.id), platform="greenhouse",
                                company="Acme", title="AI Engineer", status="approved")
    await review.insert()
    source = Application(user_id=uid, job_id=str(job.id), tailored_artifact_id=str(packet.id), review_id=str(review.id),
                         platform="greenhouse", tier="SKIP", status="outside_hours", submission_certainty="not_submitted")
    await source.insert()
    orch._URL_RESOLUTION_CACHE.clear()
    probes = []
    outcome = {"value": ("https://careers.acme.com/roles?gh_jid=4455667", False)}

    async def probe(client_, job_, url, host):
        probes.append(url)
        return outcome["value"]

    monkeypatch.setattr(orch, "_probe_submit_url", probe)

    row = (await client.get("/submit/applications")).json()[0]
    assert probes == []                                               # listing is cache-only
    assert not row["retry_eligible"]
    assert row["retry_reason"] == "Could not verify the destination right now; try again later"

    response = await client.post(f"/submit/applications/{source.id}/retry")
    assert probes == ["https://careers.acme.com/roles?gh_jid=4455667"]  # the retry action does the real probe
    assert response.status_code == 409
    assert response.json()["detail"] == "Could not verify the destination right now; try again later"

    outcome["value"] = ("https://job-boards.greenhouse.io/acme/jobs/4455667", True)   # settled: cached
    assert (await client.get("/submit/applications")).json()[0]["retry_eligible"] is False   # still cache-only
    orch._URL_RESOLUTION_CACHE[orch._resolution_key(job, job.url)] = "https://job-boards.greenhouse.io/acme/jobs/4455667"
    listed = (await client.get("/submit/applications")).json()[0]
    assert listed["retry_eligible"] is True and len(probes) == 1       # a cached verdict makes the row eligible
