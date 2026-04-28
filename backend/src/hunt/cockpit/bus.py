from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import AsyncIterator

from hunt.cockpit.models import AgentEvent
from hunt.logging import log


class EventBus:
    """Per-process asyncio pub/sub. Persists every event to MongoDB AND fans out to subscribers."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[AgentEvent]]] = defaultdict(set)

    async def emit(
        self,
        *,
        user_id: str,
        kind: str,
        agent: str,
        summary: str,
        severity: str = "info",
        payload: dict | None = None,
    ) -> AgentEvent:
        evt = AgentEvent(
            user_id=user_id, kind=kind, agent=agent,
            summary=summary, severity=severity, payload=payload or {},
        )
        try:
            await evt.insert()
        except Exception as exc:
            log.warning("event_insert_failed", kind=kind, error=str(exc))

        for q in list(self._subscribers.get(user_id, set())):
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                pass
        return evt

    async def subscribe(self, user_id: str) -> AsyncIterator[AgentEvent]:
        q: asyncio.Queue[AgentEvent] = asyncio.Queue(maxsize=200)
        self._subscribers[user_id].add(q)
        try:
            while True:
                evt = await q.get()
                yield evt
        finally:
            self._subscribers[user_id].discard(q)


event_bus = EventBus()
