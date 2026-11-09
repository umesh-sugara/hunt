import json
import os
import time

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.config import get_settings
from hunt.submit.playwright_session import (
    CookiesMissing,
    CookiesStale,
    assert_cookies_fresh,
    cookie_path,
    write_cookies,
)


@pytest.fixture
def cookies_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SUBMIT_COOKIES_DIR", str(tmp_path))
    monkeypatch.setenv("SUBMIT_COOKIES_MAX_AGE_DAYS", "30")
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield tmp_path
    get_settings.cache_clear()  # type: ignore[attr-defined]


def test_missing_cookies_raises(cookies_dir):
    with pytest.raises(CookiesMissing):
        assert_cookies_fresh("u1", "naukri")


def test_fresh_cookies_pass(cookies_dir):
    write_cookies("u1", "naukri", {"cookies": [], "origins": []})
    path = assert_cookies_fresh("u1", "naukri")
    assert path.exists()
    assert path.read_text().startswith("{")


def test_stale_cookies_raise(cookies_dir):
    path = write_cookies("u1", "naukri", {"cookies": [], "origins": []})
    # Backdate mtime to 40 days ago
    forty_days = 40 * 24 * 60 * 60
    old = time.time() - forty_days
    os.utime(path, (old, old))
    with pytest.raises(CookiesStale):
        assert_cookies_fresh("u1", "naukri")


def test_cookie_path_layout(cookies_dir):
    p = cookie_path("alice", "linkedin_easy_apply")
    assert p.name == "linkedin_easy_apply.json"
    assert p.parent.name == "alice"
    assert str(p.parent.parent) == str(cookies_dir)


def test_write_cookies_creates_parent_dirs(cookies_dir):
    p = write_cookies("alice", "naukri", {"cookies": [{"name": "x"}]})
    assert p.exists()
    loaded = json.loads(p.read_text())
    assert loaded["cookies"][0]["name"] == "x"


# --- cookie dir is cwd-independent; cheap pre-check reason (2026-11-09) -----------------------

def _fresh_settings(monkeypatch, tmp_path, **env):
    from hunt.config import Settings
    monkeypatch.delenv("SUBMIT_COOKIES_DIR", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_path)  # the worker runs from the repo root, not backend/
    return Settings(_env_file=None)


def test_default_cookies_dir_is_backend_root_regardless_of_cwd(tmp_path, monkeypatch):
    from pathlib import Path
    settings = _fresh_settings(monkeypatch, tmp_path)
    resolved = Path(settings.submit_cookies_dir)
    assert resolved.is_absolute()
    assert resolved.parts[-3:] == ("backend", "data", "cookies")
    assert str(tmp_path) not in str(resolved)


def test_explicit_absolute_cookies_dir_wins(tmp_path, monkeypatch):
    settings = _fresh_settings(monkeypatch, tmp_path, SUBMIT_COOKIES_DIR=str(tmp_path / "elsewhere"))
    assert settings.submit_cookies_dir == str(tmp_path / "elsewhere")


def test_explicit_relative_cookies_dir_resolves_against_backend_root(tmp_path, monkeypatch):
    from pathlib import Path
    settings = _fresh_settings(monkeypatch, tmp_path, SUBMIT_COOKIES_DIR="var/jars")
    resolved = Path(settings.submit_cookies_dir)
    assert resolved.is_absolute()
    assert resolved.parts[-3:] == ("backend", "var", "jars")


def test_cookies_unavailable_reason_missing_stale_ok_and_cookie_free(cookies_dir):
    from hunt.submit.playwright_session import cookies_unavailable_reason
    assert cookies_unavailable_reason("u1", "naukri") == "missing"
    path = write_cookies("u1", "naukri", {"cookies": [], "origins": []})
    assert cookies_unavailable_reason("u1", "naukri") is None
    old = time.time() - 40 * 24 * 60 * 60
    os.utime(path, (old, old))
    assert cookies_unavailable_reason("u1", "naukri") == "stale"
    # hosted ATS forms are anonymous: never need cookies
    for platform in ("greenhouse", "lever", "ashby", "workday"):
        assert cookies_unavailable_reason("u1", platform) is None
