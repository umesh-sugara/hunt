import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.reflect.aggregator import OutcomeStats, aggregate_outcomes


@pytest.mark.asyncio
async def test_aggregate_returns_stats(client):
    await client.post("/auth/signup", json={"email": "agg@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    # Insert 3 jobs with mixed statuses
    for i, status in enumerate(["shortlisted", "rejected", "interview"]):
        j = Job(
            user_id=user_id, source="remotive", external_id=f"a{i}",
            title=f"Eng {i}", company=f"Co {i}", url=f"https://x.co/{i}",
            description="…", legitimacy_score=0.9, legitimacy_reasons=["ok"],
            match_score=0.8, rank_score=0.85, status=status,
        )
        await j.insert()

    stats = await aggregate_outcomes(user_id=user_id)
    assert isinstance(stats, OutcomeStats)
    assert stats.total_jobs == 3
    assert stats.by_status["shortlisted"] == 1
    assert stats.by_status["rejected"] == 1
    assert stats.by_status["interview"] == 1
    assert stats.response_rate >= 0
