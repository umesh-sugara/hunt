"""SUBMIT_DISABLED_PLATFORMS switches platforms off for shortlisting, preparation and submission."""
from types import SimpleNamespace

import pytest

from hunt.config import get_settings


@pytest.fixture
def disabled(monkeypatch):
    def set_value(value: str):
        monkeypatch.setenv("SUBMIT_DISABLED_PLATFORMS", value)
        get_settings.cache_clear()
    yield set_value
    monkeypatch.delenv("SUBMIT_DISABLED_PLATFORMS", raising=False)
    get_settings.cache_clear()


def test_default_disables_nothing(disabled):
    from hunt.submit.orchestrator import SUBMITTER_REGISTRY, disabled_platforms, get_submitter
    disabled("")
    assert disabled_platforms() == set()
    assert get_submitter("naukri") is SUBMITTER_REGISTRY["naukri"]


def test_listed_platforms_have_no_submitter(disabled):
    from hunt.submit.orchestrator import SUBMITTER_REGISTRY, get_submitter
    disabled(" Naukri, foundit ,linkedin")
    assert get_submitter("naukri") is None and get_submitter("foundit") is None
    assert get_submitter("linkedin_easy_apply") is None and get_submitter("linkedin") is None
    assert get_submitter("greenhouse") is SUBMITTER_REGISTRY["greenhouse"]
    assert get_submitter(None) is None


async def test_auto_shortlist_leaves_disabled_jobs_discovered(disabled, monkeypatch):
    from hunt.jobs.models import Job
    from hunt.submit import orchestrator
    from hunt.submit.safety import blacklist, scheduler
    disabled("naukri")
    pages = [[SimpleNamespace(id="n", company="Acme", source="naukri", url="https://www.naukri.com/job-1", title="ML"),
              SimpleNamespace(id="g", company="Foo", source="greenhouse",
                              url="https://job-boards.greenhouse.io/foo/jobs/1", title="ML")], []]
    marks = []
    class Find:
        def __init__(self, condition): pass
        def sort(self, *a): return self
        def limit(self, n): return self
        async def to_list(self): return pages.pop(0)
    async def update_many(condition, mutation):
        marks.append((condition, mutation)); return SimpleNamespace(modified_count=len(condition["_id"]["$in"]))
    async def count_documents(condition): return 0
    async def attempted(user_id): return []
    async def prefixes(user_id): return []
    monkeypatch.setattr(Job, "rank_score", 0, raising=False)   # sort key; Beanie is not initialised here
    monkeypatch.setattr(Job, "find", Find)
    monkeypatch.setattr(Job, "get_motor_collection",
                        lambda: SimpleNamespace(update_many=update_many, count_documents=count_documents))
    monkeypatch.setattr(orchestrator, "_attempted_job_ids", attempted)
    monkeypatch.setattr(blacklist, "blacklist_prefixes", prefixes)
    assert await scheduler.auto_shortlist("u1", 2) == 1
    # only the Greenhouse job is shortlisted; the Naukri job is neither shortlisted nor marked skipped
    assert marks == [({"_id": {"$in": ["g"]}, "user_id": "u1", "status": "discovered"},
                      {"$set": {"status": "shortlisted"}})]
