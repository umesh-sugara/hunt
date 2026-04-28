from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import AsyncIterator

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from hunt.auth.dependencies import COOKIE_NAME, get_current_user
from hunt.auth.models import Session, User
from hunt.auth.tokens import decode_session_token, hash_session_token
from hunt.cockpit.bus import event_bus
from hunt.cockpit.models import AgentEvent, AgentEventOut
from hunt.utils.time import as_utc


router = APIRouter()


def _to_out(evt: AgentEvent) -> AgentEventOut:
    return AgentEventOut(
        id=str(evt.id),
        kind=evt.kind,
        agent=evt.agent,
        summary=evt.summary,
        severity=evt.severity,
        payload=evt.payload,
        occurred_at=as_utc(evt.occurred_at),
    )


@router.get("/events", response_model=list[AgentEventOut])
async def list_events(
    user: User = Depends(get_current_user),
    limit: int = Query(100, ge=1, le=500),
    kind: str | None = Query(None),
) -> list[AgentEventOut]:
    q = AgentEvent.find(AgentEvent.user_id == str(user.id))
    if kind:
        q = q.find(AgentEvent.kind == kind)
    items = await q.sort(-AgentEvent.occurred_at).limit(limit).to_list()
    return [_to_out(e) for e in items]


async def _resolve_user_from_cookie(token: str | None) -> User:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not authenticated")
    try:
        payload = decode_session_token(token)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid session") from None
    sess = await Session.find_one(Session.token_hash == hash_session_token(token))
    if sess is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session revoked")
    if as_utc(sess.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired")
    from beanie import PydanticObjectId
    user = await User.get(PydanticObjectId(payload["sub"]))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found")
    return user


@router.get("/stream")
async def stream(
    request: Request,
    hunt_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    """SSE stream of agent events for the authenticated user."""
    user = await _resolve_user_from_cookie(hunt_session)
    user_id = str(user.id)

    async def gen() -> AsyncIterator[bytes]:
        # Send a hello event so the client knows we're connected
        yield b": connected\n\n"
        try:
            async for evt in event_bus.subscribe(user_id):
                if await request.is_disconnected():
                    break
                payload = json.dumps({
                    "id": str(evt.id),
                    "kind": evt.kind,
                    "agent": evt.agent,
                    "summary": evt.summary,
                    "severity": evt.severity,
                    "payload": evt.payload,
                    "occurred_at": as_utc(evt.occurred_at).isoformat(),
                })
                yield f"data: {payload}\n\n".encode("utf-8")
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
