"""We Work Remotely public RSS. Item titles read "Company: Role"; <type> carries Contract/Full-Time."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Callable

from selfhunt.models import Lead, clean_html

URL = "https://weworkremotely.com/remote-jobs.rss"


def fetch(http_get: Callable[[str], str]) -> list[Lead]:
    text = http_get(URL)
    if "<!DOCTYPE" in text or "<!ENTITY" in text:  # stdlib-only: refuse entity tricks instead of defusedxml
        raise ValueError("feed declares a DOCTYPE/ENTITY; refused")
    root = ET.fromstring(text)
    leads = []
    for item in root.iter("item"):
        link = (item.findtext("link") or "").strip()
        if not link:  # no URL means no stable id; every such item would collapse into one
            continue
        raw_title = (item.findtext("title") or "").strip()
        company, sep, role = raw_title.partition(": ")
        if not sep:
            company, role = "", raw_title
        leads.append(Lead.make(
            source="wwr",
            url=link,
            title=role,
            company=company,
            description=clean_html(item.findtext("description")),
            job_type=(item.findtext("type") or "").strip(),
            tags=[t for t in [(item.findtext("category") or "").strip()] if t],
            posted_at=(item.findtext("pubDate") or "").strip(),
        ))
    return leads
