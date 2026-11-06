"""Hacker News monthly "Who is hiring?" thread, via the public Algolia API. The "Freelancer? Seeking
freelancer?" thread ended in October 2025 (live probe 2026-11-06), so contract and part-time posts
are taken from the hiring thread; the gig filter drops the full-time majority."""
from __future__ import annotations

import json
import re
from typing import Callable

from selfhunt.models import Lead, clean_html

SEARCH = "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=5"
ITEM = "https://hn.algolia.com/api/v1/items/{id}"
_THREAD = "ask hn: who is hiring?"
_SEEKING = re.compile(r"^\s*SEEKING\s+(WORK|FREELANCER)\b", re.IGNORECASE)


def fetch(http_get: Callable[[str], str]) -> list[Lead]:
    hits = json.loads(http_get(SEARCH)).get("hits", [])
    thread = next((h for h in hits if (h.get("title") or "").lower().startswith(_THREAD)), None)
    if thread is None:
        return []
    item = json.loads(http_get(ITEM.format(id=thread["objectID"])))
    leads = []
    for c in item.get("children") or []:
        text = clean_html(c.get("text"))
        if not text or _SEEKING.match(text):
            continue
        header = text.split("\n", 1)[0].strip()
        company = header.split("|", 1)[0].strip() if "|" in header else (c.get("author") or "")
        leads.append(Lead.make(
            source="hn",
            url=f"https://news.ycombinator.com/item?id={c['id']}",
            title=header[:120],
            company=company,
            description=text,
            posted_at=c.get("created_at") or "",
        ))
    return leads
