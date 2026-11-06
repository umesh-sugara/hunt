"""Hacker News monthly "Freelancer? Seeking freelancer?" thread, via the public Algolia API.
Only top-level comments that start with SEEKING FREELANCER are leads; SEEKING WORK are not."""
from __future__ import annotations

import json
import re
from typing import Callable

from selfhunt.models import Lead, clean_html

SEARCH = ("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring"
          "&query=Seeking%20freelancer&hitsPerPage=5")
ITEM = "https://hn.algolia.com/api/v1/items/{id}"
_HEAD = re.compile(r"^\s*SEEKING\s+FREELANCER\b[\s|:-]*", re.IGNORECASE)


def fetch(http_get: Callable[[str], str]) -> list[Lead]:
    hits = json.loads(http_get(SEARCH)).get("hits", [])
    thread = next((h for h in hits if "seeking freelancer" in (h.get("title") or "").lower()), None)
    if thread is None:
        return []
    item = json.loads(http_get(ITEM.format(id=thread["objectID"])))
    leads = []
    for c in item.get("children") or []:
        text = clean_html(c.get("text"))
        if not _HEAD.match(text):
            continue
        body = _HEAD.sub("", text, count=1)
        header, _, rest = body.partition("\n")
        title = (rest.strip().split("\n")[0] or header)[:90]
        leads.append(Lead.make(
            source="hn",
            url=f"https://news.ycombinator.com/item?id={c['id']}",
            title=title,
            company=c.get("author") or "",
            description=body,
            posted_at=c.get("created_at") or "",
        ))
    return leads
