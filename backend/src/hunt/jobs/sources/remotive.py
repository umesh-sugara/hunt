from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import httpx

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource


_REMOTIVE_URL = "https://remotive.com/api/remote-jobs"


def _parse_salary(s: str | None) -> tuple[float | None, float | None]:
    if not s:
        return None, None
    nums = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*[kK]?", s)]
    multiplier = 1000.0 if "k" in s.lower() else 1.0
    if not nums:
        return None, None
    if len(nums) >= 2:
        return nums[0] * multiplier, nums[1] * multiplier
    return nums[0] * multiplier, None


def _parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


class RemotiveSource(JobSource):
    name = "remotive"

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch(self, *, query: str | None = None, limit: int = 50) -> list[RawJob]:
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["search"] = query
        async with httpx.AsyncClient(transport=self._transport, timeout=20.0) as client:
            r = await client.get(_REMOTIVE_URL, params=params)
            r.raise_for_status()
            payload = r.json()

        out: list[RawJob] = []
        for j in payload.get("jobs", [])[:limit]:
            sal_min, sal_max = _parse_salary(j.get("salary"))
            out.append(
                RawJob(
                    source=self.name,
                    external_id=str(j["id"]),
                    title=j.get("title", ""),
                    company=j.get("company_name", ""),
                    url=j.get("url", ""),
                    description=j.get("description", ""),
                    location=j.get("candidate_required_location"),
                    remote=True,
                    posted_at=_parse_date(j.get("publication_date")),
                    salary_min=sal_min,
                    salary_max=sal_max,
                    raw=j,
                )
            )
        return out
