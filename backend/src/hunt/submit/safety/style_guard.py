"""Banned-phrase style guard for any free-text screening answer.

Surface-level guard against the most common AI-tells. The deep guard is the
existing SP-3 CriticAgent (Opus reviewing Sonnet). The style guard fails fast
on regex-detectable boilerplate so we avoid sending obvious tells to recruiters.

Each banned pattern is case-insensitive.
"""
from __future__ import annotations

import re

_BANNED_PATTERNS: tuple[str, ...] = (
    r"\bas an? AI\b",
    r"\bI'?m an? AI\b",
    r"\bI'?m passionate about\b",
    r"\bI am passionate about\b",
    r"\bsynergize\b",
    r"\bsynergy\b",
    r"\bsynergies\b",
    r"\bleverage(s|d)?\b",
    r"\bgame[- ]changer\b",
    r"\bcutting[- ]edge\b",
    r"\bI was created by\b",
    r"\bAI assistant\b",
    r"\blanguage model\b",
    r"\bdelve into\b",
    r"\bin the realm of\b",
    r"\bnavigate the landscape\b",
    r"\bplethora of\b",
    r"\bmeticulous(ly)?\b",
    r"\btapestry\b",
    r"\bembark on a journey\b",
    r"\bI'?m here to help\b",
    r"\bI hope this (email|message|response)\b",
)

_COMPILED: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p, re.IGNORECASE), p) for p in _BANNED_PATTERNS
)


def is_clean(text: str) -> tuple[bool, list[str]]:
    """Return (clean, matched_patterns).

    `matched_patterns` is the list of raw regex sources that hit, useful for
    feedback to a regeneration step. Empty list when clean.
    """
    if not text:
        return True, []

    hits: list[str] = []
    for pattern, source in _COMPILED:
        if pattern.search(text):
            hits.append(source)
    return (not hits), hits


def banned_phrases() -> tuple[str, ...]:
    """Public accessor for the raw pattern list (used in unit tests + docs)."""
    return _BANNED_PATTERNS
