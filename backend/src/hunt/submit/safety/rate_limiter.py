"""Per-platform daily rate limiter, Mongo-backed with atomic $inc.

Caps live in code (not config) so they're versioned with the codebase.
Counters reset at UTC midnight (date_iso flips).

Concurrent `check_and_reserve` calls on the same (user, platform, date) are
serialized via `findOneAndUpdate($inc)` which is atomic at the Mongo server.
If the post-increment count exceeds the cap, we immediately decrement and
return `allowed=False`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from pymongo import ReturnDocument

from hunt.submit.models import RateLimitState

# Daily caps per platform. Tunable via PR; not env-driven.
DAILY_CAPS: dict[str, int] = {
    "workday": 10,
    "greenhouse": 10,
    "lever": 10,
    "ashby": 10,
    "naukri": 25,
    "indeed": 20,
    "wellfound": 10,
    "foundit": 10,
    "linkedin_easy_apply": 25,
}


def today_iso() -> str:
    """UTC date as 'YYYY-MM-DD'."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@dataclass(frozen=True)
class Reservation:
    allowed: bool
    user_id: str
    platform: str
    date_iso: str
    count_after: int
    cap: int
    reason: str = ""


async def check_and_reserve(user_id: str, platform: str) -> Reservation:
    """Atomically increment the (user_id, platform, today) counter.

    If the post-increment count exceeds the cap, decrement back and deny.
    """
    cap = DAILY_CAPS.get(platform)
    if cap is None:
        return Reservation(
            allowed=False,
            user_id=user_id,
            platform=platform,
            date_iso=today_iso(),
            count_after=0,
            cap=0,
            reason="unknown_platform",
        )

    date_iso = today_iso()
    coll = RateLimitState.get_motor_collection()
    doc = await coll.find_one_and_update(
        {"user_id": user_id, "platform": platform, "date_iso": date_iso},
        {"$inc": {"used": 1}, "$setOnInsert": {"_class_id": None}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    count_after = int(doc["used"])

    if count_after > cap:
        # Over cap — revert
        await coll.update_one(
            {"user_id": user_id, "platform": platform, "date_iso": date_iso},
            {"$inc": {"used": -1}},
        )
        return Reservation(
            allowed=False,
            user_id=user_id,
            platform=platform,
            date_iso=date_iso,
            count_after=cap,
            cap=cap,
            reason="daily_cap_reached",
        )

    return Reservation(
        allowed=True,
        user_id=user_id,
        platform=platform,
        date_iso=date_iso,
        count_after=count_after,
        cap=cap,
    )


async def release(reservation: Reservation) -> None:
    """Decrement the counter for a failed/cancelled submission.

    Safe to call on a denied reservation (no-op effect because the counter
    was already reverted).
    """
    if not reservation.allowed:
        return
    coll = RateLimitState.get_motor_collection()
    await coll.update_one(
        {
            "user_id": reservation.user_id,
            "platform": reservation.platform,
            "date_iso": reservation.date_iso,
        },
        {"$inc": {"used": -1}},
    )


async def current_state(user_id: str) -> list[dict]:
    """Return today's per-platform (used, cap) for the user."""
    date_iso = today_iso()
    coll = RateLimitState.get_motor_collection()
    cursor = coll.find({"user_id": user_id, "date_iso": date_iso})
    rows = {row["platform"]: int(row["used"]) async for row in cursor}

    return [
        {
            "platform": platform,
            "date_iso": date_iso,
            "used": rows.get(platform, 0),
            "cap": cap,
        }
        for platform, cap in DAILY_CAPS.items()
    ]
