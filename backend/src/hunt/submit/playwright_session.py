"""Playwright session with user cookies + humanlike delays.

Cookies are persisted per (user_id, platform) in:
    <SUBMIT_COOKIES_DIR>/<user_id>/<platform>.json

The JSON format matches Playwright's `context.storage_state()` output, so a
session captured with `scripts/refresh_cookies.py` (which uses Playwright's
own export) round-trips losslessly.

Cookies older than SUBMIT_COOKIES_MAX_AGE_DAYS (default 30) are rejected.

Production runs use `headless=False` (real visible Chrome) to avoid the
headless-detection signal that LinkedIn et al. fingerprint on. Tests can
override via the `headless` constructor arg.
"""
from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from hunt.config import get_settings

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Page


class CookiesMissing(RuntimeError):
    """Raised when no cookie file exists for (user_id, platform)."""


class CookiesStale(RuntimeError):
    """Raised when cookie file is older than the configured max age."""


# Hosted ATS forms are anonymous: no cookie jar is loaded or required for them.
COOKIE_FREE_PLATFORMS: frozenset[str] = frozenset({"greenhouse", "lever", "ashby", "workday"})


def cookie_path(user_id: str, platform: str) -> Path:
    settings = get_settings()
    return Path(settings.submit_cookies_dir) / user_id / f"{platform}.json"


def assert_cookies_fresh(user_id: str, platform: str) -> Path:
    """Validate the cookie file exists and is not stale.

    Returns the path. Raises CookiesMissing / CookiesStale on failure.
    """
    path = cookie_path(user_id, platform)
    if not path.exists():
        raise CookiesMissing(f"No cookies for ({user_id}, {platform}) at {path}")

    settings = get_settings()
    max_age = timedelta(days=settings.submit_cookies_max_age_days)
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    age = datetime.now(timezone.utc) - mtime
    if age > max_age:
        raise CookiesStale(
            f"Cookies for ({user_id}, {platform}) are {age.days}d old "
            f"(max {settings.submit_cookies_max_age_days}d). "
            f"Run scripts/refresh_cookies.py {platform}."
        )
    return path


def cookies_unavailable_reason(user_id: str, platform: str) -> str | None:
    """Cheap pre-check (no browser): "missing" / "stale" when this platform's cookie jar cannot be
    loaded, else None. Cookie-free platforms always return None. Same rule as `__aenter__`."""
    if platform in COOKIE_FREE_PLATFORMS:
        return None
    try:
        assert_cookies_fresh(user_id, platform)
    except CookiesMissing:
        return "missing"
    except CookiesStale:
        return "stale"
    return None


# Humanlike delay range (seconds). Tests monkeypatch _HUMAN_DELAY_RANGE → (0,0).
_HUMAN_DELAY_RANGE: tuple[float, float] = (8.0, 25.0)


async def human_delay() -> None:
    lo, hi = _HUMAN_DELAY_RANGE
    if hi <= 0:
        return
    await asyncio.sleep(random.uniform(lo, hi))


class PlaywrightSession:
    """Async context manager yielding a configured `page` ready for actions.

    Usage:
        async with PlaywrightSession("user-id", "naukri") as page:
            await page.goto("https://www.naukri.com/...")
    """

    def __init__(
        self,
        user_id: str,
        platform: str,
        *,
        headless: bool = False,
    ) -> None:
        self.user_id = user_id
        self.platform = platform
        self.headless = headless
        self._pw = None
        self._browser = None
        self._context: "BrowserContext | None" = None

    async def __aenter__(self) -> "Page":
        # Validate cookies up front — fail fast before launching a browser
        cookies_file = None if self.platform in COOKIE_FREE_PLATFORMS else assert_cookies_fresh(self.user_id, self.platform)

        # Import here so missing playwright doesn't break module import
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        self._context = await self._browser.new_context(
            storage_state=str(cookies_file) if cookies_file else None,
            viewport={"width": 1280, "height": 800},
        )
        page = await self._context.new_page()
        return page

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            if self._context is not None:
                await self._context.close()
            if self._browser is not None:
                await self._browser.close()
        finally:
            if self._pw is not None:
                await self._pw.stop()


def write_cookies(user_id: str, platform: str, storage_state: dict) -> Path:
    """Persist a Playwright `storage_state()` snapshot for later reuse."""
    path = cookie_path(user_id, platform)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(storage_state, indent=2))
    return path
