"""Dual kill-switch: file presence + Mongo flag.

Both paths halt submission for the affected user. The file switch is global
(affects all users on this host); the Mongo flag is per-user.

Filesystem path is configurable via `SUBMIT_STOP_FILE` env (default `data/STOP`).
"""
from __future__ import annotations

from pathlib import Path

from hunt.config import get_settings
from hunt.submit.models import KillSwitchFlag


async def is_killed(user_id: str) -> tuple[bool, str]:
    """Return (killed, reason_concatenated).

    Reasons combined when both switches are on, so observability can
    distinguish a global halt from a per-user halt.
    """
    reasons: list[str] = []

    if _file_kill_switch_present():
        reasons.append("file_kill_switch")

    flag = await KillSwitchFlag.find_one(KillSwitchFlag.user_id == user_id)
    if flag is not None and flag.enabled:
        if flag.reason:
            reasons.append(f"user_kill_switch:{flag.reason}")
        else:
            reasons.append("user_kill_switch")

    return (bool(reasons), ";".join(reasons))


def _file_kill_switch_present() -> bool:
    settings = get_settings()
    return Path(settings.submit_stop_file).exists()


async def set_user_kill(user_id: str, enabled: bool, reason: str = "") -> KillSwitchFlag:
    """Idempotently set or update a per-user kill flag."""
    flag = await KillSwitchFlag.find_one(KillSwitchFlag.user_id == user_id)
    if flag is None:
        flag = KillSwitchFlag(user_id=user_id, enabled=enabled, reason=reason)
        await flag.insert()
    else:
        flag.enabled = enabled
        flag.reason = reason
        await flag.save()
    return flag
