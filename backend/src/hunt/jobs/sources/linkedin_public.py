"""LinkedIn public guest-API job scraper.

Hits LinkedIn's no-login `linkedin.com/jobs-guest/` endpoint, which returns
HTML fragments listing public job postings. **No account session is sent**
— this is the same data any logged-out visitor sees on linkedin.com/jobs.

Risk: LinkedIn updates their HTML and rate-limits aggressively. If selectors
break, the scraper returns an empty list rather than raising. The orchestrator
treats that as "no new jobs from this source" and moves on. Run polite —
default ~25 jobs per call, no follow-up fetches per job.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource
from hunt.logging import log


_GUEST_API = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def _extract_job_id(url: str) -> str | None:
    m = re.search(r"/jobs/view/[^?]*?-(\d{8,})", url)
    if m:
        return m.group(1)
    m = re.search(r"-(\d{10,})(?:[/?]|$)", url)
    return m.group(1) if m else None


class LinkedinPublicSource(JobSource):
    name = "linkedin"

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch(self, *, query: str | None = None, limit: int = 25) -> list[RawJob]:
        if not query:
            return []

        params = {
            "keywords": query,
            "location": "Worldwide",
            "f_WT": "2",  # 2 = Remote
            "f_TPR": "r604800",  # Past 7 days
            "start": 0,
        }
        headers = {
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Cache-Control": "no-cache",
        }

        try:
            async with httpx.AsyncClient(
                transport=self._transport, headers=headers, timeout=20.0
            ) as client:
                r = await client.get(_GUEST_API, params=params)
                if r.status_code != 200:
                    log.warning(
                        "linkedin_guest_api_non_200",
                        status=r.status_code,
                        body_len=len(r.text),
                    )
                    return []
                html = r.text
        except httpx.HTTPError as exc:
            log.warning("linkedin_guest_api_failed", error=str(exc))
            return []

        return self._parse(html, limit)

    def _parse(self, html: str, limit: int) -> list[RawJob]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.find_all("li")
        out: list[RawJob] = []
        for li in cards:
            if len(out) >= limit:
                break
            title_el = li.find(["h3", "h4"], class_=re.compile(r"base-search-card__title|search-card__title"))
            company_el = li.find(["h4", "h3"], class_=re.compile(r"base-search-card__subtitle|search-card__subtitle"))
            link_el = li.find("a", class_=re.compile(r"base-card__full-link|base-card__link"))
            if not (title_el and company_el and link_el):
                continue

            title = title_el.get_text(strip=True)
            company = company_el.get_text(strip=True)
            url = (link_el.get("href") or "").split("?")[0].strip()
            if not url:
                continue

            location_el = li.find(["span"], class_=re.compile(r"job-search-card__location|search-card__location"))
            location = location_el.get_text(strip=True) if location_el else None
            remote_flag = bool(location and "remote" in location.lower())

            ext_id = _extract_job_id(url) or hashlib.sha256(url.encode()).hexdigest()[:24]

            # Description from card is sparse — use the title+company combination
            # so embedding match has a meaningful signal even without the full JD body.
            description = f"{title} at {company}. " + (location or "")

            out.append(
                RawJob(
                    source=self.name,
                    external_id=ext_id,
                    title=title,
                    company=company,
                    url=url,
                    description=description,
                    location=location,
                    remote=remote_flag,
                    raw={"source": "linkedin_guest_api"},
                )
            )
        log.info("linkedin_public_fetched", count=len(out))
        return out
