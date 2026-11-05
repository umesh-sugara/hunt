import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.email.classifier import InterviewExtract, MailClassification
from hunt.email.reconciler import match_job_for_email


def test_match_by_company_name_case_insensitive():
    jobs = [
        {"id": "j1", "company": "Acme Corp"},
        {"id": "j2", "company": "Foo Inc"},
    ]
    cls = MailClassification(
        classification="rejection", confidence=0.9, interview=None
    )
    matched = match_job_for_email(
        from_addr="recruiter@acme.com", subject="update", body="from Acme Corp",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched == "j1"


def test_match_returns_none_for_unrelated():
    jobs = [{"id": "j1", "company": "Acme Corp"}]
    cls = MailClassification(classification="unrelated", confidence=0.9, interview=None)
    matched = match_job_for_email(
        from_addr="newsletter@medium.com", subject="weekly digest", body="...",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched is None


def test_invite_match_uses_extracted_company_first():
    jobs = [
        {"id": "j1", "company": "Acme Corp"},
        {"id": "j2", "company": "Stripe"},
    ]
    cls = MailClassification(
        classification="interview_invite", confidence=0.95,
        interview=InterviewExtract(company="Stripe", role="Eng", format="video"),
    )
    matched = match_job_for_email(
        from_addr="hr@example.com", subject="interview", body="Stripe interview",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched == "j2"


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("body,expected", [
    ("Adobe application update", None),
    ("Adobe job ID: R171487 update", "a"),
    ("Adobe job ID R171487 and requisition R170864", None),
    ("Adobe invoice R171487", None),
    ("Adobe job 2026", None),
])
def test_duplicate_company_reply_requires_explicit_unique_job(body, expected, reverse):
    jobs = [{"id": "a", "company": "Adobe", "external_id": "R171487"},
            {"id": "b", "company": "Adobe", "external_id": "R170864"}]
    if reverse: jobs.reverse()
    cls = MailClassification(classification="rejection", confidence=.99)
    assert match_job_for_email(from_addr="hr@adobe.com", subject="Update", body=body,
        candidate_jobs=jobs, classification=cls) == expected


@pytest.mark.parametrize("company,body", [
    ("Acme Corp", "Our corporation reviewed the application"),
    ("Stripe", "Striped shirts"),
    ("Acme Labs", "Acme Logistics replied"),
])
def test_company_substring_and_generic_suffix_do_not_link(company, body):
    cls = MailClassification(classification="rejection", confidence=.99)
    assert match_job_for_email(from_addr="hr@other.example", subject="Update", body=body,
        candidate_jobs=[{"id":"a","company":company}], classification=cls) is None


def test_duplicate_external_id_and_conflicting_company_stay_unlinked():
    cls = MailClassification(classification="rejection", confidence=.99)
    jobs = [{"id":"a","company":"Adobe","external_id":"2026"},
            {"id":"b","company":"Optum","external_id":"2026"}]
    assert match_job_for_email(from_addr="hr@example.com",subject="Job ID 2026",body="",
        candidate_jobs=jobs,classification=cls) is None
    jobs[1]["external_id"] = "2370168"
    assert match_job_for_email(from_addr="hr@optum.com",subject="Job ID 2026",body="Optum update",
        candidate_jobs=jobs,classification=cls) is None


def test_classifier_company_alone_cannot_link_job():
    cls = MailClassification(classification="interview_invite",confidence=.99,
        interview=InterviewExtract(company="Stripe",role="Engineer",format="video"))
    assert match_job_for_email(from_addr="hr@example.com",subject="Interview",body="",
        candidate_jobs=[{"id":"a","company":"Stripe"}],classification=cls) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("race", [False, True])
async def test_sync_unsubmitted_jobs_excluded_unmatched_records_retained(monkeypatch, race):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from hunt.email import sync
    from hunt.cockpit.bus import event_bus
    saved = []
    account = SimpleNamespace(access_token="fixture", refresh_token="fixture",token_expiry=None,save=AsyncMock())
    class Accounts:
        user_id = "user_id"
        find_one = AsyncMock(return_value=account)
    class Messages:
        user_id = "user_id"
        provider_message_id = "provider_message_id"
        find_one = AsyncMock(return_value=None)
        def __init__(self, **values): self.__dict__.update(values);self.id="message"
        async def insert(self): saved.append(self)
    class Interviews(Messages): pass
    job=SimpleNamespace(id="job",company="Adobe",external_id="R171487",url="https://careers.example/role",status="applied")
    async def conditional_update(query, update):
        assert query == {"_id":"job","user_id":"owner","status":"applied"}
        assert update == {"$set":{"status":"interview"}}
        # Simulate another worker already promoting the DB row to offer.
        return SimpleNamespace(modified_count=0)
    collection=SimpleNamespace(update_one=AsyncMock(side_effect=conditional_update))
    class Jobs:
        @staticmethod
        def get_motor_collection(): return collection
        @staticmethod
        def find(query):
            assert query == {"user_id":"owner","status":{"$in":["applied","interview","offer","rejected","ghosted"]}}
            return SimpleNamespace(to_list=AsyncMock(return_value=[job] if race else []))
    # Fake query comparison attributes; no real DB/provider credentials.
    class QueryField:
        def __eq__(self, value): return value
    Accounts.user_id=Messages.user_id=Messages.provider_message_id=QueryField()
    monkeypatch.setattr(sync,"EmailAccount",Accounts);monkeypatch.setattr(sync,"EmailMessage",Messages)
    monkeypatch.setattr(sync,"Interview",Interviews);monkeypatch.setattr(sync,"Job",Jobs)
    monkeypatch.setattr(sync,"credentials_from_record",lambda **kwargs:SimpleNamespace(token="fixture"))
    mail=SimpleNamespace(provider_message_id="mail",thread_id="thread",from_addr="hr@adobe.com",subject="Interview",body_text="Adobe interview",snippet="Interview",received_at=datetime.now(timezone.utc))
    monkeypatch.setattr(sync,"fetch_recent",lambda *args,**kwargs:[mail])
    monkeypatch.setattr(sync,"classify",lambda **kwargs:MailClassification(classification="interview_invite",confidence=.99,interview=InterviewExtract(company="Adobe",role="Engineer",format="video")))
    monkeypatch.setattr(event_bus,"emit",AsyncMock())
    result=await sync.sync_user_email(user_id="owner")
    assert result["new"]==1 and result["invites"]==1
    assert len(saved)==2
    assert saved[0].matched_job_id == ("job" if race else None)
    assert saved[1].job_id == ("job" if race else None)
    assert job.status == "applied"  # Failed CAS never mutates the stale object.
    assert collection.update_one.await_count == (1 if race else 0)


def test_exact_job_url_disambiguates_company_reply():
    cls=MailClassification(classification="rejection",confidence=.99)
    jobs=[{"id":"a","company":"Adobe","url":"https://careers.example/jobs/a"},
          {"id":"b","company":"Adobe","url":"https://careers.example/jobs/b"}]
    assert match_job_for_email(from_addr="hr@adobe.com",subject="Update",body="Adobe https://careers.example/jobs/b",
        candidate_jobs=jobs,classification=cls)=="b"


@pytest.mark.parametrize('body,expected', [
    ('Adobe received your application.', None),
    ('Adobe received your application for Job ID R171487.', 'a'),
    ('Adobe received your application: https://careers.example/jobs/a', 'a'),
    ('Optum received your application for Job ID R171487.', None),
    ('Adobe Job ID R171487 and Job ID R171488', None),
])
def test_receipt_requires_explicit_unique_identity(body, expected):
    cls = MailClassification(classification='application_receipt', confidence=.99)
    jobs = [{'id':'a','company':'Adobe','external_id':'R171487','url':'https://careers.example/jobs/a'},
            {'id':'b','company':'Optum','external_id':'R171488','url':'https://careers.example/jobs/b'}]
    assert match_job_for_email(from_addr='hr@example.com', subject='Application received',
        body=body, candidate_jobs=jobs, classification=cls) == expected
