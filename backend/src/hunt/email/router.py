from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.config import get_settings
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
    return RedirectResponse(url=f"{str(get_settings().frontend_base_url).rstrip('/')}/dashboard?email_connected=1")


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
