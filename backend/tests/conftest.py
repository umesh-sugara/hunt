import os
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("AUTH_SESSION_DAYS", "30")
# Never let the real outreach ledger decide test outcomes.
os.environ.setdefault("OUTREACH_LEDGER_PATH", os.path.join(os.path.dirname(__file__), "_no_ledger.csv"))

from hunt.config import get_settings  # noqa: E402
from hunt.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_url_negative_cache():
    """The 60s negative cache for inconclusive URL probes is process state; never let it leak between tests."""
    from hunt.submit import orchestrator as orch
    orch._URL_NEGATIVE_CACHE.clear()
    yield
    orch._URL_NEGATIVE_CACHE.clear()


@pytest_asyncio.fixture
async def app():
    settings = get_settings()
    assert settings.mongodb_db_name.endswith("_test"), (
        f"Refusing to drop database {settings.mongodb_db_name!r}: "
        "test fixture only operates on databases ending in '_test'."
    )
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
