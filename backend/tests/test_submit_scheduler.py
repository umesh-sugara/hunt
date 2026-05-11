import os
from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.submit.safety.scheduler import is_active

# IST = UTC + 5:30
_IST = timezone(timedelta(hours=5, minutes=30))


def _utc_from_ist(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    ist_dt = datetime(year, month, day, hour, minute, tzinfo=_IST)
    return ist_dt.astimezone(timezone.utc)


def test_linkedin_inside_morning_window():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 10, 30))
    assert ok is True
    assert reason == ""


def test_linkedin_outside_lunch_gap():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 12, 30))
    assert ok is False
    assert reason == "outside_active_hours"


def test_linkedin_inside_afternoon_window():
    ok, _ = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 15, 0))
    assert ok is True


def test_linkedin_before_window():
    ok, reason = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 7, 0))
    assert ok is False
    assert reason == "outside_active_hours"


def test_linkedin_after_window():
    ok, _ = is_active("linkedin_easy_apply", _utc_from_ist(2026, 5, 11, 23, 30))
    assert ok is False


def test_naukri_during_indian_workday():
    ok, _ = is_active("naukri", _utc_from_ist(2026, 5, 11, 14, 0))
    assert ok is True


def test_naukri_late_night():
    ok, _ = is_active("naukri", _utc_from_ist(2026, 5, 11, 23, 0))
    assert ok is False


def test_wellfound_is_24_7():
    # 3 AM IST → 21:30 UTC previous day
    ok, _ = is_active("wellfound", _utc_from_ist(2026, 5, 11, 3, 0))
    assert ok is True
    # noon UTC also fine
    ok, _ = is_active("wellfound", datetime(2026, 5, 11, 12, 0, tzinfo=timezone.utc))
    assert ok is True


def test_unknown_platform():
    ok, reason = is_active("made_up", datetime.now(timezone.utc))
    assert ok is False
    assert reason == "unknown_platform"


@freeze_time("2026-05-11 04:30:00")  # = IST 10:00
def test_uses_current_time_when_no_arg():
    # 04:30 UTC = 10:00 IST → inside LinkedIn morning window
    ok, _ = is_active("linkedin_easy_apply")
    assert ok is True


def test_naive_datetime_treated_as_utc():
    """If caller passes a naive datetime, treat as UTC and still resolve correctly."""
    naive = datetime(2026, 5, 11, 4, 30)  # = IST 10:00 once interpreted as UTC
    ok, _ = is_active("linkedin_easy_apply", naive)
    assert ok is True
