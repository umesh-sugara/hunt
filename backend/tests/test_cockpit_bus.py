import os
import asyncio

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.cockpit.bus import EventBus
from hunt.cockpit.models import AgentEvent


@pytest.mark.asyncio
async def test_emit_persists_event(client):
    bus = EventBus()
    await bus.emit(user_id="u1", kind="test", agent="t", summary="hello")
    found = await AgentEvent.find_one(AgentEvent.user_id == "u1")
    assert found is not None
    assert found.kind == "test"
    assert found.summary == "hello"


@pytest.mark.asyncio
async def test_subscribe_receives_emitted_event(client):
    bus = EventBus()
    received: list[AgentEvent] = []

    async def listen():
        async for evt in bus.subscribe("u2"):
            received.append(evt)
            if len(received) >= 1:
                return

    task = asyncio.create_task(listen())
    await asyncio.sleep(0.01)
    await bus.emit(user_id="u2", kind="ping", agent="t", summary="hi")
    await asyncio.wait_for(task, timeout=1.0)
    assert len(received) == 1
    assert received[0].kind == "ping"


@pytest.mark.asyncio
async def test_subscribe_isolated_per_user(client):
    bus = EventBus()
    received: list[AgentEvent] = []

    async def listen():
        async for evt in bus.subscribe("u-a"):
            received.append(evt)
            if received:
                return

    task = asyncio.create_task(listen())
    await asyncio.sleep(0.01)
    await bus.emit(user_id="u-other", kind="ignored", agent="t", summary="not for u-a")
    await bus.emit(user_id="u-a", kind="for-me", agent="t", summary="yes")
    await asyncio.wait_for(task, timeout=1.0)
    assert len(received) == 1
    assert received[0].kind == "for-me"
