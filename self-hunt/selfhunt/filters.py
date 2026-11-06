"""Deterministic filters that run before any ranking or LLM call (C2)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from selfhunt.models import Lead, parse_budget

__all__ = ["apply", "parse_budget", "Dropped"]

FIXED_FLOOR_USD = 100
HOURLY_FLOOR_USD = 25
# No edtech or education clients (Vidysea employment boundary).
BLOCKED = {
    "edtech": r"ed-?tech|education|k-12|schools?|students?|tutor(?:ing)?|universit(?:y|ies)|e-learning|lms",
    "gambling": r"casino|gambling|betting",
    "adult": r"adult content|nsfw",
}
_BLOCKED_RE = {name: re.compile(rf"\b(?:{pat})\b", re.IGNORECASE) for name, pat in BLOCKED.items()}
# Board and ATS posts are mostly full-time; keep only ones that say they are gigs.
_GIG_SIGNAL = re.compile(r"\b(contract(?:or)?|freelance(?:r)?|part[- ]time|fixed[- ]price|gig)\b", re.IGNORECASE)
GIG_SOURCES = {"hn"}  # the HN thread is freelance by definition


@dataclass(frozen=True)
class Dropped:
    lead: Lead
    reason: str


def _reason(lead: Lead, seen_ids: set[str]) -> str | None:
    if lead.id in seen_ids:
        return "seen"
    text = f"{lead.title}\n{lead.company}\n{lead.description}"
    for name, rx in _BLOCKED_RE.items():
        if rx.search(text):
            return f"blocked:{name}"
    if lead.source not in GIG_SOURCES:
        signal = " ".join([lead.title, lead.job_type, " ".join(lead.tags), lead.description])
        if not _GIG_SIGNAL.search(signal):
            return "not-a-gig"
    if lead.budget_usd is not None:
        floor = HOURLY_FLOOR_USD if lead.budget_kind == "hourly" else FIXED_FLOOR_USD
        if lead.budget_usd < floor:
            return "budget-below-floor"
    return None


def apply(leads: list[Lead], *, seen_ids: set[str]) -> tuple[list[Lead], list[Dropped]]:
    kept, dropped, seen = [], [], set(seen_ids)
    for lead in leads:
        reason = _reason(lead, seen)
        if reason:
            dropped.append(Dropped(lead, reason))
        else:
            kept.append(lead)
            seen.add(lead.id)  # dedup within one run as well
    return kept, dropped
