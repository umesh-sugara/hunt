"""Per-platform active-hours windowing.

Indian platforms (Naukri, Foundit, Indeed-IN) check time-of-day in IST
(India Standard Time = UTC+5:30) to mimic plausible human activity windows.

LinkedIn deserves the tightest window because its detection is the sharpest:
the human pattern is "check during work hours, in two short bursts."

Global platforms (Wellfound) accept submissions 24/7.

Returns `(is_active, reason)`. `reason` is the string code stored on
Application.skip_reason when the platform is outside its window.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

# IST is UTC+5:30
_IST_OFFSET = timedelta(hours=5, minutes=30)
_IST_TZ = timezone(_IST_OFFSET, name="IST")


# Windows are *closed-open* intervals [start, end) in the platform's local TZ.
# Each entry: (start_time, end_time, tz)
ACTIVE_HOURS: dict[str, list[tuple[time, time, timezone]]] = {
    "workday": [(time(8, 0), time(22, 0), _IST_TZ)],
    # Company-hosted ATS forms: no account of the user's to protect, and global employers read them in
    # their own daytime, so they run 24/7 (Umesh, 2026-11-07). Daily caps still apply.
    "greenhouse": [(time(0, 0), time(23, 59, 59, 999999), timezone.utc)],
    "lever": [(time(0, 0), time(23, 59, 59, 999999), timezone.utc)],
    "ashby": [(time(0, 0), time(23, 59, 59, 999999), timezone.utc)],
    "linkedin_easy_apply": [
        (time(9, 0), time(11, 0), _IST_TZ),
        (time(14, 0), time(16, 0), _IST_TZ),
    ],
    "naukri": [
        (time(9, 0), time(21, 0), _IST_TZ),
    ],
    "foundit": [
        (time(9, 0), time(21, 0), _IST_TZ),
    ],
    "indeed": [
        (time(8, 0), time(22, 0), _IST_TZ),
    ],
    # Wellfound: global, 24/7
    "wellfound": [
        (time(0, 0), time(23, 59, 59, 999999), timezone.utc),
    ],
}


def _in_window(local_time: time, start: time, end: time) -> bool:
    """Inclusive-lower, exclusive-upper check, handling wrap-past-midnight."""
    if start <= end:
        return start <= local_time < end
    # window wraps midnight (e.g. 22:00 -> 02:00)
    return local_time >= start or local_time < end


def is_active(platform: str, now_utc: datetime | None = None) -> tuple[bool, str]:
    """Return (allowed, reason) for the given platform at the given UTC time."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    windows = ACTIVE_HOURS.get(platform)
    if windows is None:
        return False, "unknown_platform"

    for start, end, tz in windows:
        local_now = now_utc.astimezone(tz).time()
        if _in_window(local_now, start, end):
            return True, ""

    return False, "outside_active_hours"


async def claim_daily_run(user_id: str, date_ist: str, schedule_revision: int, *, now: datetime | None = None):
    """Insertion-only admission; uncertain or expired active work is never replayed."""
    from uuid import uuid4
    from pymongo.errors import DuplicateKeyError
    from hunt.submit.models import DailyRun
    now = now or datetime.now(timezone.utc)
    run = DailyRun(user_id=user_id, date_ist=date_ist, schedule_revision=schedule_revision,
        token=uuid4().hex, lease_expires_at=now + timedelta(seconds=120))
    try:
        await run.insert()
    except DuplicateKeyError:
        return None
    return run


def cycle_key(local: datetime, continuous: bool) -> str:
    """Admission key: one run per IST day, or (continuous mode) one cycle per IST minute."""
    return local.strftime("%Y-%m-%dT%H:%M") if continuous else local.date().isoformat()


async def retire_expired_runs(user_id: str, *, now: datetime | None = None) -> int:
    """Continuous mode: close any expired cycle instead of replaying it. The next cycle starts
    fresh; per-job Application claims already stop a job from being submitted twice."""
    from hunt.submit.models import DailyRun
    now = now or datetime.now(timezone.utc)
    result = await DailyRun.get_motor_collection().update_many(
        {"user_id": user_id, "active": True, "lease_expires_at": {"$lte": now}},
        {"$set": {"active": False, "state": "interrupted", "phase": "finished",
                  "error": "lease_expired", "finished_at": now}},
    )
    return result.modified_count


_last_discovery: dict[str, datetime] = {}


def discovery_due(user_id: str, now: datetime | None = None) -> bool:
    """Continuous cycles run every minute; re-reading every job board that often is waste, so discovery
    runs at most once per DAILY_DISCOVERY_MINUTES per user (process-local; a restart discovers at once)."""
    from hunt.config import get_settings
    settings = get_settings()
    if not settings.daily_continuous or settings.daily_discovery_minutes == 0:
        return True
    now = now or datetime.now(timezone.utc)
    last = _last_discovery.get(user_id)
    return last is None or now - last >= timedelta(minutes=settings.daily_discovery_minutes)


_SHORTLIST_MAX_PAGES = 40


async def auto_shortlist(user_id: str, limit: int) -> int:
    """Continuous auto-submit: top the shortlist up to `limit` with the best-ranked new jobs, so no human
    shortlisting is needed and an idle cycle never grows the queue.
    Jobs the submit path would only skip never take a slot: a blacklisted company (same matcher as the
    submit path) is marked `skipped_blacklisted`, and a job whose URL no submitter can take (not a hosted
    ATS or supported board; gh_jid / grnh.se links stay undecided without a network probe) is marked
    `skipped_unsupported_ats`. Both are marked, never deleted, so no cycle reselects them; ranking order
    is otherwise unchanged."""
    from hunt.jobs.models import Job
    from hunt.submit.orchestrator import (
        SUBMITTER_REGISTRY, _attempted_job_ids, disabled_platforms, preresolve_submit_url_checked,
        resolve_submit_platform,
    )
    from hunt.submit.safety import blacklist
    collection = Job.get_motor_collection()
    settled = await _attempted_job_ids(user_id)   # shortlisted but finished: they must not hold a slot
    room = limit - await collection.count_documents({"user_id": user_id, "status": "shortlisted", "_id": {"$nin": settled}})
    if room <= 0:
        return 0
    prefixes = await blacklist.blacklist_prefixes(user_id)
    off = disabled_platforms()
    chosen: list = []
    seen: list = []
    for _ in range(_SHORTLIST_MAX_PAGES):
        condition = {"user_id": user_id, "status": "discovered"}
        if seen:
            condition["_id"] = {"$nin": list(seen)}
        wanted = room - len(chosen)
        picks = await Job.find(condition).sort(-Job.rank_score).limit(wanted).to_list()
        if not picks:
            break
        blocked: list = []
        unsupported: list = []
        for job in picks:
            seen.append(job.id)
            if blacklist.matches_blacklist(prefixes, job.company):
                blocked.append(job.id)
                continue
            url, definite = await preresolve_submit_url_checked(job, cached_only=True)
            platform = resolve_submit_platform(job.source, url)
            if platform in off:   # switched off: leave it discovered so turning the platform on can take it
                continue
            if definite and SUBMITTER_REGISTRY.get(platform) is None:
                unsupported.append(job.id)
                continue
            chosen.append(job.id)
        for ids, reason in ((blocked, "skipped_blacklisted"), (unsupported, "skipped_unsupported_ats")):
            if ids:
                await collection.update_many(
                    {"_id": {"$in": ids}, "user_id": user_id, "status": "discovered"}, {"$set": {"status": reason}},
                )
        if len(chosen) >= room or len(picks) < wanted:   # full, or the discovered pool is exhausted
            break
    if not chosen:
        return 0
    result = await collection.update_many(
        {"_id": {"$in": chosen}, "user_id": user_id, "status": "discovered"},
        {"$set": {"status": "shortlisted"}},
    )
    return result.modified_count


async def update_daily_run(run, fields: dict, *, now: datetime | None = None, renew: bool = False) -> bool:
    """Fence phase/completion writes; expired ownership cannot be revived."""
    from hunt.submit.models import DailyRun
    allowed = {"phase", "state", "summary", "error", "finished_at", "active"}
    if not fields.keys() <= allowed:
        raise ValueError("invalid daily run update fields")
    now = now or datetime.now(timezone.utc)
    changes = dict(fields)
    if renew:
        changes["lease_expires_at"] = now + timedelta(seconds=120)
    result = await DailyRun.get_motor_collection().update_one(
        {"_id": run.id, "token": run.token, "active": True, "lease_expires_at": {"$gt": now}},
        {"$set": changes},
    )
    return result.matched_count == 1

async def execute_daily_run(user, run):
    """Run discovery/preparation/tracking. Only continuous auto-submit cycles (DAILY_CONTINUOUS +
    SUBMIT_MODE=auto_submit) shortlist and submit; otherwise no employer browser is entered."""
    import asyncio
    from hunt.auth.models import User
    from hunt.config import get_settings
    from hunt.jobs.models import Job
    from hunt.jobs.orchestrator import hunt
    from hunt.jobs.sources.ats_boards import AshbyBoardSource, GreenhouseBoardSource, LeverBoardSource
    from hunt.jobs.sources.remotive import RemotiveSource
    from hunt.jobs.sources.linkedin_public import LinkedinPublicSource
    from hunt.submit.orchestrator import run_daily_submits
    from hunt.email.sync import sync_user_email
    from hunt.submit.models import SubmitMode
    from hunt.submit.platforms._shared import current_submit_mode
    settings = get_settings()
    live = settings.daily_continuous and current_submit_mode() == SubmitMode.AUTO_SUBMIT
    owner_task = asyncio.current_task()
    summary = {}
    async def guard():
        current = await User.get(user.id)
        if (not get_settings().daily_worker_enabled or current is None
            or not current.settings.daily_enabled
            or current.settings.daily_revision != run.schedule_revision
            or not await update_daily_run(run, {}, renew=True)):
            raise asyncio.CancelledError('daily ownership lost or schedule changed')
    async def heartbeat():
        try:
            while True:
                await asyncio.sleep(30)
                await guard()
        except (Exception, asyncio.CancelledError):
            if owner_task and not asyncio.current_task().cancelling():
                owner_task.cancel()
    async def stage(name):
        await guard()
        if not await update_daily_run(run, {'phase':name,'summary':summary}, renew=True):
            raise asyncio.CancelledError('daily lease lost')
    heartbeat_task = asyncio.create_task(heartbeat())
    try:
        async with asyncio.timeout(settings.daily_cycle_timeout_seconds):
            user = await User.get(user.id)
            if user is None or user.settings.daily_revision != run.schedule_revision:
                raise asyncio.CancelledError('claimed schedule revision changed')
            await stage('snapshot')
            if live:
                summary['shortlisted'] = await auto_shortlist(str(user.id), user.settings.daily_prepare_limit)
            query = {'user_id':str(user.id),'status':'shortlisted'}
            if live:
                from hunt.submit.orchestrator import _attempted_job_ids
                query['_id'] = {'$nin': await _attempted_job_ids(str(user.id))}
            selected = await Job.find(query).sort(-Job.rank_score).limit(user.settings.daily_prepare_limit).to_list()
            ids = [str(job.id) for job in selected]
            if live:
                # Submit before discovery so a slow first discovery can never starve submissions.
                await stage('submission')
                done = await run_daily_submits(user_id=str(user.id),target_total_today=user.settings.daily_prepare_limit,
                    admitted_job_ids=ids,guard=guard)
                summary.update(submitted=done.submitted,prepared=done.prepared,queued_for_review=done.queued_for_review,
                    failed=done.failed,captcha_paused=sorted(done.captcha_paused or set()))
            if discovery_due(str(user.id)):
                await stage('discovery')
                factories = {'remotive':RemotiveSource,'linkedin':LinkedinPublicSource,'greenhouse':GreenhouseBoardSource,
                    'lever':LeverBoardSource,'ashby':AshbyBoardSource}
                sources = [factories[name]() for name in user.settings.daily_sources if name in factories]
                outcomes = {}
                jobs = await hunt(user_id=str(user.id),sources=sources,query=user.settings.daily_query,
                    per_source_limit=get_settings().daily_per_source_limit,guard=guard,source_outcomes=outcomes)
                _last_discovery[str(user.id)] = datetime.now(timezone.utc)
                summary['discovered'] = len(jobs)
                summary['source_failures'] = sum(value=='failed' for value in outcomes.values())
            if not live:
                await stage('preparation')
                prepared = await run_daily_submits(user_id=str(user.id),target_total_today=user.settings.daily_prepare_limit,
                    prepare_only=True,admitted_job_ids=ids,guard=guard)
                summary.update(queued_for_review=prepared.queued_for_review,failed=prepared.failed,submitted=0,prepared=0)
            if user.settings.daily_email_sync:
                await stage('tracking')
                tracked = await sync_user_email(user_id=str(user.id),max_results=20,guard=guard)
                summary['synced'] = tracked.get('new',tracked.get('synced',0))
                summary['tracking_unavailable'] = int('reason' in tracked)
            await guard()
            state = 'completed_with_errors' if any(summary.get(key,0) for key in ('source_failures','failed','tracking_unavailable')) else 'completed'
            if not await update_daily_run(run, {'state':state,'phase':'finished','summary':summary,
                'active':False,'finished_at':datetime.now(timezone.utc)}):
                raise asyncio.CancelledError('daily completion ownership lost')
    except asyncio.CancelledError:
        await update_daily_run(run, {'state':'interrupted','error':'cancelled','summary':summary})
        raise
    except Exception as exc:
        await update_daily_run(run, {'state':'interrupted','error':type(exc).__name__,'summary':summary})
    finally:
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task,return_exceptions=True)


async def recover_daily_run(user, date_ist: str, *, now: datetime | None = None):
    """Recover only expired phases that have never entered a provider pipeline."""
    from uuid import uuid4
    from hunt.auth.models import User
    from hunt.config import get_settings
    from hunt.submit.models import DailyRun
    current = await User.get(user.id)
    if not get_settings().daily_worker_enabled or current is None or not current.settings.daily_enabled:
        return None
    now = now or datetime.now(timezone.utc)
    condition = {"user_id": str(user.id), "active": True, "lease_expires_at": {"$lte": now},
        "phase": {"$in": ["claimed", "snapshot"]}, "date_ist": {"$lte": date_ist}}
    old = await DailyRun.find_one(condition)
    if old is None:
        return None
    changes = {"token": uuid4().hex, "error": None, "summary": {}}
    if old.date_ist == date_ist:
        changes.update(state="running", phase="claimed", schedule_revision=current.settings.daily_revision,
            lease_expires_at=now + timedelta(seconds=120), finished_at=None)
    else:
        changes.update(state="missed", phase="finished", active=False, finished_at=now)
    result = await DailyRun.get_motor_collection().update_one(
        {**condition, "_id": old.id, "token": old.token, "phase": old.phase, "date_ist": old.date_ist},
        {"$set": changes},
    )
    if result.modified_count != 1 or old.date_ist != date_ist:
        return None
    return await DailyRun.get(old.id)


async def daily_worker(stop):
    import asyncio
    from hunt.auth.models import User
    from hunt.config import get_settings
    from hunt.logging import log
    while not stop.is_set():
        settings=get_settings()
        if not settings.daily_worker_enabled:
            return
        try:
            now=datetime.now(timezone.utc)
            local=now.astimezone(_IST_TZ)
            users=await User.find({'settings.daily_enabled':True}).to_list()
            for user in users:
                if stop.is_set(): return
                continuous=settings.daily_continuous
                if not continuous and (local.hour,local.minute)<(user.settings.daily_hour_ist,user.settings.daily_minute_ist): continue
                key=cycle_key(local,continuous)
                if continuous:
                    await retire_expired_runs(str(user.id),now=now)
                    run=None
                else:
                    run=await recover_daily_run(user,key,now=now)
                if run is None:
                    run=await claim_daily_run(str(user.id),key,user.settings.daily_revision)
                if run is None: continue
                try:
                    await asyncio.create_task(execute_daily_run(user,run))
                except asyncio.CancelledError:
                    if asyncio.current_task().cancelling(): raise
                break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning('daily_worker_failed',error=type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(),timeout=settings.daily_poll_seconds)
        except asyncio.TimeoutError:
            pass
