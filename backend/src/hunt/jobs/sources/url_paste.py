from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource
from hunt.llm.anthropic import extract_json


_SYSTEM = """You extract job posting data from raw HTML/text of a careers page.

Return ONLY valid JSON matching this schema:
{
  "title": string,
  "company": string,
  "description": string,
  "location": string|null,
  "remote": boolean,
  "salary_min": number|null,
  "salary_max": number|null
}

Rules:
- Use null when unknown.
- description should be the full JD body (responsibilities + requirements + benefits if present), plain text.
- remote is true only if explicitly remote-friendly.
- Salary numbers in USD if shown as $; otherwise null.
- No prose. JSON only.
"""


class UrlPasteSource(JobSource):
    name = "url"

    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        if not query:
            return []
        url = query
        page_text = await self._fetch_page_text(url)
        data = await extract_json(system_prompt=_SYSTEM, user_content=page_text[:30000])
        ext_id = hashlib.sha256(url.encode()).hexdigest()[:24]
        return [
            RawJob(
                source=self.name,
                external_id=ext_id,
                title=data.get("title") or "Unknown",
                company=data.get("company") or urlparse(url).netloc,
                url=url,
                description=data.get("description") or "",
                location=data.get("location"),
                remote=bool(data.get("remote")),
                posted_at=datetime.now(timezone.utc),
                salary_min=data.get("salary_min"),
                salary_max=data.get("salary_max"),
                raw={"page_text": page_text[:5000]},
            )
        ]

    async def _fetch_page_text(self, url: str) -> str:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                ctx = await browser.new_context()
                page = await ctx.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                # Grab inner text — strips script/style by default
                text = await page.inner_text("body")
                return text
            finally:
                await browser.close()
