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
import sys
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


async def refresh(platform: str, user_id: str) -> Path:
    if platform not in LOGIN_URLS:
        raise SystemExit(
            f"Unknown platform '{platform}'. Supported: {', '.join(sorted(LOGIN_URLS))}"
        )

    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        page = await context.new_page()
        await page.goto(LOGIN_URLS[platform])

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
    args = parser.parse_args()

    # Settings must be loadable
    get_settings()

    path = asyncio.run(refresh(args.platform, args.user_id))
    print(f"\n✓ Cookies saved to {path}")


if __name__ == "__main__":
    main()
