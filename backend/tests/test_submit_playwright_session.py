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
