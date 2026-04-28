import json
import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs.sources.remotive import RemotiveSource


@pytest.mark.asyncio
async def test_remotive_fetch_parses_jobs():
    fixture = json.loads(Path("tests/fixtures/sample_remotive.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)
    src = RemotiveSource(transport=transport)
    jobs = await src.fetch(query="python")
    assert len(jobs) == 2
    py = next(j for j in jobs if j.external_id == "1001")
    assert py.title == "Senior Python Engineer"
    assert py.company == "Acme"
    assert py.remote is True
    assert py.salary_min and py.salary_min >= 120000
