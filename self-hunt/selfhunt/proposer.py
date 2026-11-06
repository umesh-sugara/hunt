"""Deterministic proposal drafts from the proof pack (C2) and the guard that rejects any claim the
pack does not hold (C3). No model call and no network: a model drafter would need an outbound POST,
which unit 1's C7 forbids. Nothing here sends anything; Umesh pastes a draft himself."""
from __future__ import annotations

import re
from dataclasses import dataclass

from selfhunt.models import Ranked
from selfhunt.proofpack import ProofPack

MAX_WORDS = 150
MAX_FACTS = 3
TITLE_WORDS = 12

# The fixed template. Its words are allowed in a draft; every other number and capitalised term
# must come from a used fact or the lead's own text.
HEAD = 'Hello, your post "'
MID = '" matches work I have done.'
TAIL = "Happy to outline an approach before you decide."

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)*(?:[KkMmBbXx]\b|%)?")
_WORD = re.compile(r"[A-Za-z][\w+#.\-]*")


@dataclass(frozen=True)
class Draft:
    lead_id: str
    text: str
    fact_ids: tuple[str, ...]
    problems: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.problems


def _norm(token: str) -> str:
    return token.lower().rstrip(".,-")


def _numbers(text: str) -> set[str]:
    return {_norm(n) for n in _NUM.findall(text)}


def _parts(text: str) -> list[str]:
    """Each word token plus its hyphen-separated parts, so 'hybrid-Netflix' cannot hide a term."""
    return [p for w in _WORD.findall(text) for p in (w, *w.split("-")) if p]


def _words(text: str) -> set[str]:
    return {_norm(p) for p in _parts(text)}


def _title(raw: str) -> str:
    words = raw.replace('"', "'").split()
    return " ".join(words[:TITLE_WORDS])


def _assemble(title: str, fact_texts: list[str]) -> str:
    """The one place a draft's text is built: template + quoted title + cited facts verbatim."""
    return " ".join([f"{HEAD}{_title(title)}{MID}", *fact_texts, TAIL])


def _relevance(fact, why: set[str]) -> int:
    return sum(weight for kw, weight in fact.keywords if kw in why)


def compose(ranked: Ranked, pack: ProofPack) -> Draft | None:
    """Template + the (up to three) facts whose keywords match the lead; None if no fact matches."""
    why = set(ranked.why)
    scored = sorted(((_relevance(f, why), f) for f in pack.facts), key=lambda p: (-p[0], p[1].id))
    head = f"{HEAD}{_title(ranked.lead.title)}{MID}"
    used, parts = [], []
    words = len(head.split()) + len(TAIL.split())
    for relevance, fact in scored:
        if relevance <= 0 or len(used) == MAX_FACTS:
            break
        if words + len(fact.text.split()) > MAX_WORDS:
            continue
        used.append(fact.id)
        parts.append(fact.text)
        words += len(fact.text.split())
    if not used:
        return None
    return Draft(ranked.lead.id, _assemble(ranked.lead.title, parts), tuple(used))


def check(draft: Draft, ranked: Ranked, pack: ProofPack) -> list[str]:
    """Why this draft may not ship; empty when every claim traces to the pack, the lead or the template."""
    problems = []
    facts = [pack.by_id(i) for i in draft.fact_ids]
    if not draft.fact_ids:
        problems.append("cites no proof-pack fact")
    for fid, fact in zip(draft.fact_ids, facts):
        if fact is None:
            problems.append(f"cites unknown fact {fid}")
    n_words = len(draft.text.split())
    if n_words > MAX_WORDS:
        problems.append(f"{n_words} words, over the {MAX_WORDS} limit")
    # Allowed terms: the fixed template, the title words the draft quotes, and the cited facts.
    # Lead description and company are untrusted feed text the draft never quotes: not allowed.
    title = ranked.lead.title or ""
    quoted = f"{HEAD}{_title(title)}{MID}" in draft.text
    allowed = " ".join([HEAD, MID, TAIL, _title(title) if quoted else "", *(f.text for f in facts if f)])
    ok_nums, ok_words = _numbers(allowed), _words(allowed)
    for num in sorted(_numbers(draft.text) - ok_nums):
        problems.append(f"unsupported number {num}")
    capitalised = {_norm(p) for p in _parts(draft.text) if p[0].isupper()}
    for term in sorted(capitalised - ok_words):
        problems.append(f"unsupported term {term}")
    if draft.fact_ids and all(facts):  # template integrity: no word outside template + title + cited facts
        if draft.text != _assemble(title, [f.text for f in facts]):
            problems.append("text differs from the template plus quoted title plus cited facts")
    return problems


def propose(ranked: Ranked, pack: ProofPack) -> Draft | None:
    """compose + guard: the returned draft carries any problems the guard found."""
    draft = compose(ranked, pack)
    if draft is None:
        return None
    problems = check(draft, ranked, pack)
    return Draft(draft.lead_id, draft.text, draft.fact_ids, tuple(problems))
