"""Case-insensitive, normalized company blacklist.

Global entries (`user_id is None`) come from `blacklist_seed.SEED_COMPANIES`
and are inserted idempotently at app startup. Per-user entries are added via
the `/submit/blacklist` API.

A company is blacklisted if EITHER global OR per-user entry matches.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from hunt.submit.blacklist_seed import SEED_COMPANIES, seed_reason
from hunt.submit.models import CompanyBlacklist

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize(company_name: str) -> str:
    """Lowercase + strip non-alnum so 'Anthropic, PBC' == 'anthropic'."""
    return _NON_ALNUM.sub("", (company_name or "").lower())


async def blacklist_prefixes(user_id: str) -> list[str]:
    """Normalized blacklist entries (global + this user's). One query, so a caller scanning many jobs
    loads the set once and applies `matches_blacklist` to each company."""
    entries = await CompanyBlacklist.find(
        {"$or": [{"user_id": None}, {"user_id": user_id}]}
    ).to_list()
    return [entry.company_name_normalized for entry in entries if entry.company_name_normalized]


def matches_blacklist(prefixes, company_name: str) -> bool:
    """The prefix rule of `is_blacklisted` on an already-loaded set of normalized entries."""
    norm = normalize(company_name)
    return bool(norm) and any(norm.startswith(prefix) for prefix in prefixes)


async def is_blacklisted(user_id: str, company_name: str) -> bool:
    """True if company is blacklisted globally or for this user.

    Matching is prefix-based on the normalized form: a blacklist entry
    'anthropic' matches incoming names like 'Anthropic', 'Anthropic, PBC',
    'Anthropic Inc.', 'Anthropic 2026'. False positives on unrelated names
    like 'Acme Anthropic' are avoided because the entry must match at the
    START of the normalized string.
    """
    if not normalize(company_name):
        return False
    # Set is small (~50-100); in-Python prefix-check is faster than a regex query and easier to reason about.
    return matches_blacklist(await blacklist_prefixes(user_id), company_name)


# Ledger statuses that record a message (or an application never sent): they never block applying.
_LEDGER_NOT_APPLIED = frozenset({
    "sent", "invite-sent", "invitation_sent", "reply-drafted", "referral-requested", "referral-agreed",
    "draft-unsent", "connected", "closed-skipped", "account-created-not-submitted", "reply-sent", "done",
})
_BRACKETED = re.compile(r"\(([^)]*)\)|\[([^\]]*)\]")
_WORD = re.compile(r"[a-z0-9]+")
# Legal, geographic and generic words that differ between boards for the same employer (never the first word).
_COMPANY_FILLER = frozenset({
    "inc", "incorporated", "llc", "llp", "ltd", "lt", "limited", "pvt", "private", "corp", "corporation", "co",
    "com", "net", "io", "company", "pbc", "plc", "gmbh", "ag", "sa", "bv", "india", "technologies", "technology",
    "tech", "solutions", "services", "service", "consulting", "infotech", "labs", "lab", "ai", "software",
    "systems", "group", "global", "the", "and", "remote", "hybrid",
})
# Filler glued onto a name by board slugs or camel case ('Scaleai', 'HCLTech', 'Smallest.ai').
_COMPANY_TAILS = ("technologies", "technology", "software", "systems", "global", "group", "labs", "lab",
                  "tech", "ai", "io")
# Title phrases and words written several ways for the same role.
_SEP = r"[\s\-_./]*"
_ROLE_PHRASES = (
    (re.compile(rf"\bgen(?:erative)?{_SEP}ai\b"), "genai"),
    (re.compile(rf"\bartificial{_SEP}intelligence\b"), "ai"),
    (re.compile(rf"\bmachine{_SEP}learning\b"), "ml"),
    (re.compile(r"\baiml\b"), "ai ml"),
    (re.compile(rf"\bfull{_SEP}stack\b"), "fullstack"),
    (re.compile(r"\bsde\b"), "software development engineer"),
)
_ROLE_WORDS = {"sr": "senior", "snr": "senior", "jr": "junior", "ii": "2", "iii": "3", "iv": "4",
               "engg": "engineer", "eng": "engineer", "dev": "developer", "mgr": "manager"}
# A title that adds one of these to the other is a different role (another level), not the same one.
_LEVEL_WORDS = frozenset({"senior", "staff", "principal", "lead", "junior", "intern", "internship", "trainee",
                          "associate", "head", "director", "manager", "vp", "chief", "architect", "1", "2", "3", "4"})
# A one-word title made of one of these is too generic to identify a role.
_GENERIC_ROLE = frozenset({"engineer", "developer", "scientist", "analyst", "consultant", "manager", "architect",
                           "specialist", "associate", "intern", "lead"})
# Extra words a longer title may carry and still be the same role: generic role words, place, work mode.
_NOISE_EXTRA = _GENERIC_ROLE | frozenset({
    "india", "pan", "remote", "hybrid", "onsite", "wfh", "work", "from", "home", "office", "based", "location",
    "locations", "multiple", "any", "anywhere", "worldwide", "global", "apac", "emea", "us", "usa", "uk", "eu",
    "bengaluru", "bangalore", "blr", "mumbai", "pune", "hyderabad", "chennai", "delhi", "ncr", "gurgaon",
    "gurugram", "noida", "kolkata", "ahmedabad", "kochi", "jaipur", "full", "time", "fulltime", "permanent",
    "contract", "role", "position", "opening", "job", "the", "and", "for", "with", "in", "at", "of", "a", "an",
})
_RequisitionLike = re.compile(r"\d|^\s*(req|job|id|ref|jr)\b", re.I)
_ROLE_ALTERNATIVES = re.compile(r"\s+/\s+|\s+or\s+", re.I)
_LETTER_DIGIT = re.compile(r"(?<=[a-z])(?=\d)")
_ledger_cache: dict[Path, tuple[float, list[tuple[frozenset[str], frozenset[str]]]]] = {}
_ledger_warned: set[Path] = set()


_REPO_LEDGER = Path(__file__).resolve().parents[5] / "data" / "outreach" / "ledger.csv"


def default_ledger_path() -> Path:
    """`data/outreach/ledger.csv` (gitignored): at the repo root, else under the working directory or its
    parent (the container mounts ./data at /app/data). Returns the repo path when none exists."""
    for candidate in (_REPO_LEDGER, Path.cwd() / "data" / "outreach" / "ledger.csv",
                      Path.cwd().parent / "data" / "outreach" / "ledger.csv"):
        if candidate.is_file():
            return candidate
    return _REPO_LEDGER


def _company_key(name: str, *, alias: bool = False) -> str:
    """'Droisys India Pvt Ltd' and 'Droisys, Inc.' -> 'droisys'; 'HCLTech' and 'HCL Technologies' -> 'hcl'.
    A main name keeps its first word even if generic ('Tech Mahindra'); an alias made only of filler
    ('(India)', '(Remote)') has no key."""
    words = _WORD.findall(name.lower())
    if not words:
        return ""
    rest = "".join(w for w in words[1:] if w not in _COMPANY_FILLER)
    if alias and words[0] in _COMPANY_FILLER:
        if not rest:
            return ""
        key = rest
    else:
        key = words[0] + rest
    for tail in _COMPANY_TAILS:
        if key.endswith(tail) and len(key) - len(tail) >= 3:
            return key[: -len(tail)]
    return key


def _company_keys(name: str | None) -> frozenset[str]:
    """Every name a company goes by: the main name, '/'-separated names and bracketed aliases
    ('Optum (UnitedHealth Group)'), but never a '(via agency)' bracket."""
    text = name or ""
    keys = {_company_key(alias, alias=True) for m in _BRACKETED.finditer(text) for alias in m.groups()
            if alias and not alias.strip().lower().startswith("via ")}
    keys |= {_company_key(part) for part in _BRACKETED.sub(" ", text).split("/")}
    keys.discard("")
    return frozenset(keys)


def _role_words(title: str | None) -> frozenset[str]:
    # Drop bracketed requisition ids ('(Req 42)', '(LinkedIn 4459544666)'); keep words like '(Frontend)'.
    text = _BRACKETED.sub(lambda m: " " if _RequisitionLike.search(m.group(1) or m.group(2) or "") else
                          f" {m.group(1) or m.group(2) or ''} ", (title or "").lower())
    text = _LETTER_DIGIT.sub(" ", text)   # 'sde2' -> 'sde 2'
    for pattern, replacement in _ROLE_PHRASES:
        text = pattern.sub(replacement, text)
    words = _WORD.findall(text)
    if len(words) > 1 and words[-1] == "i":   # 'ML Engineer I'
        words[-1] = "1"
    return frozenset(_ROLE_WORDS.get(w, w) for w in words)


def _same_role(a: frozenset[str], b: frozenset[str]) -> bool:
    if a == b:
        return True
    small, big = sorted((a, b), key=len)
    extra = big - small
    if not small <= big or extra & _LEVEL_WORDS or not extra <= _NOISE_EXTRA:
        return False
    return len(small) >= 2 or not (small & _GENERIC_ROLE)


def _warn_once(path: Path, reason: str) -> None:
    if path not in _ledger_warned:
        _ledger_warned.add(path)
        from hunt.logging import log
        log.warning("outreach_ledger_unavailable", path=str(path), reason=reason)


def _ledger_entries(path: Path) -> list[tuple[frozenset[str], frozenset[str]]]:
    """(company keys, role words) for every ledger row that records an application. Re-read on change;
    an absent or unreadable file logs once and keeps the last good read (never raises into a cycle)."""
    cached = _ledger_cache.get(path)
    try:
        mtime = path.stat().st_mtime
        if cached is not None and cached[0] == mtime:
            return cached[1]
        entries: list[tuple[frozenset[str], frozenset[str]]] = []
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
            for row in csv.DictReader(fh):
                status = (row.get("status") or "").strip().lower()
                if status in _LEDGER_NOT_APPLIED or status.startswith("pending"):
                    continue
                company = _company_keys(row.get("company"))
                role_text = row.get("role") or ""
                # The full title and each alternative in 'AI Engineer / Senior AI Engineer'.
                for role in {role_text, *_ROLE_ALTERNATIVES.split(role_text)}:
                    words = _role_words(role)
                    if company and words:
                        entries.append((company, words))
    except (OSError, csv.Error, UnicodeError) as exc:
        _warn_once(path, type(exc).__name__)
        return cached[1] if cached is not None else []
    _ledger_warned.discard(path)
    _ledger_cache[path] = (mtime, entries)
    return entries


def applied_in_ledger(company_name: str, title: str, *, path: Path | None = None) -> bool:
    """True if the outreach ledger already records an application to this role at this company.

    Same company: any of its names (main, '/'-split, bracketed alias) matches after legal and geographic
    suffixes are dropped. Same role: equal title words after synonyms are folded, or one title's words sit
    inside the other's with no extra level word (Senior, Staff, Intern...). Errs toward skipping.
    """
    companies, words = _company_keys(company_name), _role_words(title)
    if not companies or not words:
        return False
    for entry_companies, entry_words in _ledger_entries(path or default_ledger_path()):
        if companies & entry_companies and _same_role(words, entry_words):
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
