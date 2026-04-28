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
        from_addr="hr@example.com", subject="interview", body="...",
        candidate_jobs=jobs, classification=cls,
    )
    assert matched == "j2"
