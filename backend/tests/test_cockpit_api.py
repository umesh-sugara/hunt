import os

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_events_requires_auth(client):
    r = await client.get("/cockpit/events")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_events_returns_emitted(client):
    await client.post("/auth/signup", json={"email": "ck@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()

    from hunt.cockpit.bus import event_bus
    await event_bus.emit(user_id=me["id"], kind="test_event", agent="t", summary="hello world")

    r = await client.get("/cockpit/events?limit=10")
    assert r.status_code == 200
    items = r.json()
    assert len(items) >= 1
    assert items[0]["kind"] == "test_event"
    assert items[0]["summary"] == "hello world"


@pytest.mark.asyncio
async def test_events_filtered_by_kind(client):
    await client.post("/auth/signup", json={"email": "ck2@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()

    from hunt.cockpit.bus import event_bus
    await event_bus.emit(user_id=me["id"], kind="alpha", agent="a", summary="A")
    await event_bus.emit(user_id=me["id"], kind="beta", agent="b", summary="B")

    r = await client.get("/cockpit/events?kind=alpha")
    items = r.json()
    assert all(i["kind"] == "alpha" for i in items)
    assert len(items) >= 1
