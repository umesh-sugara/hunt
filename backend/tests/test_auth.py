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


@pytest.mark.asyncio
async def test_logout_with_stale_cookie_returns_204(client):
    from hunt.auth.models import Session

    await client.post("/auth/signup", json={"email": "stale@b.co", "password": "hunter2!"})
    cookie_value = client.cookies.get("hunt_session")
    assert cookie_value is not None

    # Wipe all sessions directly so the cookie becomes stale
    sessions = await Session.find_all().to_list()
    for s in sessions:
        await s.delete()

    r = await client.post("/auth/logout")
    assert r.status_code == 204
