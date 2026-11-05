"""PlatformSubmitter ABC + shared helpers.

Each platform implements `submit(...)` against a real Playwright `Page` that
already has the user's logged-in cookies loaded (see PlaywrightSession). The
submitter handles: navigation to the job, opening the apply form, filling
fields, uploading resume, answering screening questions, clicking submit,
and waiting for a confirmation signal.

Shared helpers in this module cover the cross-platform mechanics — humanlike
typing, screenshots, and a "wait for success XOR failure" pattern.
"""
from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from hunt.apply.models import TailoredArtifact
from hunt.config import get_settings
from hunt.jobs.models import Job
from hunt.submit.models import SubmitStatus

if TYPE_CHECKING:
    from playwright.async_api import Page


@dataclass
class SubmitResult:
    status: SubmitStatus
    platform: str
    confirmation_url: str | None = None
    confirmation_screenshot_path: str | None = None
    screening_answers: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    submission_certainty: str = "unknown"


class PlatformSubmitter(ABC):
    platform_name: str = "base"

    @abstractmethod
    async def submit(
        self,
        *,
        user_id: str,
        job: Job,
        artifact: TailoredArtifact,
        page: "Page",
    ) -> SubmitResult:
        ...


async def fill_with_humanlike_typing(
    page: "Page",
    selector: str,
    text: str,
    *,
    min_delay_ms: int = 30,
    max_delay_ms: int = 80,
) -> None:
    """Type character-by-character with random short delays.

    Reproduces the cadence of a human typing more closely than `page.fill()`,
    which dumps the entire string instantly. Many bot-detection scripts watch
    for instant fill on focused inputs.
    """
    await page.click(selector)
    for ch in text:
        await page.keyboard.type(ch)
        delay = random.uniform(min_delay_ms, max_delay_ms) / 1000.0
        # `asyncio.sleep` inline to keep this helper standalone
        import asyncio

        await asyncio.sleep(delay)


async def take_confirmation_screenshot(
    page: "Page", *, user_id: str, job_id: str, platform: str
) -> Path:
    """Save a full-page PNG into <SUBMIT_SCREENSHOT_DIR>/<user>/<platform>/<job>.png."""
    settings = get_settings()
    out_dir = Path(settings.submit_screenshot_dir) / user_id / platform
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{job_id}-{ts}.png"
    await page.screenshot(path=str(path), full_page=True)
    return path


async def wait_for_either(
    page: "Page",
    *,
    success_selector: str,
    failure_selector: str,
    timeout_ms: int = 30000,
) -> str:
    """Race two selectors. Return whichever appears first.

    Result is either `"success"` or `"failure"`. Raises `TimeoutError` if
    neither selector appears within `timeout_ms`.
    """
    from playwright.async_api import TimeoutError as PWTimeout

    js = f"""
    () => {{
      return new Promise((resolve) => {{
        const ok = document.querySelector({success_selector!r});
        if (ok) return resolve('success');
        const bad = document.querySelector({failure_selector!r});
        if (bad) return resolve('failure');

        const obs = new MutationObserver(() => {{
          if (document.querySelector({success_selector!r})) {{ obs.disconnect(); resolve('success'); }}
          else if (document.querySelector({failure_selector!r})) {{ obs.disconnect(); resolve('failure'); }}
        }});
        obs.observe(document.body, {{ childList: true, subtree: true }});
      }});
    }}
    """
    try:
        return await page.evaluate(js, timeout=timeout_ms)
    except PWTimeout as exc:
        raise TimeoutError(
            f"Neither {success_selector!r} nor {failure_selector!r} appeared"
        ) from exc
