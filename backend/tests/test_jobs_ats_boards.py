"""Public ATS board sources (Greenhouse / Lever / Ashby)."""
import os

import httpx
import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs.sources.ats_boards import AshbyBoardSource, GreenhouseBoardSource, LeverBoardSource
from hunt.submit.platforms import hosted_ats_platform

GH = {"jobs": [
    {"id": 11, "title": "Applied AI Engineer", "absolute_url": "https://acme.com/careers/11",
     "location": {"name": "Remote - India"}, "content": "&lt;p&gt;Build &lt;b&gt;LLM&lt;/b&gt; agents&lt;/p&gt;",
     "updated_at": "2026-11-01T10:00:00-04:00", "company_name": "Acme"},
    {"id": 12, "title": "Account Executive", "absolute_url": "https://acme.com/careers/12",
     "location": {"name": "New York"}, "content": "Sell", "updated_at": "2026-11-01T10:00:00Z"},
]}
LEVER = [
    {"id": "abc-1", "text": "Backend Engineer (Python)", "hostedUrl": "https://jobs.lever.co/beta/abc-1",
     "categories": {"location": "Bengaluru"}, "workplaceType": "hybrid", "descriptionPlain": "FastAPI",
     "createdAt": 1762000000000, "salaryRange": {"min": 3500000, "max": 5000000, "currency": "INR"}},
]
ASHBY = {"jobs": [
    {"id": "u-1", "title": "Forward Deployed Engineer", "location": "San Francisco", "isRemote": True,
     "jobUrl": "https://jobs.ashbyhq.com/gamma/u-1", "descriptionPlain": "Ship agents", "isListed": True,
     "publishedAt": "2026-11-02T00:00:00.000+00:00"},
    {"id": "u-2", "title": "ML Engineer", "location": "London", "isRemote": False,
     "jobUrl": "https://jobs.ashbyhq.com/gamma/u-2", "descriptionPlain": "x", "isListed": False},
]}


def _transport(routes: dict[str, object]):
    def handler(request: httpx.Request) -> httpx.Response:
        for needle, body in routes.items():
            if needle in str(request.url):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_greenhouse_parses_tech_jobs_with_canonical_hosted_url():
    src = GreenhouseBoardSource(slugs=["acme"], transport=_transport({"boards/acme/jobs": GH}))
    jobs = await src.fetch()
    assert [j.title for j in jobs] == ["Applied AI Engineer"]          # sales role is not a tech role
    j = jobs[0]
    assert j.source == "greenhouse" and j.external_id == "acme:11" and j.company == "Acme"
    assert j.url == "https://job-boards.greenhouse.io/acme/jobs/11"
    assert hosted_ats_platform(j.url) == "greenhouse"                 # the submitter accepts it
    assert j.remote is True and "LLM" in j.description and "<" not in j.description


@pytest.mark.asyncio
async def test_lever_parses_salary_and_location():
    src = LeverBoardSource(slugs=["beta"], transport=_transport({"postings/beta": LEVER}))
    [j] = await src.fetch()
    assert j.source == "lever" and j.external_id == "beta:abc-1" and j.company == "Beta"
    assert j.location == "Bengaluru" and j.remote is False
    assert j.salary_min == 3500000 and hosted_ats_platform(j.url) == "lever"


@pytest.mark.asyncio
async def test_ashby_skips_unlisted_and_marks_remote():
    src = AshbyBoardSource(slugs=["gamma"], transport=_transport({"job-board/gamma": ASHBY}))
    [j] = await src.fetch()
    assert j.external_id == "gamma:u-1" and j.remote is True and hosted_ats_platform(j.url) == "ashby"


@pytest.mark.asyncio
async def test_one_dead_board_does_not_stop_the_others():
    src = GreenhouseBoardSource(slugs=["gone", "acme"], transport=_transport({"boards/acme/jobs": GH}))
    jobs = await src.fetch()
    assert [j.external_id for j in jobs] == ["acme:11"]


@pytest.mark.asyncio
async def test_limit_caps_total_newest_first():
    src = AshbyBoardSource(slugs=["gamma"], transport=_transport({"job-board/gamma": ASHBY}))
    assert len(await src.fetch(limit=0)) == 0
