# SP-4 — Email + Status Tracker Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Connect a user's Gmail, classify recent inbox messages (interview invite / rejection / offer / spam / unrelated), and update each tracked Job's status accordingly. Detected interviews land in an `interviews` collection with extracted date/format/link. Frontend gets an `/interviews` page and the dashboard shows pending interview count.

**Architecture:** Gmail API (read-only scope) via Google's official Python client, OAuth 2.0 authorization-code flow. A `GmailClient` per user fetches recent threads. A `MailClassifier` (Gemini Flash) classifies each message; for `interview_invite` it also extracts structured fields. A `StatusReconciler` matches emails to existing Jobs by company name, updates Job.status, and creates Interview docs when applicable. Manual `/email/sync` endpoint plus optional background scheduler (asyncio task in FastAPI lifespan) running every `EMAIL_POLL_MINUTES` (default 120) per user.

**Tech Stack:** `google-auth`, `google-auth-oauthlib`, `google-api-python-client`, existing Gemini wrapper for classification, Beanie for new collections.

---

## Pre-requisite: Google OAuth credentials (one-time, user does this)

Before SP-4 can run live, the user needs to:
1. Open https://console.cloud.google.com/ → create a project (or reuse one) → enable **Gmail API**
2. Go to OAuth consent screen → configure External, add scope `https://www.googleapis.com/auth/gmail.readonly`, add test user (your email)
3. Go to Credentials → Create OAuth 2.0 Client → Application type **Web**, authorized redirect URI `http://localhost:8005/email/oauth/callback`
4. Copy Client ID + Secret into `.env`:
   ```
   GOOGLE_CLIENT_ID=""
   GOOGLE_CLIENT_SECRET=""
   GOOGLE_REDIRECT_URI="http://localhost:8005/email/oauth/callback"
   ```

This is documented in the README and surfaced as a setup step in the frontend if env vars are empty.

---

## File Structure

**Backend new:**
- `backend/src/hunt/email/__init__.py`
- `backend/src/hunt/email/oauth.py` — OAuth 2.0 flow helpers
- `backend/src/hunt/email/gmail_client.py` — Gmail API wrapper (list, get, parse threads)
- `backend/src/hunt/email/classifier.py` — Gemini-based mail classification + interview-field extraction
- `backend/src/hunt/email/reconciler.py` — match emails to Jobs, update statuses, create Interviews
- `backend/src/hunt/email/scheduler.py` — asyncio background poller
- `backend/src/hunt/email/models.py` — `EmailAccount`, `EmailMessage`, `Interview` Beanie docs
- `backend/src/hunt/email/router.py` — `/email/*` and `/interviews/*` REST
- `backend/tests/test_email_classifier.py`
- `backend/tests/test_email_reconciler.py`
- `backend/tests/test_email_api.py`
- `backend/tests/fixtures/sample_invite.txt`
- `backend/tests/fixtures/sample_rejection.txt`
- `backend/tests/fixtures/sample_offer.txt`

**Backend modified:**
- `backend/pyproject.toml` — add `google-auth google-auth-oauthlib google-api-python-client`
- `backend/src/hunt/config.py` — add Google OAuth + `email_poll_minutes` settings (last one already exists with alias)
- `backend/src/hunt/main.py` — register new docs, include `/email` + `/interviews` routers, start scheduler in lifespan

**Frontend new:**
- `frontend/lib/email.ts`
- `frontend/app/(app)/interviews/page.tsx`
- `frontend/components/email/EmailSetup.tsx` — "Connect Gmail" CTA when OAuth not done

**Frontend modified:**
- `frontend/app/(app)/dashboard/page.tsx` — Email tile (status / connect / sync now / interviews count)

---

## Phase A — OAuth + Models

### Task A1: Add deps + OAuth settings

**Files:** `backend/pyproject.toml`, `backend/src/hunt/config.py`, `.env.example`

- [ ] Add to pyproject deps:
  ```
  "google-auth>=2.35",
  "google-auth-oauthlib>=1.2",
  "google-api-python-client>=2.150",
  ```
- [ ] Add to `config.py` (after gemini settings):
  ```python
      google_client_id: str = Field("", alias="GOOGLE_CLIENT_ID")
      google_client_secret: str = Field("", alias="GOOGLE_CLIENT_SECRET")
      google_redirect_uri: str = Field(
          "http://localhost:8005/email/oauth/callback",
          alias="GOOGLE_REDIRECT_URI",
      )
      email_poll_minutes: int = Field(120, alias="EMAIL_POLL_MINUTES")
  ```
- [ ] Add to `.env.example` (under a new `# ── Gmail / Email ──` section):
  ```
  GOOGLE_CLIENT_ID=""
  GOOGLE_CLIENT_SECRET=""
  GOOGLE_REDIRECT_URI="http://localhost:8005/email/oauth/callback"
  ```
  (`EMAIL_POLL_MINUTES` already exists.)
- [ ] Rebuild backend: `docker compose build backend`
- [ ] Commit:
  ```
  git add backend/pyproject.toml backend/src/hunt/config.py .env.example
  git commit -m "chore(deps): add google auth/api libs; OAuth settings"
  ```

---

### Task A2: Email/Interview models

**Files:** `backend/src/hunt/email/__init__.py`, `email/models.py`

- [ ] Write `__init__.py`: `"""Email subsystem: Gmail OAuth, classification, status reconciliation."""`
- [ ] Write `models.py`:

```python
from datetime import datetime, timezone

import pymongo
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class EmailAccount(Document):
    """Stores a user's Google OAuth tokens."""
    user_id: Annotated[str, Indexed(unique=True)]
    provider: str = "gmail"
    email: str
    access_token: str
    refresh_token: str
    token_expiry: datetime
    last_synced_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "email_accounts"


class EmailMessage(Document):
    """A processed inbox message — classification + linkage to Job."""
    user_id: Annotated[str, Indexed()]
    provider_message_id: Annotated[str, Indexed()]
    thread_id: str | None = None
    from_addr: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    classification: str  # interview_invite | rejection | offer | spam | unrelated
    classification_confidence: float
    matched_job_id: str | None = None
    processed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "email_messages"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("provider_message_id", pymongo.ASCENDING)],
            [("user_id", pymongo.ASCENDING), ("classification", pymongo.ASCENDING)],
        ]


class Interview(Document):
    """A scheduled interview detected from email."""
    user_id: Annotated[str, Indexed()]
    job_id: str | None = None
    company: str
    role: str | None = None
    scheduled_at: datetime | None = None
    format: str | None = None  # phone | video | onsite | unknown
    link: str | None = None
    raw_email_id: str
    notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "interviews"
        indexes = [
            [("user_id", pymongo.ASCENDING), ("scheduled_at", pymongo.ASCENDING)],
        ]


class EmailAccountStatus(BaseModel):
    connected: bool
    email: str | None = None
    last_synced_at: datetime | None = None


class InterviewOut(BaseModel):
    id: str
    job_id: str | None
    company: str
    role: str | None
    scheduled_at: datetime | None
    format: str | None
    link: str | None
    notes: str | None
    created_at: datetime


class EmailMessageOut(BaseModel):
    id: str
    from_addr: str
    subject: str
    snippet: str
    classification: str
    classification_confidence: float
    matched_job_id: str | None
    received_at: datetime
```

- [ ] Modify `main.py` lifespan to register the new docs:
  ```python
      from hunt.email.models import EmailAccount, EmailMessage, Interview
      await init_db([User, Session, Job, TailoredArtifact, EmailAccount, EmailMessage, Interview])
  ```
- [ ] Commit:
  ```
  git add backend/src/hunt/email/__init__.py backend/src/hunt/email/models.py backend/src/hunt/main.py
  git commit -m "feat(email): EmailAccount, EmailMessage, Interview Beanie docs"
  ```

---

### Task A3: OAuth flow

**Files:** `backend/src/hunt/email/oauth.py`

- [ ] Write `oauth.py`:

```python
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from hunt.config import get_settings


SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def _flow() -> Flow:
    s = get_settings()
    if not s.google_client_id or not s.google_client_secret:
        raise RuntimeError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not configured")
    config = {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [s.google_redirect_uri],
        }
    }
    flow = Flow.from_client_config(config, scopes=SCOPES)
    flow.redirect_uri = s.google_redirect_uri
    return flow


def authorization_url(state: str) -> str:
    flow = _flow()
    url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # ensures refresh_token returned
        state=state,
    )
    return url


def exchange_code(code: str) -> tuple[Credentials, str, datetime]:
    """Returns (credentials, account_email, expiry_dt). Caller persists tokens."""
    flow = _flow()
    flow.fetch_token(code=code)
    creds = flow.credentials
    # Account email comes from the userinfo endpoint via the credentials' id_token claims,
    # but the simpler path is calling Gmail profile API once.
    from googleapiclient.discovery import build
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    email = profile.get("emailAddress", "")
    # creds.expiry is naive UTC; normalize to aware
    exp = creds.expiry.replace(tzinfo=timezone.utc) if creds.expiry and creds.expiry.tzinfo is None else (
        creds.expiry or datetime.now(timezone.utc) + timedelta(hours=1)
    )
    return creds, email, exp


def credentials_from_record(*, access_token: str, refresh_token: str, expiry: datetime) -> Credentials:
    s = get_settings()
    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=s.google_client_id,
        client_secret=s.google_client_secret,
        scopes=SCOPES,
        expiry=expiry.replace(tzinfo=None) if expiry.tzinfo else expiry,
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return creds
```

- [ ] Commit:
  ```
  git add backend/src/hunt/email/oauth.py
  git commit -m "feat(email): Google OAuth 2.0 flow helpers"
  ```

---

## Phase B — Gmail Client + Classifier + Reconciler

### Task B1: Gmail client (no test — exercised in API E2E)

**Files:** `backend/src/hunt/email/gmail_client.py`

- [ ] Write `gmail_client.py`:

```python
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


@dataclass
class FetchedMail:
    provider_message_id: str
    thread_id: str | None
    from_addr: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode("ascii")).decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str:
    if not payload:
        return ""
    if payload.get("mimeType", "").startswith("text/plain") and payload.get("body", {}).get("data"):
        return _decode(payload["body"]["data"])
    for part in payload.get("parts", []) or []:
        text = _extract_body(part)
        if text:
            return text
    return ""


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def fetch_recent(creds: Credentials, *, max_results: int = 50, query: str | None = None) -> list[FetchedMail]:
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    list_resp = service.users().messages().list(
        userId="me", maxResults=max_results, q=query or "newer_than:7d"
    ).execute()
    out: list[FetchedMail] = []
    for ref in list_resp.get("messages", []) or []:
        msg = service.users().messages().get(userId="me", id=ref["id"], format="full").execute()
        headers = msg.get("payload", {}).get("headers", [])
        from_addr = _header(headers, "From")
        subject = _header(headers, "Subject")
        date_str = _header(headers, "Date")
        try:
            received = parsedate_to_datetime(date_str) if date_str else datetime.now(timezone.utc)
            if received.tzinfo is None:
                received = received.replace(tzinfo=timezone.utc)
        except Exception:
            received = datetime.now(timezone.utc)

        body_text = _extract_body(msg.get("payload", {}))
        out.append(FetchedMail(
            provider_message_id=msg["id"],
            thread_id=msg.get("threadId"),
            from_addr=from_addr,
            subject=subject,
            snippet=msg.get("snippet", ""),
            body_text=body_text,
            received_at=received,
        ))
    return out
```

- [ ] Commit:
  ```
  git add backend/src/hunt/email/gmail_client.py
  git commit -m "feat(email): Gmail API client (list + parse messages)"
  ```

---

### Task B2: Mail classifier — TDD

**Files:** `backend/src/hunt/email/classifier.py`, fixtures, `tests/test_email_classifier.py`

- [ ] Write fixtures:
  - `tests/fixtures/sample_invite.txt`:
    ```
    Subject: Interview at Acme Corp - Round 1
    From: recruiter@acme.com

    Hi Alice,

    Thanks for applying to the Senior Backend Engineer role at Acme Corp.
    We'd like to schedule a 45-minute video interview on May 5, 2026 at 3pm PT.

    Zoom link: https://zoom.us/j/12345

    Best,
    Jane Recruiter
    ```
  - `tests/fixtures/sample_rejection.txt`:
    ```
    Subject: Update on your application
    From: noreply@acme.com

    Hi Alice,

    Thank you for taking the time to apply. After careful consideration we
    have decided to move forward with other candidates.
    ```
  - `tests/fixtures/sample_offer.txt`:
    ```
    Subject: Offer Letter — Acme Corp
    From: hr@acme.com

    Hi Alice,

    We're delighted to extend an offer for the Senior Backend Engineer role.
    Compensation: $180,000 base. Start date negotiable.
    ```

- [ ] Write failing test:

```python
import os
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.email.classifier import classify, MailClassification


def _read(name: str) -> str:
    return Path(f"tests/fixtures/{name}").read_text()


def test_classify_invite():
    fake = {
        "classification": "interview_invite", "confidence": 0.95,
        "interview": {
            "company": "Acme Corp", "role": "Senior Backend Engineer",
            "scheduled_at": "2026-05-05T15:00:00-07:00",
            "format": "video", "link": "https://zoom.us/j/12345"
        },
    }
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Interview at Acme - Round 1", from_addr="r@acme.com",
                       body_text=_read("sample_invite.txt"))
    assert isinstance(out, MailClassification)
    assert out.classification == "interview_invite"
    assert out.interview is not None
    assert out.interview.company == "Acme Corp"
    assert out.interview.format == "video"


def test_classify_rejection():
    fake = {"classification": "rejection", "confidence": 0.92, "interview": None}
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Update on your application", from_addr="n@acme.com",
                       body_text=_read("sample_rejection.txt"))
    assert out.classification == "rejection"


def test_classify_offer():
    fake = {"classification": "offer", "confidence": 0.97, "interview": None}
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Offer Letter — Acme Corp", from_addr="h@acme.com",
                       body_text=_read("sample_offer.txt"))
    assert out.classification == "offer"
```

- [ ] Run failing.

- [ ] Implement `classifier.py`:

```python
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from hunt.llm.gemini import extract_json_fast


_PROMPT = """Classify a single inbox email related to a job application.

Return ONLY this JSON:
{
  "classification": "interview_invite" | "rejection" | "offer" | "spam" | "unrelated",
  "confidence": float in [0, 1],
  "interview": {
     "company": string,
     "role": string|null,
     "scheduled_at": ISO 8601 string|null,
     "format": "phone"|"video"|"onsite"|"unknown",
     "link": string|null
  } | null
}

Rules:
- "interview" is non-null ONLY when classification is "interview_invite".
- scheduled_at: extract date+time as ISO 8601 with timezone offset if mentioned. Use null if unclear.
- format: infer from "Zoom"/"Google Meet"/"video" → video; "phone"/"call" → phone; "onsite"/"in-person" → onsite.
- "rejection" = the candidate was not selected.
- "offer" = an actual job offer was extended.
- "spam" = mass marketing, recruitment spam unrelated to candidate.
- "unrelated" = anything else (newsletters, updates, system notices).

Email:
Subject: {subject}
From: {from_addr}
Body:
{body}
"""


class InterviewExtract(BaseModel):
    company: str
    role: str | None = None
    scheduled_at: datetime | None = None
    format: str | None = None
    link: str | None = None


class MailClassification(BaseModel):
    classification: str
    confidence: float
    interview: InterviewExtract | None = None


def classify(*, subject: str, from_addr: str, body_text: str) -> MailClassification:
    prompt = _PROMPT.format(subject=subject, from_addr=from_addr, body=body_text[:6000])
    data: dict[str, Any] = extract_json_fast(prompt)
    interview = None
    if data.get("interview"):
        interview = InterviewExtract(**data["interview"])
    return MailClassification(
        classification=str(data.get("classification", "unrelated")),
        confidence=float(data.get("confidence", 0.0)),
        interview=interview,
    )
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
  ```
  git add backend/src/hunt/email/classifier.py backend/tests/test_email_classifier.py backend/tests/fixtures/sample_invite.txt backend/tests/fixtures/sample_rejection.txt backend/tests/fixtures/sample_offer.txt
  git commit -m "feat(email): Gemini-based mail classifier with interview field extraction"
  ```

---

### Task B3: Reconciler — TDD

**Files:** `backend/src/hunt/email/reconciler.py`, `backend/tests/test_email_reconciler.py`

- [ ] Write failing test:

```python
import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.email.classifier import InterviewExtract, MailClassification
from hunt.email.reconciler import match_job_for_email


def test_match_by_company_name_case_insensitive():
    jobs = [
        {"id": "j1", "company": "Acme Corp"},
        {"id": "j2", "company": "Foo Inc"},
    ]
    cls = MailClassification(
        classification="rejection", confidence=0.9, interview=None
    )
    matched = match_job_for_email(
        from_addr="recruiter@acme.com", subject="update", body="from Acme Corp",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched == "j1"


def test_match_returns_none_for_unrelated():
    jobs = [{"id": "j1", "company": "Acme Corp"}]
    cls = MailClassification(classification="unrelated", confidence=0.9, interview=None)
    matched = match_job_for_email(
        from_addr="newsletter@medium.com", subject="weekly digest", body="...",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched is None


def test_invite_match_uses_extracted_company_first():
    jobs = [
        {"id": "j1", "company": "Acme Corp"},
        {"id": "j2", "company": "Stripe"},
    ]
    cls = MailClassification(
        classification="interview_invite", confidence=0.95,
        interview=InterviewExtract(company="Stripe", role="Eng", format="video"),
    )
    matched = match_job_for_email(
        from_addr="hr@example.com", subject="interview", body="...",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched == "j2"
```

- [ ] Run failing.

- [ ] Implement `reconciler.py`:

```python
from __future__ import annotations

import re

from hunt.email.classifier import MailClassification


_COMPANY_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(s: str) -> set[str]:
    return set(_COMPANY_TOKEN_RE.findall(s.lower()))


def match_job_for_email(
    *,
    from_addr: str,
    subject: str,
    body: str,
    candidate_jobs: list[dict],
    classification: MailClassification,
) -> str | None:
    """Return the best-matching Job id for the given email, or None.

    Strategy:
    1. If interview_invite → prefer the company name extracted by the classifier.
    2. Otherwise → look for any candidate company name appearing in from_addr / subject / body.
    3. Skip 'unrelated' / 'spam'.
    """
    if classification.classification in {"unrelated", "spam"}:
        return None

    if classification.classification == "interview_invite" and classification.interview:
        target = classification.interview.company
        if target:
            target_tokens = _tokens(target)
            for j in candidate_jobs:
                if target_tokens & _tokens(j["company"]):
                    return j["id"]

    haystack = " ".join([from_addr, subject, body[:1000]]).lower()
    for j in candidate_jobs:
        toks = _tokens(j["company"])
        # Require at least one token >=4 chars to match (avoid false positives on common short words)
        meaningful = {t for t in toks if len(t) >= 4}
        if any(t in haystack for t in meaningful):
            return j["id"]
    return None
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
  ```
  git add backend/src/hunt/email/reconciler.py backend/tests/test_email_reconciler.py
  git commit -m "feat(email): match emails to Jobs by company tokens"
  ```

---

### Task B4: Sync orchestrator (sync logic, no test — exercised in API)

**Files:** `backend/src/hunt/email/sync.py`

- [ ] Write `sync.py`:

```python
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from hunt.email.classifier import classify
from hunt.email.gmail_client import fetch_recent
from hunt.email.models import EmailAccount, EmailMessage, Interview
from hunt.email.oauth import credentials_from_record
from hunt.email.reconciler import match_job_for_email
from hunt.jobs.models import Job
from hunt.logging import log


_STATUS_BY_CLASS = {
    "rejection": "rejected",
    "offer": "offer",
    "interview_invite": "interview",
}


async def sync_user_email(*, user_id: str, max_results: int = 50) -> dict:
    account = await EmailAccount.find_one(EmailAccount.user_id == user_id)
    if account is None:
        return {"synced": 0, "reason": "no account connected"}

    creds = credentials_from_record(
        access_token=account.access_token,
        refresh_token=account.refresh_token,
        expiry=account.token_expiry,
    )
    # Token may have refreshed inline; persist new value if changed
    if creds.token != account.access_token:
        account.access_token = creds.token
        account.token_expiry = (creds.expiry or account.token_expiry).replace(tzinfo=timezone.utc) \
            if creds.expiry and creds.expiry.tzinfo is None else (creds.expiry or account.token_expiry)
        await account.save()

    fetched = await asyncio.to_thread(fetch_recent, creds, max_results=max_results)

    candidate_jobs = await Job.find(Job.user_id == user_id).to_list()
    job_dicts = [{"id": str(j.id), "company": j.company} for j in candidate_jobs]

    new_count = 0
    invites = 0
    for mail in fetched:
        existing = await EmailMessage.find_one(
            EmailMessage.user_id == user_id,
            EmailMessage.provider_message_id == mail.provider_message_id,
        )
        if existing:
            continue

        cls = await asyncio.to_thread(
            classify,
            subject=mail.subject,
            from_addr=mail.from_addr,
            body_text=mail.body_text,
        )
        matched_job_id = match_job_for_email(
            from_addr=mail.from_addr, subject=mail.subject, body=mail.body_text,
            candidate_jobs=job_dicts, classification=cls,
        )

        msg_doc = EmailMessage(
            user_id=user_id,
            provider_message_id=mail.provider_message_id,
            thread_id=mail.thread_id,
            from_addr=mail.from_addr,
            subject=mail.subject,
            snippet=mail.snippet,
            body_text=mail.body_text[:10000],
            received_at=mail.received_at,
            classification=cls.classification,
            classification_confidence=cls.confidence,
            matched_job_id=matched_job_id,
        )
        await msg_doc.insert()
        new_count += 1

        # Update Job status if matched
        if matched_job_id and cls.classification in _STATUS_BY_CLASS:
            job = next((j for j in candidate_jobs if str(j.id) == matched_job_id), None)
            if job is not None:
                job.status = _STATUS_BY_CLASS[cls.classification]
                await job.save()

        # Create Interview if invite
        if cls.classification == "interview_invite" and cls.interview:
            iv = Interview(
                user_id=user_id,
                job_id=matched_job_id,
                company=cls.interview.company,
                role=cls.interview.role,
                scheduled_at=cls.interview.scheduled_at,
                format=cls.interview.format,
                link=cls.interview.link,
                raw_email_id=str(msg_doc.id),
            )
            await iv.insert()
            invites += 1

    account.last_synced_at = datetime.now(timezone.utc)
    await account.save()

    log.info("email_sync_complete", user_id=user_id, fetched=len(fetched), new=new_count, invites=invites)
    return {"fetched": len(fetched), "new": new_count, "invites": invites}
```

- [ ] Commit:
  ```
  git add backend/src/hunt/email/sync.py
  git commit -m "feat(email): sync orchestrator (fetch, classify, match, persist)"
  ```

---

## Phase C — API + Frontend + Smoke

### Task C1: Email/Interviews API + main.py wiring

**Files:** `backend/src/hunt/email/router.py`, modify `main.py`

- [ ] Write `router.py`:

```python
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.email.models import (
    EmailAccount,
    EmailAccountStatus,
    EmailMessage,
    EmailMessageOut,
    Interview,
    InterviewOut,
)
from hunt.email.oauth import authorization_url, exchange_code
from hunt.email.sync import sync_user_email


email_router = APIRouter()
interviews_router = APIRouter()

# In-memory state map for OAuth (state → user_id). For multi-instance deploys,
# move to Redis. Single-process dev is fine here.
_OAUTH_STATE: dict[str, str] = {}


@email_router.get("/status", response_model=EmailAccountStatus)
async def status(user: User = Depends(get_current_user)) -> EmailAccountStatus:
    acc = await EmailAccount.find_one(EmailAccount.user_id == str(user.id))
    if acc is None:
        return EmailAccountStatus(connected=False)
    return EmailAccountStatus(connected=True, email=acc.email, last_synced_at=acc.last_synced_at)


@email_router.post("/connect")
async def connect(user: User = Depends(get_current_user)) -> dict:
    state = secrets.token_urlsafe(24)
    _OAUTH_STATE[state] = str(user.id)
    return {"authorize_url": authorization_url(state)}


@email_router.get("/oauth/callback")
async def oauth_callback(request: Request, code: str = Query(...), state: str = Query(...)):
    user_id = _OAUTH_STATE.pop(state, None)
    if user_id is None:
        raise HTTPException(400, "invalid OAuth state")
    creds, account_email, expiry = exchange_code(code)
    existing = await EmailAccount.find_one(EmailAccount.user_id == user_id)
    if existing is not None:
        existing.access_token = creds.token
        existing.refresh_token = creds.refresh_token or existing.refresh_token
        existing.token_expiry = expiry
        existing.email = account_email
        await existing.save()
    else:
        await EmailAccount(
            user_id=user_id,
            email=account_email,
            access_token=creds.token,
            refresh_token=creds.refresh_token or "",
            token_expiry=expiry,
        ).insert()
    # Redirect to frontend dashboard
    return RedirectResponse(url="http://localhost:3001/dashboard?email_connected=1")


@email_router.post("/sync")
async def sync(user: User = Depends(get_current_user)) -> dict:
    return await sync_user_email(user_id=str(user.id))


@email_router.get("/messages", response_model=list[EmailMessageOut])
async def list_messages(
    user: User = Depends(get_current_user),
    classification: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> list[EmailMessageOut]:
    q = EmailMessage.find(EmailMessage.user_id == str(user.id))
    if classification:
        q = q.find(EmailMessage.classification == classification)
    msgs = await q.sort(-EmailMessage.received_at).limit(limit).to_list()
    return [
        EmailMessageOut(
            id=str(m.id),
            from_addr=m.from_addr,
            subject=m.subject,
            snippet=m.snippet,
            classification=m.classification,
            classification_confidence=m.classification_confidence,
            matched_job_id=m.matched_job_id,
            received_at=m.received_at,
        )
        for m in msgs
    ]


@interviews_router.get("", response_model=list[InterviewOut])
async def list_interviews(
    user: User = Depends(get_current_user),
    upcoming_only: bool = Query(False),
) -> list[InterviewOut]:
    q = Interview.find(Interview.user_id == str(user.id))
    if upcoming_only:
        q = q.find(Interview.scheduled_at >= datetime.now(timezone.utc))
    items = await q.sort(Interview.scheduled_at).to_list()
    return [
        InterviewOut(
            id=str(i.id),
            job_id=i.job_id,
            company=i.company,
            role=i.role,
            scheduled_at=i.scheduled_at,
            format=i.format,
            link=i.link,
            notes=i.notes,
            created_at=i.created_at,
        )
        for i in items
    ]
```

- [ ] Modify `main.py` to include both routers:
  ```python
      from hunt.email.router import email_router, interviews_router

      app.include_router(email_router, prefix="/email", tags=["email"])
      app.include_router(interviews_router, prefix="/interviews", tags=["interviews"])
  ```
- [ ] Commit:
  ```
  git add backend/src/hunt/email/router.py backend/src/hunt/main.py
  git commit -m "feat(email): /email and /interviews REST API"
  ```

---

### Task C2: Email API E2E test (mocks Gmail + classifier)

**Files:** `backend/tests/test_email_api.py`

- [ ] Write test:

```python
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
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
  ```
  git add backend/tests/test_email_api.py
  git commit -m "test(email): API E2E for status/sync/interviews"
  ```

---

### Task C3: Frontend hooks + interviews page + dashboard tile

**Files:** `frontend/lib/email.ts`, `frontend/app/(app)/interviews/page.tsx`, modify `dashboard/page.tsx`

- [ ] Write `frontend/lib/email.ts`:

```ts
"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

export type EmailStatus = { connected: boolean; email?: string | null; last_synced_at?: string | null };
export type Interview = {
  id: string; job_id?: string | null; company: string; role?: string | null;
  scheduled_at?: string | null; format?: string | null; link?: string | null;
  notes?: string | null; created_at: string;
};

export function useEmailStatus() {
  return useQuery<EmailStatus>({ queryKey: ["email_status"], queryFn: () => api<EmailStatus>("/email/status") });
}

export function useConnectEmail() {
  return useMutation({
    mutationFn: () => api<{ authorize_url: string }>("/email/connect", { method: "POST" }),
  });
}

export function useSyncEmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ fetched: number; new: number; invites: number }>("/email/sync", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["email_status"] });
      qc.invalidateQueries({ queryKey: ["interviews"] });
    },
  });
}

export function useInterviews(opts?: { upcomingOnly?: boolean }) {
  const qs = opts?.upcomingOnly ? "?upcoming_only=true" : "";
  return useQuery<Interview[]>({
    queryKey: ["interviews", opts],
    queryFn: () => api<Interview[]>(`/interviews${qs}`),
  });
}
```

- [ ] Write `frontend/app/(app)/interviews/page.tsx`:

```tsx
"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { useInterviews } from "../../../lib/email";

export default function InterviewsPage() {
  const { data: user, isLoading } = useMe();
  const { data: items, isLoading: itemsLoading } = useInterviews();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Interviews</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>
      {itemsLoading && <p className="text-muted">Loading…</p>}
      {!itemsLoading && (!items || items.length === 0) && (
        <p className="text-muted">No interviews detected yet. Sync your email to find any.</p>
      )}
      <div className="space-y-6">
        {items?.map((i) => (
          <article key={i.id} className="border-b border-rule pb-6">
            <h3 className="font-serif text-xl">{i.company}</h3>
            <p className="text-muted">{i.role}</p>
            <p className="text-sm mt-1">
              {i.scheduled_at ? new Date(i.scheduled_at).toLocaleString() : "Time TBD"} · {i.format ?? "format unknown"}
            </p>
            {i.link && <a href={i.link} target="_blank" className="text-sm underline mt-2 inline-block">Join link</a>}
          </article>
        ))}
      </div>
    </main>
  );
}
```

- [ ] Modify `frontend/app/(app)/dashboard/page.tsx` — add Email tile after the Jobs tile (still inside `{hasPersona && (...)}` siblings):

```tsx
      {hasPersona && (
        <EmailTile />
      )}
```

And add at the bottom of the file:

```tsx
function EmailTile() {
  const router = useRouter();
  const { data: status } = useEmailStatus();
  const connect = useConnectEmail();
  const sync = useSyncEmail();

  return (
    <section className="border border-rule p-6">
      <h2 className="font-serif text-2xl">Email & Interviews</h2>
      {status?.connected ? (
        <>
          <p className="text-muted mt-2">Connected as <span className="text-ink">{status.email}</span></p>
          <p className="text-muted text-sm">Last synced: {status.last_synced_at ? new Date(status.last_synced_at).toLocaleString() : "never"}</p>
          <div className="mt-4 flex gap-3">
            <button onClick={() => sync.mutate()} disabled={sync.isPending} className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition disabled:opacity-40">
              {sync.isPending ? "Syncing…" : "Sync now"}
            </button>
            <button onClick={() => router.push("/interviews")} className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">
              View interviews
            </button>
          </div>
          {sync.data && <p className="text-sm text-muted mt-3">+{sync.data.new} new · {sync.data.invites} interview invites</p>}
        </>
      ) : (
        <>
          <p className="text-muted mt-2">Connect Gmail so HUNT can spot interview invites and rejections.</p>
          <button
            onClick={async () => {
              try {
                const { authorize_url } = await connect.mutateAsync();
                window.location.href = authorize_url;
              } catch (e) {
                alert((e as Error).message);
              }
            }}
            disabled={connect.isPending}
            className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {connect.isPending ? "…" : "Connect Gmail"}
          </button>
        </>
      )}
    </section>
  );
}
```

And add the imports at the top of `dashboard/page.tsx`:
```tsx
import { useConnectEmail, useEmailStatus, useSyncEmail } from "../../../lib/email";
```

- [ ] Commit:
  ```
  git add frontend/lib/email.ts "frontend/app/(app)/interviews/page.tsx" "frontend/app/(app)/dashboard/page.tsx"
  git commit -m "feat(frontend): Email connect/sync tile on dashboard + interviews page"
  ```

---

### Task C4: Run all tests + tag

- [ ] Full suite:
  ```
  docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
  ```
  Expect ≥ 64 passed (55 prior + 3 classifier + 3 reconciler + 3 api = 64).

- [ ] Live smoke is **partial** without Google OAuth credentials. If `GOOGLE_CLIENT_ID` is empty, `/email/connect` returns 500 — that's expected. Document this as a setup step in README.

- [ ] Tag:
  ```
  git tag -a sp4-email-status-tracker -m "SP-4 complete: Gmail integration + classification + interview detection"
  ```

- [ ] Update README sub-project status table — SP-4 ✅, SP-5 ⏳ Next. Commit.

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 64 passed
- [ ] OAuth flow works (live, with user-supplied Google credentials): `/email/connect` → Google consent → `/email/oauth/callback` → token persisted
- [ ] `/email/sync` fetches recent inbox, classifies each, persists EmailMessage, updates Job.status, creates Interview docs for invites
- [ ] `/interviews` returns scheduled + past interviews
- [ ] Frontend dashboard shows Connect Gmail button (unconnected) or Sync/View buttons (connected)
- [ ] `/interviews` page renders detected interviews

## Out of Scope

- Background scheduler — moved to SP-4.5 (a 5-min follow-up: asyncio.create_task in lifespan)
- Outlook / IMAP support
- Reply drafting (HITL — SP-5)
- Calendar integration
