import os
from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.submit.safety.scheduler import is_active

# IST = UTC + 5:30
_IST = timezone(timedelta(hours=5, minutes=30))


def _utc_from_ist(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    ist_dt = datetime(year, month, day, hour, minute, tzinfo=_IST)
    return ist_dt.astimezone(timezone.utc)


def test_linkedin_inside_morning_window():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 10, 30))
    assert ok is True
    assert reason == ""


def test_linkedin_outside_lunch_gap():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 12, 30))
    assert ok is False
    assert reason == "outside_active_hours"


def test_linkedin_inside_afternoon_window():
    ok, _ = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 15, 0))
    assert ok is True


def test_linkedin_before_window():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 7, 0))
    assert ok is False
    assert reason == "outside_active_hours"


def test_linkedin_after_window():
    ok, _ = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 23, 30))
    assert ok is False


@pytest.mark.parametrize('platform,hour,minute,expected', [
    ('naukri',14,0,True), ('workday',7,59,False), ('workday',8,0,True),
    ('workday',21,59,True), ('workday',22,0,False),
])
def test_naukri_during_indian_workday(platform, hour, minute, expected):
    ok, _ = is_active(platform, _utc_from_ist(2026, 5, 11, hour, minute))
    assert ok is expected


def test_naukri_late_night():
    ok, _ = is_active("naukri", _utc_from_ist(2026, 5, 11, 23, 0))
    assert ok is False


@pytest.mark.parametrize('platform', ['greenhouse', 'lever', 'ashby'])
@pytest.mark.parametrize('hour', [0, 3, 22, 23])
def test_hosted_ats_boards_are_24_7(platform, hour):
    # Company-hosted ATS forms carry no account of Umesh's, so there is no ban risk off-hours.
    ok, _ = is_active(platform, _utc_from_ist(2026, 5, 11, hour, 30))
    assert ok is True


def test_wellfound_is_24_7():
    # 3 AM IST → 21:30 UTC previous day
    ok, _ = is_active("wellfound", _utc_from_ist(2026, 5, 11, 3, 0))
    assert ok is True
    # noon UTC also fine
    ok, _ = is_active("wellfound", datetime(2026, 5, 11, 12, 0, tzinfo=timezone.utc))
    assert ok is True


def test_unknown_platform():
    ok, reason = is_active("made_up", datetime.now(timezone.utc))
    assert ok is False
    assert reason == "unknown_platform"


@freeze_time("2026-05-11 04:30:00")  # = IST 10:00
def test_uses_current_time_when_no_arg():
    # 04:30 UTC = 10:00 IST → inside LinkedIn morning window
    ok, _ = is_active("linkedin_easy_apply")
    assert ok is True


def test_naive_datetime_treated_as_utc():
    """If caller passes a naive datetime, treat as UTC and still resolve correctly."""
    naive = datetime(2026, 5, 11, 4, 30)  # = IST 10:00 once interpreted as UTC
    ok, _ = is_active("linkedin_easy_apply", naive)
    assert ok is True

@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['live', 'expired', 'wrong_token', 'inactive'])
async def test_daily_run_fencing_without_db(monkeypatch, scenario):
    from types import SimpleNamespace
    from hunt.submit.models import DailyRun
    from hunt.submit.safety.scheduler import update_daily_run
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    row = dict(_id='run', token='good', active=scenario!='inactive', lease_expires_at=now+timedelta(seconds=-1 if scenario=='expired' else 30))
    writes = []
    async def update(condition, mutation):
        assert condition['lease_expires_at']=={'$gt':now}
        matched = all(row[key]==condition[key] for key in ('_id','token','active')) and row['lease_expires_at']>now
        if matched: writes.append(mutation)
        return SimpleNamespace(matched_count=int(matched))
    monkeypatch.setattr(DailyRun,'get_motor_collection',lambda:SimpleNamespace(update_one=update))
    run = SimpleNamespace(id='run',token='bad' if scenario=='wrong_token' else 'good')
    assert await update_daily_run(run, {'phase':'prepare'}, now=now, renew=True) == (scenario=='live')
    assert await update_daily_run(run, {'state':'completed','active':False,'finished_at':now}, now=now) == (scenario=='live')
    assert len(writes)==(2 if scenario=='live' else 0)
    with pytest.raises(ValueError): await update_daily_run(run,{'token':'replacement'},now=now)


def test_daily_defaults_and_indexes_without_db():
    from hunt.auth.models import UserSettings
    from hunt.submit.models import DailyRun
    from pydantic import ValidationError
    settings=UserSettings()
    assert not settings.daily_enabled and not settings.daily_email_sync
    for fields in ({'daily_hour_ist':24},{'daily_minute_ist':60},{'daily_prepare_limit':0},{'daily_sources':['unknown']}):
        with pytest.raises(ValidationError): UserSettings(**fields)
    indexes=[index.document for index in DailyRun.Settings.indexes]
    assert indexes[0]['unique'] and list(indexes[0]['key'])==['user_id','date_ist']
    assert indexes[1]['unique'] and indexes[1]['partialFilterExpression']=={'active':True}

@pytest.mark.asyncio
async def test_daily_admission_real_mongo(app):
    import asyncio
    from hunt.submit.models import DailyRun
    from hunt.submit.safety.scheduler import claim_daily_run, update_daily_run
    now = datetime.now(timezone.utc)
    results=await asyncio.gather(*(claim_daily_run('owner','2026-10-01',0,now=now) for _ in range(2)))
    winner=next(row for row in results if row is not None)
    assert sum(row is not None for row in results)==1
    assert await claim_daily_run('owner','2026-10-02',0,now=now) is None
    other=await claim_daily_run('other','2026-10-01',0,now=now)
    assert other is not None
    expired=now+timedelta(seconds=121)
    assert not await update_daily_run(winner,{'phase':'prepare'},now=expired,renew=True)
    assert not await update_daily_run(winner,{'state':'completed','active':False},now=expired)
    assert await update_daily_run(winner,{'state':'completed','active':False,'finished_at':now},now=now)
    assert await claim_daily_run('owner','2026-10-01',0,now=now) is None
    assert await claim_daily_run('owner','2026-10-02',0,now=now) is not None
    indexes=await DailyRun.get_motor_collection().index_information()
    assert indexes['unique_active_daily_run']['partialFilterExpression']=={'active':True}
    assert indexes['unique_daily_run']['unique']

@pytest.mark.asyncio
@pytest.mark.parametrize('scenario',['completed','source_failure','schedule_changed','lease_lost','heartbeat_lost','fresh_schedule'])
async def test_daily_execution_without_db(monkeypatch,scenario):
    import asyncio
    from types import SimpleNamespace
    from hunt.submit.safety import scheduler as worker
    from hunt.auth.models import User,UserSettings
    from hunt.config import get_settings
    from hunt import config
    from hunt.jobs import models as jobs_models, orchestrator as discovery
    from hunt.submit import orchestrator as preparation
    from hunt.email import sync
    user=SimpleNamespace(id='owner',settings=UserSettings(daily_enabled=True,daily_email_sync=True))
    stale_user=SimpleNamespace(id='owner',settings=UserSettings(daily_enabled=True,daily_revision=1,daily_query='stale'))
    if scenario=='fresh_schedule':user.settings.daily_query='fresh'
    run=SimpleNamespace(id='run',token='token',schedule_revision=0)
    calls=[]
    writes=[]
    heartbeat_ready=False
    original_sleep=asyncio.sleep
    async def fast_sleep(delay): await original_sleep(0 if delay==30 else delay)
    if scenario=='heartbeat_lost': monkeypatch.setattr(asyncio,'sleep',fast_sleep)
    async def user_get(identity): return user
    monkeypatch.setattr(User,'get',user_get)
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(daily_worker_enabled=True,daily_per_source_limit=2000,daily_continuous=False,daily_cycle_timeout_seconds=900))
    async def update(run,fields,**kwargs):
        writes.append(dict(fields))
        return not ((scenario=='lease_lost' and fields.get('phase')=='preparation') or (scenario=='heartbeat_lost' and heartbeat_ready and not fields))
    monkeypatch.setattr(worker,'update_daily_run',update)
    class Query:
        def sort(self,*args):return self
        def limit(self,value):return self
        async def to_list(self):return [SimpleNamespace(id='selected-before-discovery')]
    def find(condition):
        assert condition=={'user_id':'owner','status':'shortlisted'}
        calls.append('snapshot')
        return Query()
    monkeypatch.setattr(jobs_models,'Job',SimpleNamespace(find=find,rank_score=1))
    async def hunt(**kwargs):
        nonlocal heartbeat_ready
        if scenario=='fresh_schedule':assert kwargs['query']=='fresh'
        calls.append('discovery')
        await kwargs['guard']()
        kwargs['source_outcomes']['fixture']='failed' if scenario=='source_failure' else 'ok'
        if scenario=='schedule_changed':user.settings.daily_revision+=1
        if scenario=='heartbeat_lost':
            heartbeat_ready=True
            await asyncio.Event().wait()
        return [SimpleNamespace(id='newly-discovered')]
    async def prepare(**kwargs):
        calls.append('preparation')
        assert kwargs['prepare_only']
        assert kwargs['admitted_job_ids']==['selected-before-discovery']
        await kwargs['guard']()
        return SimpleNamespace(queued_for_review=1,failed=0)
    async def track(**kwargs):
        calls.append('tracking')
        await kwargs['guard']()
        return {'new':2}
    monkeypatch.setattr(discovery,'hunt',hunt)
    monkeypatch.setattr(preparation,'run_daily_submits',prepare)
    monkeypatch.setattr(sync,'sync_user_email',track)
    if scenario in ('schedule_changed','lease_lost','heartbeat_lost'):
        with pytest.raises(asyncio.CancelledError):await asyncio.create_task(worker.execute_daily_run(user,run))
        assert 'preparation' not in calls and 'tracking' not in calls
        assert writes[-1]['state']=='interrupted' and 'active' not in writes[-1]
    else:
        await worker.execute_daily_run(stale_user if scenario=='fresh_schedule' else user,run)
        assert calls==['snapshot','discovery','preparation','tracking']
        assert writes[-1]['active'] is False
        assert writes[-1]['state']==('completed_with_errors' if scenario=='source_failure' else 'completed')
        assert writes[-1]['summary']['synced']==2
        assert writes[-1]['summary']['submitted']==0


@pytest.mark.asyncio
async def test_daily_worker_disabled_and_fair_without_db(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from hunt.submit.safety import scheduler as worker
    from hunt.auth.models import User,UserSettings
    from hunt import config
    settings=SimpleNamespace(daily_worker_enabled=False,daily_poll_seconds=5,daily_continuous=False)
    monkeypatch.setattr(config,'get_settings',lambda:settings)
    calls=[]
    def find(condition):
        assert condition=={'settings.daily_enabled':True}
        class Query:
            async def to_list(self):
                return [SimpleNamespace(id=name,settings=UserSettings(daily_enabled=True,daily_hour_ist=0)) for name in ('blocked','eligible')]
        calls.append('users')
        return Query()
    monkeypatch.setattr(User,'find',find)
    stop=asyncio.Event()
    await worker.daily_worker(stop)
    assert calls==[]
    settings.daily_worker_enabled=True
    async def claim(owner,date,revision):
        calls.append(owner)
        return None if owner=='blocked' else SimpleNamespace(id='run')
    async def execute(user,run):
        calls.append('executed')
        stop.set()
    async def recover(user,date,**kwargs):return None
    monkeypatch.setattr(worker,'recover_daily_run',recover)
    monkeypatch.setattr(worker,'claim_daily_run',claim)
    monkeypatch.setattr(worker,'execute_daily_run',execute)
    await worker.daily_worker(stop)
    assert calls==['users','blocked','eligible','executed']


def test_provider_transport_bounds_without_db(monkeypatch):
    from types import SimpleNamespace
    from hunt.llm import gemini
    from hunt.email import gmail_client
    options=[]
    class Model:
        def generate_content(self,*args,**kwargs):
            options.append(kwargs['request_options'])
            return SimpleNamespace(text='{}')
    monkeypatch.setattr(gemini,'_ensure_configured',lambda:None)
    monkeypatch.setattr(gemini,'get_settings',lambda:SimpleNamespace(gemini_model_fast='fake',gemini_model_deep='fake'))
    monkeypatch.setattr(gemini.genai,'GenerativeModel',lambda name:Model())
    assert gemini.extract_json_fast('fixture')=={}
    assert gemini.extract_json_deep('fixture','fixture')=={}
    assert options==[{'timeout':60,'retry':None}]*2
    http_seen=[]
    def authorized(creds,http):
        assert http.timeout==60
        http_seen.append(http)
        return http
    monkeypatch.setattr(gmail_client,'AuthorizedHttp',authorized)
    request=SimpleNamespace(execute=lambda:{'messages':[]})
    messages=SimpleNamespace(list=lambda **kwargs:request)
    service=SimpleNamespace(users=lambda:SimpleNamespace(messages=lambda:messages))
    def build(*args,**kwargs):
        assert 'credentials' not in kwargs and kwargs['http'] is http_seen[0]
        return service
    monkeypatch.setattr(gmail_client,'build',build)
    assert gmail_client.fetch_recent(SimpleNamespace())==[]

@pytest.mark.asyncio
async def test_daily_lifespan_shutdown_without_db(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from fastapi import FastAPI
    from hunt import main
    from hunt.submit.safety import scheduler
    from hunt.submit.safety import blacklist
    calls=[]
    async def init(models):pass
    async def close():calls.append('mongo_closed')
    async def seed():return 0
    async def worker(stop):
        calls.append('worker_started')
        try:await asyncio.Event().wait()
        finally:
            assert stop.is_set()
            calls.append('worker_stopped')
    monkeypatch.setattr(main,'init_db',init)
    monkeypatch.setattr(main,'close_db',close)
    monkeypatch.setattr(main,'get_settings',lambda:SimpleNamespace(daily_worker_enabled=True))
    monkeypatch.setattr(blacklist,'seed_global_blacklist',seed)
    monkeypatch.setattr(scheduler,'daily_worker',worker)
    app=FastAPI()
    async with main.lifespan(app):
        await asyncio.sleep(0)
        assert not app.state.daily_worker_task.done()
    assert calls==['worker_started','worker_stopped','mongo_closed']


@pytest.mark.asyncio
async def test_daily_worker_execution_real_mongo(app,monkeypatch):
    from hunt.auth.models import User,UserSettings
    from hunt.jobs.models import Job
    from hunt.submit.models import ResumePacketReview,DailyRun
    from hunt.submit.safety import scheduler
    from hunt.jobs import orchestrator as discovery
    from hunt.submit import orchestrator as prep
    from hunt.config import get_settings
    from tests.test_submit_orchestrator import _make_job,_make_tailored_artifact
    user=User(email='daily-worker@fixture.co',settings=UserSettings(daily_enabled=True,daily_prepare_limit=2))
    await user.insert()
    selected=await _make_job(str(user.id),'naukri','Work Fixture','daily-selected')
    other=await _make_job('other','naukri','Other Fixture','daily-other')
    async def hunt(**kwargs):
        await kwargs['guard']()
        job=await _make_job(str(user.id),'naukri','Work Fixture','daily-new')
        job.status='discovered'
        await job.save()
        kwargs['source_outcomes']['fixture']='ok'
        return [job]
    async def tailor(**kwargs):
        assert kwargs['job_id']==str(selected.id)
        return await _make_tailored_artifact(kwargs['user_id'],kwargs['job_id'])
    async def pdf(artifact):
        assert artifact.job_id==str(selected.id)
    async def forbidden(*args,**kwargs):raise AssertionError('worker must not open browser or bypass review')
    monkeypatch.setattr(discovery,'hunt',hunt)
    monkeypatch.setattr(prep,'tailor_with_critic',tailor)
    monkeypatch.setattr(prep,'ensure_resume_pdf',pdf)
    monkeypatch.setattr(prep,'is_active',lambda name:(True,''))
    monkeypatch.setattr(prep,'platform_phase',forbidden)
    monkeypatch.setattr(prep,'_execute_packet',forbidden)
    settings=get_settings()
    monkeypatch.setattr(settings,'daily_worker_enabled',True)
    run=await scheduler.claim_daily_run(str(user.id),'2026-10-01',0)
    await scheduler.execute_daily_run(user,run)
    persisted=await DailyRun.get(run.id)
    assert persisted.state=='completed' and not persisted.active
    assert persisted.summary['discovered']==1 and persisted.summary['queued_for_review']==1
    reviews=await ResumePacketReview.find({'user_id':str(user.id)}).to_list()
    assert len(reviews)==1 and reviews[0].job_id==str(selected.id) and reviews[0].status=='pending'
    assert await scheduler.claim_daily_run(str(user.id),'2026-10-01',0) is None

@pytest.mark.asyncio
@pytest.mark.parametrize('scenario',['same_day','old_day','race','no_safe_run','disabled'])
async def test_daily_preprovider_recovery_without_db(monkeypatch,scenario):
    from types import SimpleNamespace
    from hunt.auth.models import User,UserSettings
    from hunt.submit.models import DailyRun
    from hunt.submit.safety import scheduler
    from hunt import config
    now=datetime(2026,10,1,tzinfo=timezone.utc)
    user=SimpleNamespace(id='owner',settings=UserSettings(daily_enabled=scenario!='disabled',daily_revision=2))
    old=SimpleNamespace(id='run',date_ist='2026-09-30' if scenario=='old_day' else '2026-10-01',token='old',phase='snapshot')
    writes=[]
    async def get_user(identity):return user
    async def find(condition):
        assert condition['phase']=={'$in':['claimed','snapshot']}
        assert condition['lease_expires_at']=={'$lte':now}
        assert condition['user_id']=='owner' and condition['active']
        return None if scenario=='no_safe_run' else old
    async def update(condition,mutation):
        assert condition['token']=='old' and condition['phase']=='snapshot' and condition['_id']=='run'
        writes.append(mutation['$set'])
        return SimpleNamespace(modified_count=int(scenario!='race'))
    async def get_run(identity):return SimpleNamespace(token=writes[-1]['token'],schedule_revision=2)
    monkeypatch.setattr(User,'get',get_user)
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(daily_worker_enabled=True,daily_per_source_limit=2000,daily_continuous=False,daily_cycle_timeout_seconds=900))
    monkeypatch.setattr(DailyRun,'find_one',find)
    monkeypatch.setattr(DailyRun,'get_motor_collection',lambda:SimpleNamespace(update_one=update))
    monkeypatch.setattr(DailyRun,'get',get_run)
    recovered=await scheduler.recover_daily_run(user,'2026-10-01',now=now)
    assert (recovered is not None)==(scenario=='same_day')
    if scenario=='same_day':
        assert recovered.token!='old' and writes[0]['lease_expires_at']>now
        assert writes[0]['summary']=={} and writes[0]['error'] is None
    if scenario=='old_day':assert writes[0]['state']=='missed' and not writes[0]['active']
    if scenario in ('disabled','no_safe_run'):assert writes==[]

@pytest.mark.asyncio
async def test_daily_recovery_race_real_mongo(app,monkeypatch):
    import asyncio
    from hunt.auth.models import User,UserSettings
    from hunt.submit.models import DailyRun
    from hunt.submit.safety import scheduler
    from hunt.jobs import orchestrator as discovery
    from hunt.config import get_settings
    user=User(email='recovery@fixture.co',settings=UserSettings(daily_enabled=True))
    await user.insert()
    monkeypatch.setattr(get_settings(),'daily_worker_enabled',True)
    now=datetime.now(timezone.utc)
    date=now.astimezone(scheduler._IST_TZ).date().isoformat()
    old=DailyRun(user_id=str(user.id),date_ist=date,schedule_revision=0,token='old-token',phase='snapshot',lease_expires_at=now-timedelta(seconds=1))
    await old.insert()
    original_find=DailyRun.find_one
    ready=asyncio.Event()
    reads=0
    async def barrier_find(condition, **kwargs):
        nonlocal reads
        row=await original_find(condition, **kwargs)
        if 'lease_expires_at' not in condition:
            return row
        reads+=1
        if reads==2:ready.set()
        await asyncio.wait_for(ready.wait(), timeout=10)
        return row
    monkeypatch.setattr(DailyRun,'find_one',barrier_find)
    recovered=await asyncio.gather(*(scheduler.recover_daily_run(user,date,now=now) for _ in range(2)))
    assert sum(row is not None for row in recovered)==1
    current=await DailyRun.get(old.id)
    assert current.token!='old-token' and current.phase=='claimed' and current.active
    calls=[]
    async def forbidden(**kwargs):
        calls.append('source')
        raise AssertionError('old worker must never invoke sources')
    monkeypatch.setattr(discovery,'hunt',forbidden)
    with pytest.raises(asyncio.CancelledError):await scheduler.execute_daily_run(user,old)
    assert calls==[]
    current=await DailyRun.get(old.id)
    assert current.token!='old-token' and current.state=='running'
    monkeypatch.setattr(DailyRun,'find_one',original_find)
    await DailyRun.get_motor_collection().update_one({'_id':old.id},{'$set':{'phase':'preparation','lease_expires_at':now-timedelta(seconds=1)}})
    assert await scheduler.recover_daily_run(user,date,now=now) is None



def test_cycle_key_daily_vs_continuous_without_db():
    from hunt.submit.safety.scheduler import cycle_key
    local=datetime(2026,11,6,14,7,tzinfo=timezone.utc)
    assert cycle_key(local,False)=='2026-11-06'
    assert cycle_key(local,True)=='2026-11-06T14:07'


@pytest.mark.asyncio
async def test_continuous_worker_retires_expired_and_claims_minute_cycles_without_db(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from hunt.submit.safety import scheduler as worker
    from hunt.auth.models import User,UserSettings
    from hunt import config
    settings=SimpleNamespace(daily_worker_enabled=True,daily_poll_seconds=5,daily_continuous=True)
    monkeypatch.setattr(config,'get_settings',lambda:settings)
    class Query:
        async def to_list(self):
            # The daily hour is still in the future: continuous mode ignores it.
            return [SimpleNamespace(id='u1',settings=UserSettings(daily_enabled=True,daily_hour_ist=23,daily_minute_ist=59))]
    monkeypatch.setattr(User,'find',lambda condition:Query())
    calls=[]
    async def retire(user_id,**kwargs):calls.append(('retire',user_id))
    async def recover(*args,**kwargs):raise AssertionError('continuous mode never replays a cycle')
    async def claim(owner,key,revision):
        calls.append(('claim',owner,len(key)))
        return SimpleNamespace(id='run')
    stop=asyncio.Event()
    async def execute(user,run):
        calls.append(('execute',user.id));stop.set()
    monkeypatch.setattr(worker,'retire_expired_runs',retire)
    monkeypatch.setattr(worker,'recover_daily_run',recover)
    monkeypatch.setattr(worker,'claim_daily_run',claim)
    monkeypatch.setattr(worker,'execute_daily_run',execute)
    await worker.daily_worker(stop)
    assert calls==[('retire','u1'),('claim','u1',len('2026-11-06T14:07')),('execute','u1')]


@pytest.mark.asyncio
async def test_retire_and_auto_shortlist_queries_without_db(monkeypatch):
    from types import SimpleNamespace
    from hunt.submit.models import DailyRun
    from hunt.jobs.models import Job
    from hunt.submit.safety import scheduler
    now=datetime(2026,11,6,tzinfo=timezone.utc)
    seen=[]
    async def update_many(condition,mutation):
        seen.append((condition,mutation));return SimpleNamespace(modified_count=2)
    monkeypatch.setattr(DailyRun,'get_motor_collection',lambda:SimpleNamespace(update_many=update_many))
    assert await scheduler.retire_expired_runs('u1',now=now)==2
    assert seen[0][0]=={'user_id':'u1','active':True,'lease_expires_at':{'$lte':now}}
    assert seen[0][1]['$set']['active'] is False and seen[0][1]['$set']['state']=='interrupted'
    picks=[SimpleNamespace(id='a',company='Foo',source='lever',url='https://jobs.lever.co/foo/1'),SimpleNamespace(id='b',company='Bar',source='ashby',url='https://jobs.ashbyhq.com/bar/2')]
    from hunt.submit.safety import blacklist
    async def no_prefixes(user_id):return []
    monkeypatch.setattr(blacklist,'blacklist_prefixes',no_prefixes)
    class Find:
        def sort(self,*a):return self
        def limit(self,n):
            assert n==20;return self
        async def to_list(self):return picks
    def find(condition):
        seen.append(condition);return Find()
    monkeypatch.setattr(Job,'find',find)
    from hunt.submit import orchestrator
    async def attempted(user_id):return ['settled']
    monkeypatch.setattr(orchestrator,'_attempted_job_ids',attempted)
    async def count_documents(condition):
        assert condition=={'user_id':'u1','status':'shortlisted','_id':{'$nin':['settled']}};return counts.pop(0)
    counts=[30,50]
    monkeypatch.setattr(Job,'get_motor_collection',lambda:SimpleNamespace(update_many=update_many,count_documents=count_documents))
    assert await scheduler.auto_shortlist('u1',50)==2
    assert seen[1]=={'user_id':'u1','status':'discovered'}
    assert seen[2][0]=={'_id':{'$in':['a','b']},'user_id':'u1','status':'discovered'}
    assert seen[2][1]=={'$set':{'status':'shortlisted'}}
    assert await scheduler.auto_shortlist('u1',50)==0   # full shortlist: nothing promoted
    assert len(seen)==3


def test_continuous_discovery_runs_at_most_once_per_interval(monkeypatch):
    from types import SimpleNamespace
    from hunt import config
    from hunt.submit.safety import scheduler
    now=datetime(2026,11,7,6,0,tzinfo=timezone.utc)
    monkeypatch.setattr(scheduler,'_last_discovery',{})
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(daily_continuous=True,daily_discovery_minutes=30))
    assert scheduler.discovery_due('u1',now)
    scheduler._last_discovery['u1']=now
    assert not scheduler.discovery_due('u1',now+timedelta(minutes=29))
    assert scheduler.discovery_due('u1',now+timedelta(minutes=30))
    assert scheduler.discovery_due('u2',now)
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(daily_continuous=False,daily_discovery_minutes=30))
    assert scheduler.discovery_due('u1',now+timedelta(minutes=1))   # daily mode always discovers


@pytest.mark.asyncio
async def test_auto_shortlist_skips_blacklisted_and_unsupported_without_deleting(monkeypatch):
    from types import SimpleNamespace
    from hunt.jobs.models import Job
    from hunt.submit import orchestrator
    from hunt.submit.safety import blacklist, scheduler
    def job(i, company, source, url):
        return SimpleNamespace(id=i, company=company, source=source, url=url, title='ML Engineer')
    pages = [
        [job('a', 'OpenAI', 'greenhouse', 'https://job-boards.greenhouse.io/openai/jobs/1'),
         job('b', 'Acme', 'remotive', 'https://acme.example/careers/7')],
        [job('c', 'Foo', 'lever', 'https://jobs.lever.co/foo/2'),
         job('d', 'Bar', 'greenhouse', 'https://www.bar.example/jobs?gh_jid=99')],   # unprobed gh_jid link: undecided, kept
        [job('e', 'Baz', 'ashby', 'https://jobs.ashbyhq.com/baz/3')],
    ]
    queries, marks, limits = [], [], []
    class Find:
        def __init__(self, condition): queries.append(condition)
        def sort(self, *a): return self
        def limit(self, n): limits.append(n); return self
        async def to_list(self): return pages.pop(0)
    async def update_many(condition, mutation):
        marks.append((condition, mutation)); return SimpleNamespace(modified_count=len(condition['_id']['$in']))
    async def count_documents(condition): return 0
    async def attempted(user_id): return []
    async def prefixes(user_id): return [blacklist.normalize('OpenAI')]
    monkeypatch.setattr(Job, 'find', Find)
    monkeypatch.setattr(Job, 'get_motor_collection', lambda: SimpleNamespace(update_many=update_many, count_documents=count_documents))
    monkeypatch.setattr(orchestrator, '_attempted_job_ids', attempted)
    monkeypatch.setattr(blacklist, 'blacklist_prefixes', prefixes)
    assert await scheduler.auto_shortlist('u1', 2) == 2
    # blacklisted and unsupported jobs are marked (never deleted) so the next cycle does not reselect them
    assert marks[0] == ({'_id': {'$in': ['a']}, 'user_id': 'u1', 'status': 'discovered'},
                        {'$set': {'status': 'skipped_blacklisted'}})
    assert marks[1] == ({'_id': {'$in': ['b']}, 'user_id': 'u1', 'status': 'discovered'},
                        {'$set': {'status': 'skipped_unsupported_ats'}})
    assert marks[2][0]['_id'] == {'$in': ['c', 'd']} and marks[2][1] == {'$set': {'status': 'shortlisted'}}
    assert queries[0] == {'user_id': 'u1', 'status': 'discovered'}
    assert queries[1]['_id'] == {'$nin': ['a', 'b']}
    assert limits[0] == 2 and len(marks) == 3 and len(queries) == 2


def test_matches_blacklist_is_the_prefix_rule_of_is_blacklisted():
    from hunt.submit.safety.blacklist import matches_blacklist, normalize
    prefixes = [normalize('Anthropic'), normalize('Snowflake')]
    assert matches_blacklist(prefixes, 'Anthropic, PBC') and matches_blacklist(prefixes, 'SNOWFLAKE Inc.')
    assert not matches_blacklist(prefixes, 'Acme Anthropic') and not matches_blacklist(prefixes, '')
