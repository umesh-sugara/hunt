"""Interactive cookie refresh helper.

Usage:
    cd backend
    python scripts/refresh_cookies.py <platform> [--user-id <id>]

Opens a HEADED Chromium window pointed at the platform's login page. You
log in manually (handle MFA, captchas, whatever the platform requires).
Once you see the dashboard / job feed, hit ENTER in the terminal. The
script then dumps the full storage_state() to:

    <SUBMIT_COOKIES_DIR>/<user_id>/<platform>.json

Default user_id is "default" — change with --user-id when you're managing
multiple HUNT users on the same machine.

Supported platforms (the URL we open for login):
    naukri               https://www.naukri.com/nlogin/login
    indeed               https://secure.indeed.com/account/login
    wellfound            https://wellfound.com/login
    foundit              https://www.foundit.in/seeker/login
    linkedin_easy_apply  https://www.linkedin.com/login
    linkedin             (alias for linkedin_easy_apply)
"""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

# Make `hunt.*` importable when running this script directly
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hunt.config import get_settings  # noqa: E402
from hunt.submit.playwright_session import write_cookies  # noqa: E402

LOGIN_URLS: dict[str, str] = {
    "naukri": "https://www.naukri.com/nlogin/login",
    "indeed": "https://secure.indeed.com/account/login",
    "wellfound": "https://wellfound.com/login",
    "foundit": "https://www.foundit.in/seeker/login",
    "linkedin_easy_apply": "https://www.linkedin.com/login",
    "linkedin": "https://www.linkedin.com/login",
}

CHROME_EXE = os.environ.get("CHROME_EXE", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
CDP_PORT = 9223

# Cookie that only exists after a successful login; lets --auto finish on its own.
AUTH_COOKIES: dict[str, str] = {
    "linkedin_easy_apply": "li_at",
    "naukri": "nauk_at",
    "indeed": "SHOE",
}


def _launch_real_chrome(user_id: str, url: str) -> subprocess.Popen:
    """Start the installed Chrome with no automation flags (Cloudflare-friendly).

    A dedicated profile dir keeps it apart from the user's everyday Chrome and lets
    logins persist between refreshes. We attach over CDP only to read cookies.
    """
    if not Path(CHROME_EXE).exists():
        raise SystemExit(f"Chrome not found at {CHROME_EXE}")
    profile = Path(get_settings().submit_cookies_dir).parent / "chrome_login_profile" / user_id
    profile.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([
        CHROME_EXE, f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={profile.resolve()}",
        "--no-first-run", "--no-default-browser-check", url,
    ])
    for _ in range(40):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/version", timeout=1)
            return proc
        except OSError:
            time.sleep(0.5)
    proc.terminate()
    raise SystemExit("Chrome started but its debug port never opened.")


async def refresh(platform: str, user_id: str, auto: bool = False, chrome: bool = False) -> Path:
    if platform not in LOGIN_URLS:
        raise SystemExit(
            f"Unknown platform '{platform}'. Supported: {', '.join(sorted(LOGIN_URLS))}"
        )

    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        proc = None
        if chrome:
            proc = _launch_real_chrome(user_id, LOGIN_URLS[platform])
            browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
            context = browser.contexts[0]
            auto = True  # there is no ENTER flow for an attached browser
        else:
            browser = await pw.chromium.launch(headless=False)
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            page = await context.new_page()
            await page.goto(LOGIN_URLS[platform])

        def window_open() -> bool:
            if proc is not None:
                return browser.is_connected() and proc.poll() is None
            return browser.is_connected() and not page.is_closed()

        if auto:
            # No terminal needed: snapshot the session every few seconds. Stops by itself once
            # the platform's auth cookie appears, or when the user closes the window.
            auth = AUTH_COOKIES.get(platform)
            print(f"\n  Log in to {platform} in the browser window"
                  f"{' (it closes by itself once you are in)' if auth else ', then close it'}.\n")
            path, logged_in = None, False
            while window_open():
                # Poll cookies only: storage_state() opens a hidden page per origin to read
                # localStorage, which makes the window flicker while the user is typing.
                try:
                    cookies = await context.cookies()
                    if auth and any(c["name"] == auth for c in cookies):
                        state = await context.storage_state()
                        logged_in = True
                    else:
                        state = {"cookies": cookies, "origins": []}
                except Exception:
                    break  # window closed between the check and the snapshot
                path = write_cookies(user_id, platform, state)
                if logged_in:
                    await browser.close()  # for an attached Chrome this only disconnects
                    if proc is not None:
                        proc.terminate()
                    break
                await asyncio.sleep(3)
            if auth and not logged_in:
                raise SystemExit(f"✗ Window closed before login finished — no '{auth}' cookie. "
                                 "Run again.")
            if path is None:
                raise SystemExit("✗ Window closed before anything was saved. Run again.")
            return path

        print(f"\n  Log in to {platform} in the browser window.")
        print("  When you see your dashboard / job feed, press ENTER here.\n")
        # Blocking input — script is interactive by design.
        await asyncio.to_thread(input, "")

        state = await context.storage_state()
        path = write_cookies(user_id, platform, state)
        await browser.close()
        return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh per-platform login cookies.")
    parser.add_argument(
        "platform",
        help=f"One of: {', '.join(sorted(LOGIN_URLS))}",
    )
    parser.add_argument(
        "--user-id",
        default=os.environ.get("HUNT_DEFAULT_USER_ID", "default"),
        help="HUNT user_id to associate these cookies with (default: 'default')",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="No ENTER needed: save the session every few seconds until the window is closed",
    )
    parser.add_argument(
        "--chrome",
        action="store_true",
        help="Log in through the installed Chrome (no automation flags) for Cloudflare-guarded sites",
    )
    args = parser.parse_args()

    # Settings must be loadable
    get_settings()

    # The LinkedIn submitter reads linkedin_easy_apply.json, so save the alias under that name.
    platform = "linkedin_easy_apply" if args.platform == "linkedin" else args.platform
    path = asyncio.run(refresh(platform, args.user_id, auto=args.auto, chrome=args.chrome))
    print(f"\n✓ Cookies saved to {path}")


if __name__ == "__main__":
    main()
