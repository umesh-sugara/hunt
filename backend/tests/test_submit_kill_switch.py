import os
from pathlib import Path

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.config import get_settings
from hunt.submit.safety.kill_switch import (
    _file_kill_switch_present,
    is_killed,
    set_user_kill,
)


@pytest.fixture
def stop_file(tmp_path, monkeypatch):
    stop_path = tmp_path / "STOP"
    monkeypatch.setenv("SUBMIT_STOP_FILE", str(stop_path))
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield stop_path
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_default_state_not_killed(app, stop_file):
    killed, reason = await is_killed("u1")
    assert killed is False
    assert reason == ""


@pytest.mark.asyncio
async def test_file_kill_switch_activates(app, stop_file):
    stop_file.write_text("halt")
    assert _file_kill_switch_present() is True
    killed, reason = await is_killed("u1")
    assert killed is True
    assert "file_kill_switch" in reason


@pytest.mark.asyncio
async def test_user_kill_switch_isolated(app, stop_file):
    await set_user_kill("alice", enabled=True, reason="manual_pause")
    a_killed, a_reason = await is_killed("alice")
    b_killed, _ = await is_killed("bob")
    assert a_killed is True
    assert "user_kill_switch:manual_pause" in a_reason
    assert b_killed is False


@pytest.mark.asyncio
async def test_user_kill_switch_disable_clears(app, stop_file):
    await set_user_kill("alice", enabled=True, reason="x")
    await set_user_kill("alice", enabled=False)
    killed, _ = await is_killed("alice")
    assert killed is False


@pytest.mark.asyncio
async def test_both_switches_combine_reasons(app, stop_file):
    stop_file.write_text("x")
    await set_user_kill("alice", enabled=True, reason="manual")
    killed, reason = await is_killed("alice")
    assert killed is True
    assert "file_kill_switch" in reason
    assert "user_kill_switch:manual" in reason
