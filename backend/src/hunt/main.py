from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hunt.config import get_settings
from hunt.db import close_db, init_db
from hunt.logging import configure_logging, log


def document_models() -> list:
    """Every Beanie document model; shared by the API and the one-shot cloud runner."""
    from hunt.apply.models import TailoredArtifact
    from hunt.auth.models import Session, User
    from hunt.coach.models import CoachSession
    from hunt.cockpit.models import AgentEvent
    from hunt.email.models import EmailAccount, EmailMessage, Interview
    from hunt.jobs.models import Job
    from hunt.submit.models import (
        Application,
        CompanyBlacklist,
        DailyRun,
        KillSwitchFlag,
        RateLimitState,
        ResumePacketReview,
    )

    return [
        User, Session, Job, TailoredArtifact, EmailAccount, EmailMessage, Interview, CoachSession,
        AgentEvent, Application, DailyRun, CompanyBlacklist, RateLimitState, KillSwitchFlag,
        ResumePacketReview,
    ]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    await init_db(document_models())

    from hunt.submit.safety.blacklist import seed_global_blacklist

    seeded = await seed_global_blacklist()
    if seeded:
        log.info("blacklist_seeded", inserted=seeded)

    log.info("app_started")
    stop = asyncio.Event()
    worker = None
    if get_settings().daily_worker_enabled:
        from hunt.submit.safety.scheduler import daily_worker
        worker = asyncio.create_task(daily_worker(stop))
    _app.state.daily_worker_task = worker
    try:
        yield
    finally:
        stop.set()
        if worker:
            worker.cancel()
            await asyncio.wait({worker}, timeout=5)
        await close_db()
    log.info("app_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="HUNT", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    from hunt.auth.router import router as auth_router

    app.include_router(auth_router, prefix="/auth", tags=["auth"])

    from hunt.persona.router import router as persona_router

    app.include_router(persona_router, prefix="/persona", tags=["persona"])

    from hunt.jobs.router import router as jobs_router

    app.include_router(jobs_router, prefix="/jobs", tags=["jobs"])

    from hunt.apply.router import router as apply_router

    app.include_router(apply_router, prefix="/apply", tags=["apply"])

    from hunt.email.router import email_router, interviews_router

    app.include_router(email_router, prefix="/email", tags=["email"])
    app.include_router(interviews_router, prefix="/interviews", tags=["interviews"])

    from hunt.coach.router import router as coach_router

    app.include_router(coach_router, prefix="/coach", tags=["coach"])

    from hunt.reflect.router import router as reflect_router

    app.include_router(reflect_router, prefix="/reflections", tags=["reflections"])

    from hunt.cockpit.router import router as cockpit_router

    app.include_router(cockpit_router, prefix="/cockpit", tags=["cockpit"])

    from hunt.submit.router import router as submit_router

    app.include_router(submit_router, prefix="/submit", tags=["submit"])

    return app


app = create_app()
