"""Loads skills/proof-pack/SKILL.md into typed facts (C1). The pack is the only place a claim about
Umesh may come from: the scorer reads its keywords here and the proposer quotes only its facts."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PACK_PATH = Path(__file__).resolve().parents[1] / "skills" / "proof-pack" / "SKILL.md"

_FACT = re.compile(r"^- (F\d+) \| (?P<text>.+?) \| (?P<src>.+?) \| kw: (?P<kw>.+)$")
_SRC = re.compile(r"^master\.yaml:L(?P<a>\d+)(?:-(?P<b>\d+))? \((?P<key>[^)]+)\)$")


class ProofPackError(ValueError):
    """The pack file is malformed; fail loudly rather than score or draft from half a pack."""


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    source: str            # as written in the pack, e.g. "master.yaml:L32 (cv.sections....)"
    first_line: int        # cited resume lines, inclusive
    last_line: int
    keywords: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class ProofPack:
    facts: tuple[Fact, ...]

    @property
    def keywords(self) -> dict[str, int]:
        """Scoring keywords: each keyword takes the highest weight any fact gives it."""
        out: dict[str, int] = {}
        for fact in self.facts:
            for kw, weight in fact.keywords:
                out[kw] = max(out.get(kw, 0), weight)
        return out

    def by_id(self, fact_id: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fact_id), None)


def _keywords(raw: str, fact_id: str) -> tuple[tuple[str, int], ...]:
    raw = raw.strip()
    if raw == "-":
        return ()
    out = []
    for part in raw.split(","):
        name, sep, weight = part.strip().partition("=")
        if not sep or not name.strip() or not weight.strip().isdigit() or not 1 <= int(weight) <= 100:
            raise ProofPackError(f"{fact_id}: bad keyword entry {part.strip()!r} (want name=weight, 1-100)")
        out.append((name.strip().lower(), int(weight)))
    return tuple(out)


def parse(markdown: str) -> ProofPack:
    facts: list[Fact] = []
    for lineno, line in enumerate(markdown.splitlines(), 1):
        if not line.startswith("- F"):
            continue
        m = _FACT.match(line.strip())
        if not m:
            raise ProofPackError(f"line {lineno}: not a fact line (id | claim | source | kw)")
        fact_id = line.split(" ", 2)[1]
        if any(f.id == fact_id for f in facts):
            raise ProofPackError(f"line {lineno}: duplicate fact id {fact_id}")
        src = _SRC.match(m["src"].strip())
        if not src:
            raise ProofPackError(f"{fact_id}: source must cite a resume line, e.g. master.yaml:L32 (key.path)")
        first = int(src["a"])
        last = int(src["b"] or first)
        if last < first:
            raise ProofPackError(f"{fact_id}: cited line range runs backwards")
        facts.append(Fact(fact_id, m["text"].strip(), m["src"].strip(), first, last, _keywords(m["kw"], fact_id)))
    if not facts:
        raise ProofPackError("the proof pack lists no facts")
    return ProofPack(tuple(facts))


def load(path: Path | str | None = None) -> ProofPack:
    return parse(Path(path or PACK_PATH).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_pack() -> ProofPack:
    return load()
