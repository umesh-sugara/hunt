"""SUBMIT_* path settings resolve against backend/ (never the cwd); an absolute path wins."""
import os
from pathlib import Path


os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.config import BACKEND_ROOT, Settings

_PATH_ENVS = ("SUBMIT_STOP_FILE", "SUBMIT_SCREENSHOT_DIR", "SUBMIT_COOKIES_DIR")


def _fresh_settings(monkeypatch, tmp_path, **env) -> Settings:
    for key in _PATH_ENVS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_path)  # the worker runs from the repo root, not backend/
    return Settings(_env_file=None)


def test_defaults_resolve_against_backend_root_regardless_of_cwd(tmp_path, monkeypatch):
    settings = _fresh_settings(monkeypatch, tmp_path)
    assert Path(settings.submit_stop_file) == BACKEND_ROOT / "data" / "STOP"
    assert Path(settings.submit_screenshot_dir) == BACKEND_ROOT / "data" / "screenshots"
    assert Path(settings.submit_cookies_dir) == BACKEND_ROOT / "data" / "cookies"
    assert str(tmp_path) not in settings.submit_stop_file + settings.submit_screenshot_dir


def test_relative_overrides_resolve_against_backend_root(tmp_path, monkeypatch):
    settings = _fresh_settings(monkeypatch, tmp_path, SUBMIT_STOP_FILE="var/HALT", SUBMIT_SCREENSHOT_DIR="var/shots")
    assert Path(settings.submit_stop_file) == BACKEND_ROOT / "var" / "HALT"
    assert Path(settings.submit_screenshot_dir) == BACKEND_ROOT / "var" / "shots"


def test_absolute_overrides_win(tmp_path, monkeypatch):
    stop, shots = tmp_path / "STOP", tmp_path / "shots"
    settings = _fresh_settings(monkeypatch, tmp_path, SUBMIT_STOP_FILE=str(stop), SUBMIT_SCREENSHOT_DIR=str(shots))
    assert settings.submit_stop_file == str(stop)
    assert settings.submit_screenshot_dir == str(shots)


def test_kill_switch_reads_the_resolved_stop_file_from_any_cwd(tmp_path, monkeypatch):
    from hunt.submit.safety import kill_switch
    settings = _fresh_settings(monkeypatch, tmp_path, SUBMIT_STOP_FILE="var/HALT")
    monkeypatch.setattr(kill_switch, "get_settings", lambda: settings)
    (tmp_path / "var").mkdir()
    (tmp_path / "var" / "HALT").write_text("cwd-relative decoy")      # must NOT trip the switch
    assert kill_switch._file_kill_switch_present() is False
    resolved = Path(settings.submit_stop_file)
    assert resolved.is_absolute() and resolved == BACKEND_ROOT / "var" / "HALT"
    monkeypatch.setattr(Path, "exists", lambda self: self == resolved)
    assert kill_switch._file_kill_switch_present() is True


def test_kill_switch_also_honours_the_legacy_repo_root_stop_file(tmp_path, monkeypatch):
    """Anyone who creates <repo>/data/STOP (the old cwd-relative default) must still halt submissions."""
    from hunt.submit.safety import kill_switch
    settings = _fresh_settings(monkeypatch, tmp_path)
    monkeypatch.setattr(kill_switch, "get_settings", lambda: settings)
    legacy = BACKEND_ROOT.parent / "data" / "STOP"
    resolved = Path(settings.submit_stop_file)
    assert legacy in kill_switch.stop_file_paths() and resolved in kill_switch.stop_file_paths()
    monkeypatch.setattr(Path, "exists", lambda self: self == legacy)
    assert kill_switch._file_kill_switch_present() is True
    monkeypatch.setattr(Path, "exists", lambda self: False)
    assert kill_switch._file_kill_switch_present() is False


def test_kill_switch_logs_the_watched_paths_once(tmp_path, monkeypatch):
    from hunt.submit.safety import kill_switch
    settings = _fresh_settings(monkeypatch, tmp_path)
    monkeypatch.setattr(kill_switch, "get_settings", lambda: settings)
    monkeypatch.setattr(kill_switch, "_paths_logged", False)
    events = []
    monkeypatch.setattr(kill_switch.log, "info", lambda event, **kw: events.append((event, kw)))
    kill_switch._file_kill_switch_present()
    kill_switch._file_kill_switch_present()
    assert [e for e, _ in events] == ["kill_switch_file_paths"]
    assert settings.submit_stop_file in events[0][1]["paths"]
