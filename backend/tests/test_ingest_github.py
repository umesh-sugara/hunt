import json
import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.ingest import github


@pytest.mark.asyncio
async def test_fetch_user_repos_filters_forks_and_archived():
    fixture = json.loads(Path("tests/fixtures/sample_github_repo.json").read_text())

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/users/alice/repos"
        return httpx.Response(200, json=fixture)

    transport = httpx.MockTransport(handler)
    repos = await github.fetch_user_repos("alice", transport=transport)
    names = [r.name for r in repos]
    assert names == ["hunt"]
    assert repos[0].stars == 42
    assert repos[0].primary_language == "Python"
