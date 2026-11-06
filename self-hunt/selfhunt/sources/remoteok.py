"""RemoteOK public JSON API. Its terms ask for a link back, which the digest gives via each lead URL.
The first row of the payload is the legal notice, not a job."""
from __future__ import annotations

import json
from typing import Callable

from selfhunt.models import Lead, clean_html

URL = "https://remoteok.com/api"


def fetch(http_get: Callable[[str], str]) -> list[Lead]:
    leads = []
    for row in json.loads(http_get(URL)):
        if not isinstance(row, dict) or not row.get("position"):
            continue
        leads.append(Lead.make(
            source="remoteok",
            url=row.get("url") or f"https://remoteok.com/remote-jobs/{row.get('id')}",
            title=row["position"],
            company=row.get("company") or "",
            description=clean_html(row.get("description")),
            tags=row.get("tags") or (),
            posted_at=row.get("date") or "",
        ))
    return leads
