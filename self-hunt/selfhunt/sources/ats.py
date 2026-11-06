"""HUNT's Greenhouse/Lever/Ashby board readers (backend/src/hunt/jobs/sources/ats_boards.py), reused
rather than copied. Opt-in (`--with-ats`): it needs the HUNT backend installed and calls the boards
with its own GET-only client, so offline tests never reach it. The gig filter keeps contract posts."""
from __future__ import annotations

import asyncio
from typing import Callable

from selfhunt.models import Lead, clean_html
from selfhunt.sources import SourceSkipped


def fetch(http_get: Callable[[str], str] | None = None) -> list[Lead]:
    try:
        from hunt.jobs.sources.ats_boards import (AshbyBoardSource, GreenhouseBoardSource,
                                                  LeverBoardSource)
    except ImportError as exc:
        raise SourceSkipped(f"HUNT backend not installed ({exc.name})") from None

    async def all_boards():
        results = await asyncio.gather(
            *(cls().fetch() for cls in (GreenhouseBoardSource, LeverBoardSource, AshbyBoardSource)),
            return_exceptions=True,
        )
        return [job for r in results if isinstance(r, list) for job in r]

    return [
        Lead.make(source="ats", url=j.url, title=j.title, company=j.company,
                  description=clean_html(j.description),
                  posted_at=j.posted_at.isoformat() if j.posted_at else "")
        for j in asyncio.run(all_boards())
    ]
