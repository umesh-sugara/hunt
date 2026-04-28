import os
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.email.classifier import classify, MailClassification


def _read(name: str) -> str:
    return Path(f"tests/fixtures/{name}").read_text()


def test_classify_invite():
    fake = {
        "classification": "interview_invite", "confidence": 0.95,
        "interview": {
            "company": "Acme Corp", "role": "Senior Backend Engineer",
            "scheduled_at": "2026-05-05T15:00:00-07:00",
            "format": "video", "link": "https://zoom.us/j/12345"
        },
    }
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Interview at Acme - Round 1", from_addr="r@acme.com",
                       body_text=_read("sample_invite.txt"))
    assert isinstance(out, MailClassification)
    assert out.classification == "interview_invite"
    assert out.interview is not None
    assert out.interview.company == "Acme Corp"
    assert out.interview.format == "video"


def test_classify_rejection():
    fake = {"classification": "rejection", "confidence": 0.92, "interview": None}
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Update on your application", from_addr="n@acme.com",
                       body_text=_read("sample_rejection.txt"))
    assert out.classification == "rejection"


def test_classify_offer():
    fake = {"classification": "offer", "confidence": 0.97, "interview": None}
    with patch("hunt.email.classifier.extract_json_fast", return_value=fake):
        out = classify(subject="Offer Letter — Acme Corp", from_addr="h@acme.com",
                       body_text=_read("sample_offer.txt"))
    assert out.classification == "offer"
