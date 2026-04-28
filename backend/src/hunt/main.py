from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hunt.config import get_settings
from hunt.db import close_db, init_db
from hunt.logging import configure_logging, log


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    # document models will be added as we build them
    from hunt.auth.models import Session, User  # noqa: WPS433

    await init_db([User, Session])
    log.info("app_started")
    yield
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
    async def health():
        return {"status": "ok"}

    from hunt.auth.router import router as auth_router  # noqa: WPS433

    app.include_router(auth_router, prefix="/auth", tags=["auth"])

    return app


app = create_app()
