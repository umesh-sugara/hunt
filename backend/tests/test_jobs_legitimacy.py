import os
from unittest.mock import patch

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake-for-tests")

from hunt.jobs.legitimacy import score_legitimacy
from hunt.jobs.models import RawJob


def _job(**overrides) -> RawJob:
    base = dict(
        source="test",
        external_id="x",
        title="Senior Engineer",
        company="Acme",
        url="https://acme.com/careers/1",
        description="We are hiring an engineer with strong python skills.",
    )
    base.update(overrides)
    return RawJob(**base)


def test_legitimacy_high_for_normal_job():
    fake = {"score": 0.92, "reasons": ["clear job description", "real company URL"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, reasons = score_legitimacy(_job())
    assert score == 0.92
    assert "clear job description" in reasons


def test_legitimacy_low_for_suspicious_job():
    fake = {"score": 0.30, "reasons": ["pay-to-apply", "vague description"]}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, reasons = score_legitimacy(_job(description="Pay $99 to apply!"))
    assert score < 0.5


def test_legitimacy_clamps_to_unit_interval():
    fake = {"score": 1.7, "reasons": []}
    with patch("hunt.jobs.legitimacy.extract_json_fast", return_value=fake):
        score, _ = score_legitimacy(_job())
    assert 0.0 <= score <= 1.0
