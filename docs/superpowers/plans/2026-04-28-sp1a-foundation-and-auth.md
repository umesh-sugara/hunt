# SP-1A — Foundation + Auth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the HUNT project foundation: monorepo layout, Dockerized FastAPI backend connected to user-hosted MongoDB, an authentication system with email + password + sessions, and a minimal Next.js frontend with a working `/auth` screen. End state: a user can sign up, log in, hit `/auth/me`, log out, and the session persists across reloads.

**Architecture:** Python 3.11 FastAPI backend with Motor + Beanie ODM against MongoDB; bcrypt password hashing; HMAC-signed JWT session tokens stored in `sessions` collection (TTL-indexed); httpOnly secure cookies. Next.js 15 frontend with Tailwind, custom oklch palette, serif display fonts, TanStack Query for the API client. Docker Compose runs both services.

**Tech Stack:** Python 3.11, FastAPI, Motor (async MongoDB driver), Beanie (ODM), bcrypt, PyJWT, Pydantic v2, pytest, pytest-asyncio. Next.js 15 (App Router), React 19, Tailwind CSS, TanStack Query, Zod. Docker + docker-compose.

---

## File Structure

**Backend (`backend/`):**
- `pyproject.toml` — Python project + dependencies
- `Dockerfile` — backend container
- `src/hunt/__init__.py`
- `src/hunt/main.py` — FastAPI app entrypoint
- `src/hunt/config.py` — Pydantic Settings for env vars
- `src/hunt/db.py` — Motor client + Beanie init
- `src/hunt/logging.py` — structured logging setup
- `src/hunt/auth/models.py` — `User`, `Session` Beanie documents
- `src/hunt/auth/passwords.py` — bcrypt hash/verify
- `src/hunt/auth/tokens.py` — JWT sign/verify + session token helpers
- `src/hunt/auth/dependencies.py` — `get_current_user` FastAPI dependency
- `src/hunt/auth/router.py` — `/auth/signup|login|logout|me` routes
- `src/hunt/auth/schemas.py` — Pydantic request/response schemas
- `src/hunt/auth/rate_limit.py` — in-memory rate limiter
- `tests/conftest.py` — pytest fixtures (test DB, app, client)
- `tests/test_auth.py` — auth E2E tests

**Frontend (`frontend/`):**
- `package.json`
- `Dockerfile`
- `next.config.ts`
- `tailwind.config.ts` — oklch palette + serif fonts
- `app/layout.tsx` — root layout with providers
- `app/page.tsx` — landing placeholder
- `app/auth/page.tsx` — auth screen (sign in / sign up toggle)
- `app/(app)/dashboard/page.tsx` — protected page (proves session works)
- `lib/api.ts` — fetch wrapper, includes credentials
- `lib/auth.ts` — TanStack Query hooks: useSignup, useLogin, useLogout, useMe
- `lib/providers.tsx` — TanStack Query provider
- `components/ui/button.tsx`, `components/ui/input.tsx` — base components
- `styles/globals.css` — Tailwind + custom CSS
- `middleware.ts` — protects `(app)/*` routes by checking session

**Root:**
- `docker-compose.yml`
- `.gitignore` (exists)
- `.env.example` (exists)
- `README.md`

---

## Phase A — Repo + Backend Skeleton

### Task A1: Create directory layout and root files

**Files:**
- Create: `backend/`, `frontend/`, `tests/` directories
- Create: `README.md`
- Create: `data/.gitkeep`

- [ ] **Step 1: Create directories**

```bash
mkdir -p backend/src/hunt/auth backend/tests frontend data
```

- [ ] **Step 2: Create `data/.gitkeep`**

Write empty file `data/.gitkeep`.

- [ ] **Step 3: Create `README.md`**

```markdown
# HUNT — Autonomous Job Hunting Platform

End-to-end agentic platform that ingests your profile, hunts jobs across reputed portals, applies with tailored resumes, monitors email for interview invites, and coaches you through interview prep.

## Quickstart

```bash
cp .env.example .env  # then fill in MONGODB_URI and ANTHROPIC_API_KEY
docker compose up --build
# Backend: http://localhost:8000  Frontend: http://localhost:3000
```

See `docs/superpowers/specs/` for design and `docs/superpowers/plans/` for implementation plans.
```

- [ ] **Step 4: Commit**

```bash
git init
git add .
git commit -m "chore: initialize repo structure"
```

---

### Task A2: Backend `pyproject.toml`

**Files:**
- Create: `backend/pyproject.toml`

- [ ] **Step 1: Write `backend/pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "hunt"
version = "0.1.0"
description = "Autonomous job hunting platform — backend"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.32",
  "motor>=3.6",
  "beanie>=1.27",
  "pydantic>=2.9",
  "pydantic-settings>=2.6",
  "bcrypt>=4.2",
  "pyjwt>=2.10",
  "python-multipart>=0.0.20",
  "structlog>=24.4",
  "httpx>=0.28",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.3",
  "pytest-asyncio>=0.24",
  "pytest-cov>=6.0",
  "ruff>=0.8",
  "mypy>=1.13",
]

[tool.hatch.build.targets.wheel]
packages = ["src/hunt"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
pythonpath = ["src"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "N", "UP", "B", "ASYNC"]
```

- [ ] **Step 2: Commit**

```bash
git add backend/pyproject.toml
git commit -m "chore(backend): add pyproject with deps"
```

---

### Task A3: Backend Dockerfile

**Files:**
- Create: `backend/Dockerfile`

- [ ] **Step 1: Write `backend/Dockerfile`**

```dockerfile
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --upgrade pip && pip install -e ".[dev]"

COPY src ./src
COPY tests ./tests

EXPOSE 8000
CMD ["uvicorn", "hunt.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```

- [ ] **Step 2: Commit**

```bash
git add backend/Dockerfile
git commit -m "chore(backend): add Dockerfile"
```

---

### Task A4: Settings module (Pydantic Settings)

**Files:**
- Create: `backend/src/hunt/__init__.py`
- Create: `backend/src/hunt/config.py`

- [ ] **Step 1: Write `backend/src/hunt/__init__.py`**

```python
"""HUNT — autonomous job hunting platform."""

__version__ = "0.1.0"
```

- [ ] **Step 2: Write `backend/src/hunt/config.py`**

```python
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", env_file_encoding="utf-8", extra="ignore")

    mongodb_uri: str = Field(..., alias="MONGODB_URI")
    mongodb_db_name: str = Field("hunt_platform", alias="MONGODB_DB_NAME")

    anthropic_api_key: str = Field("", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field("claude-sonnet-4-6", alias="ANTHROPIC_MODEL")

    auth_secret: str = Field(..., alias="AUTH_SECRET")
    auth_session_days: int = Field(30, alias="AUTH_SESSION_DAYS")

    backend_port: int = Field(8000, alias="BACKEND_PORT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/__init__.py backend/src/hunt/config.py
git commit -m "feat(config): add Pydantic settings module"
```

---

### Task A5: Logging setup

**Files:**
- Create: `backend/src/hunt/logging.py`

- [ ] **Step 1: Write `backend/src/hunt/logging.py`**

```python
import logging

import structlog

from hunt.config import get_settings


def configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.log_level.upper(), logging.INFO)
        ),
    )


log = structlog.get_logger()
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/logging.py
git commit -m "feat(logging): add structlog setup"
```

---

### Task A6: MongoDB connection module

**Files:**
- Create: `backend/src/hunt/db.py`

- [ ] **Step 1: Write `backend/src/hunt/db.py`**

```python
from motor.motor_asyncio import AsyncIOMotorClient
from beanie import init_beanie

from hunt.config import get_settings
from hunt.logging import log


_client: AsyncIOMotorClient | None = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncIOMotorClient(settings.mongodb_uri, uuidRepresentation="standard")
    return _client


async def init_db(document_models: list) -> None:
    settings = get_settings()
    client = get_client()
    db = client[settings.mongodb_db_name]
    await init_beanie(database=db, document_models=document_models)
    log.info("mongodb_connected", db=settings.mongodb_db_name)


async def close_db() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None
        log.info("mongodb_closed")
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/db.py
git commit -m "feat(db): add Motor + Beanie connection module"
```

---

### Task A7: FastAPI app skeleton with health endpoint

**Files:**
- Create: `backend/src/hunt/main.py`

- [ ] **Step 1: Write `backend/src/hunt/main.py`**

```python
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
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/main.py
git commit -m "feat(app): add FastAPI skeleton with lifespan + CORS + health"
```

Note: This will not yet run because `auth/models.py` and `auth/router.py` do not exist. The next phase creates them.

---

## Phase B — Auth Backend

### Task B1: Beanie `User` and `Session` models

**Files:**
- Create: `backend/src/hunt/auth/__init__.py`
- Create: `backend/src/hunt/auth/models.py`

- [ ] **Step 1: Write `backend/src/hunt/auth/__init__.py`**

```python
"""HUNT auth subpackage."""
```

- [ ] **Step 2: Write `backend/src/hunt/auth/models.py`**

```python
from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, EmailStr, Field
from typing_extensions import Annotated


class UserSettings(BaseModel):
    threshold_overrides: dict[str, float] = Field(default_factory=dict)
    portal_blacklist: list[str] = Field(default_factory=list)


class User(Document):
    email: Annotated[EmailStr, Indexed(unique=True)]
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login: datetime | None = None
    settings: UserSettings = Field(default_factory=UserSettings)

    class Settings:
        name = "users"


class Session(Document):
    user_id: Annotated[str, Indexed()]
    token_hash: Annotated[str, Indexed(unique=True)]
    expires_at: Annotated[datetime, Indexed(expireAfterSeconds=0)]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    user_agent: str | None = None
    ip: str | None = None

    class Settings:
        name = "sessions"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("expires_at", pymongo.ASCENDING)],
        ]
```

- [ ] **Step 3: Commit**

```bash
git add backend/src/hunt/auth/__init__.py backend/src/hunt/auth/models.py
git commit -m "feat(auth): add User and Session Beanie models"
```

---

### Task B2: Password hashing utility (TDD)

**Files:**
- Create: `backend/src/hunt/auth/passwords.py`
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/test_passwords.py`

- [ ] **Step 1: Write failing test `backend/tests/test_passwords.py`**

```python
from hunt.auth.passwords import hash_password, verify_password


def test_hash_password_returns_string_starting_with_2b():
    h = hash_password("hunter2!")
    assert isinstance(h, str)
    assert h.startswith("$2b$")


def test_verify_password_accepts_correct_password():
    h = hash_password("hunter2!")
    assert verify_password("hunter2!", h) is True


def test_verify_password_rejects_wrong_password():
    h = hash_password("hunter2!")
    assert verify_password("wrong", h) is False


def test_hash_password_produces_different_hash_each_call():
    a = hash_password("hunter2!")
    b = hash_password("hunter2!")
    assert a != b
```

Also write `backend/tests/__init__.py` as empty file.

- [ ] **Step 2: Run test, expect fail**

```bash
cd backend && pytest tests/test_passwords.py -v
```
Expected: ImportError — `hunt.auth.passwords` does not exist.

- [ ] **Step 3: Implement `backend/src/hunt/auth/passwords.py`**

```python
import bcrypt


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
```

- [ ] **Step 4: Run tests, expect pass**

```bash
cd backend && pytest tests/test_passwords.py -v
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/src/hunt/auth/passwords.py backend/tests/__init__.py backend/tests/test_passwords.py
git commit -m "feat(auth): add bcrypt password hashing with tests"
```

---

### Task B3: Token utilities (JWT sign + session token hash) (TDD)

**Files:**
- Create: `backend/src/hunt/auth/tokens.py`
- Create: `backend/tests/test_tokens.py`

- [ ] **Step 1: Write failing test `backend/tests/test_tokens.py`**

```python
import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.auth.tokens import (
    create_session_token,
    hash_session_token,
    decode_session_token,
)


def test_create_session_token_returns_jwt_string():
    token = create_session_token(user_id="abc123", days=30)
    assert isinstance(token, str)
    assert token.count(".") == 2


def test_decode_session_token_returns_user_id():
    token = create_session_token(user_id="abc123", days=30)
    payload = decode_session_token(token)
    assert payload["sub"] == "abc123"


def test_decode_session_token_rejects_expired():
    token = create_session_token(user_id="abc123", days=-1)
    with pytest.raises(ValueError, match="expired"):
        decode_session_token(token)


def test_decode_session_token_rejects_tampered():
    token = create_session_token(user_id="abc123", days=30)
    tampered = token[:-2] + "xx"
    with pytest.raises(ValueError):
        decode_session_token(tampered)


def test_hash_session_token_is_deterministic():
    token = "some-token-value"
    assert hash_session_token(token) == hash_session_token(token)


def test_hash_session_token_differs_per_input():
    assert hash_session_token("a") != hash_session_token("b")
```

- [ ] **Step 2: Run test, expect fail**

```bash
cd backend && pytest tests/test_tokens.py -v
```
Expected: ImportError — `hunt.auth.tokens` does not exist.

- [ ] **Step 3: Implement `backend/src/hunt/auth/tokens.py`**

```python
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from hunt.config import get_settings


_ALGO = "HS256"


def create_session_token(user_id: str, days: int) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=days)).timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.auth_secret, algorithm=_ALGO)


def decode_session_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.auth_secret, algorithms=[_ALGO])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("invalid") from exc


def hash_session_token(token: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.auth_secret.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
```

- [ ] **Step 4: Run tests, expect pass**

```bash
cd backend && pytest tests/test_tokens.py -v
```
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/src/hunt/auth/tokens.py backend/tests/test_tokens.py
git commit -m "feat(auth): add JWT session token utilities with tests"
```

---

### Task B4: Auth Pydantic schemas

**Files:**
- Create: `backend/src/hunt/auth/schemas.py`

- [ ] **Step 1: Write `backend/src/hunt/auth/schemas.py`**

```python
from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: EmailStr


class AuthResponse(BaseModel):
    user: UserResponse
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/auth/schemas.py
git commit -m "feat(auth): add request/response Pydantic schemas"
```

---

### Task B5: In-memory rate limiter

**Files:**
- Create: `backend/src/hunt/auth/rate_limit.py`
- Create: `backend/tests/test_rate_limit.py`

- [ ] **Step 1: Write failing test `backend/tests/test_rate_limit.py`**

```python
import os
import time

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.auth.rate_limit import RateLimiter


def test_rate_limiter_allows_under_limit():
    limiter = RateLimiter(max_attempts=5, window_seconds=300)
    for _ in range(5):
        assert limiter.check("ip:1.2.3.4") is True


def test_rate_limiter_blocks_over_limit():
    limiter = RateLimiter(max_attempts=5, window_seconds=300)
    for _ in range(5):
        limiter.check("ip:1.2.3.4")
    assert limiter.check("ip:1.2.3.4") is False


def test_rate_limiter_window_resets_after_expiry():
    limiter = RateLimiter(max_attempts=2, window_seconds=1)
    assert limiter.check("ip:1.2.3.4") is True
    assert limiter.check("ip:1.2.3.4") is True
    assert limiter.check("ip:1.2.3.4") is False
    time.sleep(1.1)
    assert limiter.check("ip:1.2.3.4") is True


def test_rate_limiter_isolates_keys():
    limiter = RateLimiter(max_attempts=1, window_seconds=300)
    assert limiter.check("ip:1.1.1.1") is True
    assert limiter.check("ip:2.2.2.2") is True
    assert limiter.check("ip:1.1.1.1") is False
    assert limiter.check("ip:2.2.2.2") is False
```

- [ ] **Step 2: Run test, expect fail**

```bash
cd backend && pytest tests/test_rate_limit.py -v
```
Expected: ImportError.

- [ ] **Step 3: Implement `backend/src/hunt/auth/rate_limit.py`**

```python
import time
from collections import defaultdict, deque
from threading import Lock


class RateLimiter:
    """Sliding-window in-memory rate limiter. Replace with Redis for multi-process."""

    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_attempts:
                return False
            bucket.append(now)
            return True


login_limiter = RateLimiter(max_attempts=5, window_seconds=300)
```

- [ ] **Step 4: Run tests, expect pass**

```bash
cd backend && pytest tests/test_rate_limit.py -v
```
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/src/hunt/auth/rate_limit.py backend/tests/test_rate_limit.py
git commit -m "feat(auth): add in-memory rate limiter with tests"
```

---

### Task B6: `get_current_user` FastAPI dependency

**Files:**
- Create: `backend/src/hunt/auth/dependencies.py`

- [ ] **Step 1: Write `backend/src/hunt/auth/dependencies.py`**

```python
from datetime import datetime, timezone

from beanie import PydanticObjectId
from fastapi import Cookie, HTTPException, status

from hunt.auth.models import Session, User
from hunt.auth.tokens import decode_session_token, hash_session_token


COOKIE_NAME = "hunt_session"


async def get_current_user(hunt_session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> User:
    if not hunt_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    try:
        payload = decode_session_token(hunt_session)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session") from None

    token_hash = hash_session_token(hunt_session)
    session = await Session.find_one(Session.token_hash == token_hash)
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session revoked")
    if session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session expired")

    user = await User.get(PydanticObjectId(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
    return user
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/auth/dependencies.py
git commit -m "feat(auth): add get_current_user FastAPI dependency"
```

---

### Task B7: Auth router — signup endpoint

**Files:**
- Create: `backend/src/hunt/auth/router.py`

- [ ] **Step 1: Write `backend/src/hunt/auth/router.py`**

```python
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from hunt.auth.dependencies import COOKIE_NAME, get_current_user
from hunt.auth.models import Session, User
from hunt.auth.passwords import hash_password, verify_password
from hunt.auth.rate_limit import login_limiter
from hunt.auth.schemas import AuthResponse, LoginRequest, SignupRequest, UserResponse
from hunt.auth.tokens import create_session_token, hash_session_token
from hunt.config import get_settings


router = APIRouter()


def _set_session_cookie(response: Response, token: str, days: int) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=days * 86400,
        httponly=True,
        secure=False,  # set True behind HTTPS in prod via env override
        samesite="lax",
        path="/",
    )


async def _create_session(user: User, request: Request) -> str:
    settings = get_settings()
    token = create_session_token(user_id=str(user.id), days=settings.auth_session_days)
    await Session(
        user_id=str(user.id),
        token_hash=hash_session_token(token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.auth_session_days),
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    ).insert()
    return token


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, request: Request, response: Response) -> AuthResponse:
    settings = get_settings()
    existing = await User.find_one(User.email == payload.email)
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email already registered")
    user = User(email=payload.email, password_hash=hash_password(payload.password))
    await user.insert()
    token = await _create_session(user, request)
    _set_session_cookie(response, token, settings.auth_session_days)
    return AuthResponse(user=UserResponse(id=str(user.id), email=user.email))
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/auth/router.py
git commit -m "feat(auth): add signup endpoint"
```

---

### Task B8: Auth router — login, logout, me endpoints

**Files:**
- Modify: `backend/src/hunt/auth/router.py`

- [ ] **Step 1: Append login, logout, me to `backend/src/hunt/auth/router.py`**

Add at the bottom of the file:

```python
@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, request: Request, response: Response) -> AuthResponse:
    settings = get_settings()
    rl_key = f"login:{request.client.host if request.client else 'unknown'}"
    if not login_limiter.check(rl_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many login attempts, try again in 5 minutes",
        )

    user = await User.find_one(User.email == payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")

    user.last_login = datetime.now(timezone.utc)
    await user.save()

    token = await _create_session(user, request)
    _set_session_cookie(response, token, settings.auth_session_days)
    return AuthResponse(user=UserResponse(id=str(user.id), email=user.email))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> Response:
    cookie_value = request.cookies.get(COOKIE_NAME)
    if cookie_value:
        await Session.find_one(Session.token_hash == hash_session_token(cookie_value)).delete()
    response.delete_cookie(COOKIE_NAME, path="/")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse(id=str(user.id), email=user.email)
```

- [ ] **Step 2: Commit**

```bash
git add backend/src/hunt/auth/router.py
git commit -m "feat(auth): add login, logout, and /me endpoints"
```

---

### Task B9: Test fixtures (test DB + httpx client)

**Files:**
- Create: `backend/tests/conftest.py`

- [ ] **Step 1: Write `backend/tests/conftest.py`**

```python
import asyncio
import os
from typing import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("AUTH_SESSION_DAYS", "30")

from hunt.config import get_settings  # noqa: E402
from hunt.main import create_app  # noqa: E402


@pytest_asyncio.fixture
async def app():
    settings = get_settings()
    test_client = AsyncIOMotorClient(settings.mongodb_uri, uuidRepresentation="standard")
    await test_client.drop_database(settings.mongodb_db_name)

    application = create_app()
    async with application.router.lifespan_context(application):
        yield application

    await test_client.drop_database(settings.mongodb_db_name)
    test_client.close()


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
```

- [ ] **Step 2: Commit**

```bash
git add backend/tests/conftest.py
git commit -m "test: add pytest fixtures for app + httpx client"
```

---

### Task B10: Auth E2E tests

**Files:**
- Create: `backend/tests/test_auth.py`

- [ ] **Step 1: Write `backend/tests/test_auth.py`**

```python
import pytest


@pytest.mark.asyncio
async def test_signup_creates_user_and_sets_cookie(client):
    r = await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "a@b.co"
    assert "hunt_session" in r.cookies


@pytest.mark.asyncio
async def test_signup_rejects_duplicate_email(client):
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    r = await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_signup_rejects_short_password(client):
    r = await client.post("/auth/signup", json={"email": "a@b.co", "password": "short"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_login_with_correct_credentials(client):
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    # clear cookies from signup
    client.cookies.clear()
    r = await client.post("/auth/login", json={"email": "a@b.co", "password": "hunter2!"})
    assert r.status_code == 200
    assert "hunt_session" in r.cookies


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(client):
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    client.cookies.clear()
    r = await client.post("/auth/login", json={"email": "a@b.co", "password": "wrong-password"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_me_returns_current_user(client):
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    r = await client.get("/auth/me")
    assert r.status_code == 200
    assert r.json()["email"] == "a@b.co"


@pytest.mark.asyncio
async def test_me_returns_401_without_session(client):
    r = await client.get("/auth/me")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_logout_clears_session(client):
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    r = await client.post("/auth/logout")
    assert r.status_code == 204
    r2 = await client.get("/auth/me")
    assert r2.status_code == 401
```

- [ ] **Step 2: Run tests against running MongoDB, expect pass**

Make sure your `MONGODB_URI` from `.env` is reachable, then:

```bash
cd backend
export MONGODB_URI="mongodb://13.202.206.101:27017"
export MONGODB_DB_NAME="hunt_test"
export AUTH_SECRET="test-secret-please-change-32bytes"
pytest tests/test_auth.py -v
```
Expected: 8 passed.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_auth.py
git commit -m "test(auth): add E2E tests for signup/login/logout/me"
```

---

## Phase C — Frontend Auth Screen

### Task C1: Frontend `package.json` + Tailwind config

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/tsconfig.json`
- Create: `frontend/next.config.ts`
- Create: `frontend/tailwind.config.ts`
- Create: `frontend/postcss.config.mjs`

- [ ] **Step 1: Write `frontend/package.json`**

```json
{
  "name": "hunt-frontend",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "dev": "next dev -p 3000",
    "build": "next build",
    "start": "next start -p 3000",
    "lint": "next lint"
  },
  "dependencies": {
    "next": "15.0.3",
    "react": "19.0.0",
    "react-dom": "19.0.0",
    "@tanstack/react-query": "^5.59.0",
    "zod": "^3.23.8"
  },
  "devDependencies": {
    "@types/node": "^22",
    "@types/react": "^19",
    "@types/react-dom": "^19",
    "typescript": "^5.6",
    "tailwindcss": "^3.4.14",
    "postcss": "^8.4.47",
    "autoprefixer": "^10.4.20"
  }
}
```

- [ ] **Step 2: Write `frontend/tsconfig.json`**

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["dom", "dom.iterable", "esnext"],
    "allowJs": false,
    "skipLibCheck": true,
    "strict": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [{ "name": "next" }],
    "paths": { "@/*": ["./*"] }
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"],
  "exclude": ["node_modules"]
}
```

- [ ] **Step 3: Write `frontend/next.config.ts`**

```ts
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  experimental: { typedRoutes: true },
};

export default nextConfig;
```

- [ ] **Step 4: Write `frontend/tailwind.config.ts`**

```ts
import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        serif: ["Spectral", "Georgia", "serif"],
        sans: ["Geist", "system-ui", "sans-serif"],
      },
      colors: {
        // oklch-derived; bg slightly warm, text deep ink, accent restrained ochre
        ink: "oklch(20% 0.02 60)",
        paper: "oklch(98% 0.005 90)",
        muted: "oklch(55% 0.02 70)",
        rule: "oklch(85% 0.01 80)",
        accent: "oklch(58% 0.13 60)",
      },
      maxWidth: { measure: "60ch" },
    },
  },
  plugins: [],
} satisfies Config;
```

- [ ] **Step 5: Write `frontend/postcss.config.mjs`**

```js
export default {
  plugins: { tailwindcss: {}, autoprefixer: {} },
};
```

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/tsconfig.json frontend/next.config.ts frontend/tailwind.config.ts frontend/postcss.config.mjs
git commit -m "chore(frontend): scaffold Next.js + Tailwind config"
```

---

### Task C2: Global styles + root layout

**Files:**
- Create: `frontend/styles/globals.css`
- Create: `frontend/app/layout.tsx`
- Create: `frontend/lib/providers.tsx`

- [ ] **Step 1: Write `frontend/styles/globals.css`**

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

@import url("https://fonts.googleapis.com/css2?family=Spectral:wght@400;500;700&family=Geist:wght@400;500;600&display=swap");

:root {
  color-scheme: light;
}

html, body {
  background: theme('colors.paper');
  color: theme('colors.ink');
  font-family: theme('fontFamily.sans');
  text-wrap: pretty;
}

h1, h2, h3 { font-family: theme('fontFamily.serif'); letter-spacing: -0.01em; }
```

- [ ] **Step 2: Write `frontend/lib/providers.tsx`**

```tsx
"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
  }));
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
```

- [ ] **Step 3: Write `frontend/app/layout.tsx`**

```tsx
import type { Metadata } from "next";
import "../styles/globals.css";
import { Providers } from "../lib/providers";

export const metadata: Metadata = {
  title: "HUNT",
  description: "Your AI workforce for the job hunt.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body><Providers>{children}</Providers></body>
    </html>
  );
}
```

- [ ] **Step 4: Commit**

```bash
git add frontend/styles/globals.css frontend/app/layout.tsx frontend/lib/providers.tsx
git commit -m "feat(frontend): root layout + globals + query provider"
```

---

### Task C3: API client + auth hooks

**Files:**
- Create: `frontend/lib/api.ts`
- Create: `frontend/lib/auth.ts`

- [ ] **Step 1: Write `frontend/lib/api.ts`**

```ts
const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
```

- [ ] **Step 2: Write `frontend/lib/auth.ts`**

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type User = { id: string; email: string };
export type AuthResponse = { user: User };

export function useMe() {
  return useQuery<User | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<User>("/auth/me");
      } catch {
        return null;
      }
    },
  });
}

export function useSignup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<AuthResponse>("/auth/signup", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["me"], data.user),
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<AuthResponse>("/auth/login", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (data) => qc.setQueryData(["me"], data.user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSuccess: () => qc.setQueryData(["me"], null),
  });
}
```

- [ ] **Step 3: Commit**

```bash
git add frontend/lib/api.ts frontend/lib/auth.ts
git commit -m "feat(frontend): api client + auth hooks"
```

---

### Task C4: Auth page UI

**Files:**
- Create: `frontend/app/page.tsx`
- Create: `frontend/app/auth/page.tsx`

- [ ] **Step 1: Write `frontend/app/page.tsx`**

```tsx
import Link from "next/link";

export default function LandingPage() {
  return (
    <main className="min-h-screen flex items-center justify-center px-6">
      <div className="max-w-measure text-center space-y-8">
        <p className="text-sm uppercase tracking-[0.2em] text-muted">HUNT</p>
        <h1 className="font-serif text-5xl md:text-6xl leading-[1.05]">Your AI workforce for the job hunt.</h1>
        <p className="text-muted text-lg">Ingest your profile, let agents discover, vet, tailor, apply, and coach. You focus on interviews.</p>
        <Link href="/auth" className="inline-block border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">
          Sign in or create account
        </Link>
      </div>
    </main>
  );
}
```

- [ ] **Step 2: Write `frontend/app/auth/page.tsx`**

```tsx
"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useLogin, useSignup } from "../../lib/auth";

type Mode = "signin" | "signup";

export default function AuthPage() {
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();
  const login = useLogin();
  const signup = useSignup();

  const isPending = login.isPending || signup.isPending;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "signin") await login.mutateAsync({ email, password });
      else await signup.mutateAsync({ email, password });
      router.push("/dashboard");
    } catch (err) {
      setError((err as Error).message || "Something went wrong");
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center px-6">
      <div className="w-full max-w-md space-y-10">
        <div className="text-center space-y-2">
          <p className="text-sm uppercase tracking-[0.2em] text-muted">HUNT</p>
          <h1 className="font-serif text-4xl">Your AI workforce.</h1>
        </div>

        <form onSubmit={onSubmit} className="space-y-4">
          <label className="block">
            <span className="text-sm text-muted">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
            />
          </label>
          <label className="block">
            <span className="text-sm text-muted">Password</span>
            <input
              type="password"
              required
              minLength={mode === "signup" ? 8 : 1}
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
            />
          </label>

          {error && <p className="text-sm text-accent">{error}</p>}

          <button
            type="submit"
            disabled={isPending}
            className="w-full border border-ink py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {isPending ? "..." : mode === "signin" ? "Continue" : "Create account"}
          </button>
        </form>

        <p className="text-sm text-muted text-center">
          {mode === "signin" ? "New here? " : "Already have an account? "}
          <button
            type="button"
            onClick={() => { setMode(mode === "signin" ? "signup" : "signin"); setError(null); }}
            className="underline hover:text-ink"
          >
            {mode === "signin" ? "Create account" : "Sign in"}
          </button>
        </p>
      </div>
    </main>
  );
}
```

- [ ] **Step 3: Commit**

```bash
git add frontend/app/page.tsx frontend/app/auth/page.tsx
git commit -m "feat(frontend): landing + auth screen"
```

---

### Task C5: Protected dashboard route

**Files:**
- Create: `frontend/app/(app)/dashboard/page.tsx`

- [ ] **Step 1: Write `frontend/app/(app)/dashboard/page.tsx`**

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useMe } from "../../../lib/auth";

export default function DashboardPage() {
  const { data: user, isLoading } = useMe();
  const logout = useLogout();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
      <header className="flex items-baseline justify-between border-b border-rule pb-4">
        <h1 className="font-serif text-3xl">Dashboard</h1>
        <button onClick={() => logout.mutate()} className="text-sm underline text-muted hover:text-ink">Log out</button>
      </header>
      <p className="text-muted">Signed in as <span className="text-ink">{user.email}</span></p>
      <p className="text-muted">Persona graph + hunt loop ship in the next sub-project.</p>
    </main>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): protected dashboard placeholder"
```

---

### Task C6: Frontend Dockerfile

**Files:**
- Create: `frontend/Dockerfile`
- Create: `frontend/.dockerignore`

- [ ] **Step 1: Write `frontend/Dockerfile`**

```dockerfile
FROM node:20-alpine

WORKDIR /app

COPY package.json ./
RUN npm install

COPY . .

EXPOSE 3000
ENV NEXT_PUBLIC_API_BASE=http://localhost:8000
CMD ["npm", "run", "dev"]
```

- [ ] **Step 2: Write `frontend/.dockerignore`**

```
node_modules
.next
.git
```

- [ ] **Step 3: Commit**

```bash
git add frontend/Dockerfile frontend/.dockerignore
git commit -m "chore(frontend): add Dockerfile"
```

---

## Phase D — Compose + Smoke Test

### Task D1: Root `docker-compose.yml`

**Files:**
- Create: `docker-compose.yml`

- [ ] **Step 1: Write `docker-compose.yml`**

```yaml
services:
  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    env_file: .env
    environment:
      MONGODB_URI: ${MONGODB_URI}
      MONGODB_DB_NAME: ${MONGODB_DB_NAME}
      AUTH_SECRET: ${AUTH_SECRET}
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY}
    ports: ["8000:8000"]
    volumes:
      - ./backend/src:/app/src
      - ./backend/tests:/app/tests
      - ./data:/app/data

  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    environment:
      NEXT_PUBLIC_API_BASE: http://localhost:8000
    ports: ["3000:3000"]
    volumes:
      - ./frontend/app:/app/app
      - ./frontend/lib:/app/lib
      - ./frontend/components:/app/components
      - ./frontend/styles:/app/styles
    depends_on:
      - backend
```

- [ ] **Step 2: Commit**

```bash
git add docker-compose.yml
git commit -m "chore: add docker-compose for backend + frontend"
```

---

### Task D2: Generate AUTH_SECRET and verify .env

**Files:**
- Modify: `.env`

- [ ] **Step 1: Generate a secret**

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the output.

- [ ] **Step 2: Paste it into `.env`**

Set `AUTH_SECRET="<the-64-char-hex-string>"` in `.env`.

- [ ] **Step 3: Confirm `MONGODB_URI` and `ANTHROPIC_API_KEY` are set**

Open `.env` and verify both have non-empty values.

- [ ] **Step 4: No commit (`.env` is gitignored)**

---

### Task D3: Smoke test — `docker compose up`

- [ ] **Step 1: Build and start**

```bash
docker compose up --build
```

Expected: backend logs `app_started` and `mongodb_connected`; frontend logs `Local: http://localhost:3000`.

- [ ] **Step 2: Verify backend health**

```bash
curl http://localhost:8000/health
```
Expected: `{"status":"ok"}`

- [ ] **Step 3: Verify auth flow via curl**

```bash
curl -i -X POST http://localhost:8000/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"smoke@test.co","password":"hunter2!"}' \
  -c /tmp/hunt-cookies.txt
```
Expected: HTTP 201 with `Set-Cookie: hunt_session=...`

```bash
curl -i http://localhost:8000/auth/me -b /tmp/hunt-cookies.txt
```
Expected: HTTP 200 with `{"id":"...","email":"smoke@test.co"}`

- [ ] **Step 4: Verify frontend signup → redirect → dashboard**

In a browser open `http://localhost:3000`, click through to `/auth`, sign up with a fresh email, confirm redirect to `/dashboard` shows "Signed in as <your-email>".

- [ ] **Step 5: Verify session persistence**

Reload `/dashboard` page. Should remain logged in. Click "Log out". Should redirect back to `/auth`.

- [ ] **Step 6: Verify the cleanup**

```bash
docker compose down
```

- [ ] **Step 7: Commit any final tweaks discovered during smoke test**

If you had to fix any bugs, commit them now.

---

### Task D4: Run all backend tests against real MongoDB

- [ ] **Step 1: Run pytest in the backend container**

```bash
docker compose run --rm backend pytest -v
```
Expected: all tests pass (passwords, tokens, rate_limit, auth E2E).

If tests fail, fix the issue and commit, then re-run until green.

- [ ] **Step 2: Tag the milestone**

```bash
git tag -a sp1a-foundation-and-auth -m "SP-1A complete: foundation + auth working end-to-end"
```

---

## Acceptance Criteria

- [ ] `docker compose up --build` starts backend on `:8000` and frontend on `:3000` with no errors
- [ ] `GET /health` returns `{"status":"ok"}`
- [ ] `POST /auth/signup` creates a user in MongoDB `users` collection, sets `hunt_session` cookie, returns 201
- [ ] `POST /auth/login` returns 200 + cookie for correct credentials, 401 for wrong, 429 after 5 failures from same IP in 5 min
- [ ] `GET /auth/me` returns user when valid cookie present, 401 otherwise
- [ ] `POST /auth/logout` clears cookie and removes session from `sessions` collection
- [ ] Sessions in MongoDB auto-expire via TTL index
- [ ] Frontend `/auth` page allows sign up + sign in via toggle
- [ ] After auth, frontend redirects to `/dashboard` and shows the user email
- [ ] Browser reload preserves session
- [ ] `pytest` in backend passes all tests against real MongoDB
- [ ] All commits land cleanly; no `.env` or `data/` files committed

---

## Out of Scope (covered in later plans)

- Persona graph (Kuzu) — SP-1B
- LinkedIn / GitHub / resume ingestion — SP-1B
- Job hunting + application — SP-2 / SP-3
- OAuth providers, magic link, MFA — SP-9
- Cockpit live dashboard — SP-10
