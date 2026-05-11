"""Per-platform active-hours windowing.

Indian platforms (Naukri, Foundit, Indeed-IN) check time-of-day in IST
(India Standard Time = UTC+5:30) to mimic plausible human activity windows.

LinkedIn deserves the tightest window because its detection is the sharpest:
the human pattern is "check during work hours, in two short bursts."

Global platforms (Wellfound) accept submissions 24/7.

Returns `(is_active, reason)`. `reason` is the string code stored on
Application.skip_reason when the platform is outside its window.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

# IST is UTC+5:30
_IST_OFFSET = timedelta(hours=5, minutes=30)
_IST_TZ = timezone(_IST_OFFSET, name="IST")


# Windows are *closed-open* intervals [start, end) in the platform's local TZ.
# Each entry: (start_time, end_time, tz)
ACTIVE_HOURS: dict[str, list[tuple[time, time, timezone]]] = {
    "linkedin_easy_apply": [
        (time(9, 0), time(11, 0), _IST_TZ),
        (time(14, 0), time(16, 0), _IST_TZ),
    ],
    "naukri": [
        (time(9, 0), time(21, 0), _IST_TZ),
    ],
    "foundit": [
        (time(9, 0), time(21, 0), _IST_TZ),
    ],
    "indeed": [
        (time(8, 0), time(22, 0), _IST_TZ),
    ],
    # Wellfound: global, 24/7
    "wellfound": [
        (time(0, 0), time(23, 59, 59, 999999), timezone.utc),
    ],
}


def _in_window(local_time: time, start: time, end: time) -> bool:
    """Inclusive-lower, exclusive-upper check, handling wrap-past-midnight."""
    if start <= end:
        return start <= local_time < end
    # window wraps midnight (e.g. 22:00 -> 02:00)
    return local_time >= start or local_time < end


def is_active(platform: str, now_utc: datetime | None = None) -> tuple[bool, str]:
    """Return (allowed, reason) for the given platform at the given UTC time."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    windows = ACTIVE_HOURS.get(platform)
    if windows is None:
        return False, "unknown_platform"

    for start, end, tz in windows:
        local_now = now_utc.astimezone(tz).time()
        if _in_window(local_now, start, end):
            return True, ""

    return False, "outside_active_hours"
