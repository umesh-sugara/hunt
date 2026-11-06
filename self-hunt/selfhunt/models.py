"""Typed records shared by every stage, plus the HTML and budget helpers the sources need."""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field

_BUDGET = re.compile(
    r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*([kK]\b)?\s*(/\s*h(?:ou)?r\b|/\s*hour\b|per\s+hour\b|an\s+hour\b|hourly\b)?",
    re.IGNORECASE,
)


SALARY_MIN_USD = 20_000


def parse_budget(text: str) -> tuple[int | None, str | None]:
    """First dollar amount in the text, as (USD, "hourly"|"fixed"|"salary"); (None, None) when absent.
    A non-hourly amount of SALARY_MIN_USD or more is an annual salary, not a gig budget."""
    m = _BUDGET.search(text or "")
    if not m:
        return None, None
    amount = float(m.group(1).replace(",", ""))
    if m.group(2):
        amount *= 1000
    if m.group(3):
        return int(amount), "hourly"
    return int(amount), ("salary" if amount >= SALARY_MIN_USD else "fixed")


def clean_html(raw: str | None) -> str:
    text = re.sub(r"(?i)<\s*(p|br|li)[^>]*>", "\n", raw or "")
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"[ \t]+", " ", text).strip()


@dataclass(frozen=True)
class Lead:
    id: str
    source: str
    url: str
    title: str
    company: str = ""
    description: str = ""
    budget_usd: int | None = None
    budget_kind: str | None = None
    job_type: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)
    posted_at: str = ""

    @classmethod
    def make(cls, *, source: str, url: str, title: str, **kw) -> "Lead":
        """Id = hash of source + url, so the same post keeps its id across runs and title edits."""
        if kw.get("budget_usd") is None:
            kw["budget_usd"], kw["budget_kind"] = parse_budget(f"{title}\n{kw.get('description', '')}")
        kw["tags"] = tuple(kw.get("tags") or ())
        lead_id = hashlib.sha1(f"{source}|{url}".encode()).hexdigest()[:12]
        return cls(id=lead_id, source=source, url=url, title=title, **kw)


@dataclass(frozen=True)
class Ranked:
    lead: Lead
    score: int
    why: list[str]
    red_flags: list[str]
