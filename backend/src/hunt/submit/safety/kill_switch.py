"""Dual kill-switch: file presence + Mongo flag.

Both paths halt submission for the affected user. The file switch is global
(affects all users on this host); the Mongo flag is per-user.

Filesystem path is configurable via `SUBMIT_STOP_FILE` env (default `data/STOP`, resolved against backend/; `<repo>/data/STOP` also halts).
"""
from __future__ import annotations

from pathlib import Path

from hunt.config import BACKEND_ROOT, get_settings
from hunt.logging import log
from hunt.submit.models import KillSwitchFlag

_paths_logged = False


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


def stop_file_paths() -> list[Path]:
    """Every STOP file that halts submissions: the resolved SUBMIT_STOP_FILE, plus the same relative path under the
    repo root (the pre-backend/-anchored default, where the worker ran from), so an old `<repo>/data/STOP` still works."""
    resolved = Path(get_settings().submit_stop_file)
    paths = [resolved]
    try:
        legacy = BACKEND_ROOT.parent / resolved.relative_to(BACKEND_ROOT)
    except ValueError:
        legacy = None                       # absolute override outside backend/: that path alone
    if legacy is not None and legacy not in paths:
        paths.append(legacy)
    return paths


def _file_kill_switch_present() -> bool:
    global _paths_logged
    paths = stop_file_paths()
    if not _paths_logged:
        _paths_logged = True
        log.info("kill_switch_file_paths", paths=[str(p) for p in paths])
    return any(p.exists() for p in paths)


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
