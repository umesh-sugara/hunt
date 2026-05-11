"""Case-insensitive, normalized company blacklist.

Global entries (`user_id is None`) come from `blacklist_seed.SEED_COMPANIES`
and are inserted idempotently at app startup. Per-user entries are added via
the `/submit/blacklist` API.

A company is blacklisted if EITHER global OR per-user entry matches.
"""
from __future__ import annotations

import re

from hunt.submit.blacklist_seed import SEED_COMPANIES, seed_reason
from hunt.submit.models import CompanyBlacklist

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize(company_name: str) -> str:
    """Lowercase + strip non-alnum so 'Anthropic, PBC' == 'anthropic'."""
    return _NON_ALNUM.sub("", (company_name or "").lower())


async def is_blacklisted(user_id: str, company_name: str) -> bool:
    """True if company is blacklisted globally or for this user.

    Matching is prefix-based on the normalized form: a blacklist entry
    'anthropic' matches incoming names like 'Anthropic', 'Anthropic, PBC',
    'Anthropic Inc.', 'Anthropic 2026'. False positives on unrelated names
    like 'Acme Anthropic' are avoided because the entry must match at the
    START of the normalized string.
    """
    norm = normalize(company_name)
    if not norm:
        return False
    # Pull candidate entries (global + user). Set is small (~50-100); in-Python
    # prefix-check is faster than a regex query and easier to reason about.
    entries = await CompanyBlacklist.find(
        {"$or": [{"user_id": None}, {"user_id": user_id}]}
    ).to_list()
    for entry in entries:
        if entry.company_name_normalized and norm.startswith(entry.company_name_normalized):
            return True
    return False


async def seed_global_blacklist() -> int:
    """Idempotently insert the seed list as global (user_id=None) entries.

    Returns the number of entries newly inserted on this call.
    """
    reason = seed_reason()
    inserted = 0
    for display in SEED_COMPANIES:
        norm = normalize(display)
        if not norm:
            continue
        existing = await CompanyBlacklist.find_one(
            CompanyBlacklist.user_id == None,  # noqa: E711 (Beanie expects ==)
            CompanyBlacklist.company_name_normalized == norm,
        )
        if existing is not None:
            continue
        doc = CompanyBlacklist(
            user_id=None,
            company_name_normalized=norm,
            company_name_display=display,
            reason=reason,
        )
        await doc.insert()
        inserted += 1
    return inserted
