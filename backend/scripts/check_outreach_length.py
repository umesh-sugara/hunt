"""Check outreach drafts against the referral-message brevity rules.

Drafts file format (markdown):

    ### <type>: <name>
    > message line one
    > message line two (lines starting with "> " form one message)

type is one of: dm, note, followup.

Rules (D:/hunt/CLAUDE.md "Referral-message brevity"):
    dm        <= 45 words (URLs excluded) and <= 3 sentences
    note      <= 200 characters
    followup  exactly 1 sentence and <= 25 words

Prints a table and exits 1 on any FAIL.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

# A URL never ends in sentence punctuation, so a glued "." / "?" stays a boundary.
URL_RE = re.compile(r"(?:https?://|www\.)\S*[^\s.,;:!?)\]]")
# Abbreviations whose trailing period is not a sentence end.
ABBREV_RE = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|e\.g|i\.e)\.", re.IGNORECASE)
_DOT = "\x00"
ANY_HEADING_RE = re.compile(r"^#{1,6}\s")
HEADING_RE = re.compile(r"^###\s*(dm|note|followup)\s*:\s*(.+?)\s*$", re.IGNORECASE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])[\"')\]]*(?:\s+|$)")

DM_MAX_WORDS = 45
DM_MAX_SENTENCES = 3
NOTE_MAX_CHARS = 200
FOLLOWUP_SENTENCES = 1
FOLLOWUP_MAX_WORDS = 25


@dataclass
class Result:
    name: str
    type: str
    words: int
    chars: int
    sentences: int
    problems: list[str]

    @property
    def passed(self) -> bool:
        return not self.problems


def strip_urls(text: str) -> str:
    return " ".join(URL_RE.sub(" ", text).split())


def count_words(text: str) -> int:
    # Ignore punctuation-only leftovers (a "." glued to a removed URL).
    return len([w for w in strip_urls(text).split() if any(ch.isalnum() for ch in w)])


def count_sentences(text: str) -> int:
    # URLs become a placeholder word (not empty) so sentence boundaries survive.
    cleaned = " ".join(URL_RE.sub(" URL ", text).split())
    cleaned = ABBREV_RE.sub(lambda m: m.group(0)[:-1] + _DOT, cleaned)
    if not cleaned:
        return 0
    # A segment holding only URL placeholders (e.g. a link on its own line) is not a sentence.
    return len(
        [s for s in SENTENCE_SPLIT_RE.split(cleaned) if s.replace("URL", "").strip(" .,;:!?)]\"'")]
    )


def parse_drafts(text: str) -> list[tuple[str, str, str]]:
    """Return (type, name, message) for each heading + quoted block."""
    drafts: list[tuple[str, str, str]] = []
    current: tuple[str, str] | None = None
    lines: list[str] = []

    def flush() -> None:
        nonlocal current, lines
        if current is not None:
            drafts.append((current[0], current[1], " ".join(lines).strip()))
        current, lines = None, []

    for raw in text.splitlines():
        m = HEADING_RE.match(raw)
        if m:
            flush()
            current = (m.group(1).lower(), m.group(2))
        elif ANY_HEADING_RE.match(raw):
            flush()  # any other heading ends the block; its own block is ignored
        elif current is not None and raw.startswith(">"):
            lines.append(raw[1:].strip())
    flush()
    return drafts


def check(kind: str, name: str, message: str) -> Result:
    words = count_words(message)
    chars = len(message)  # raw: LinkedIn counts URLs in the note length
    sentences = count_sentences(message)
    problems: list[str] = []
    if not message.strip():
        problems.append("empty")
    elif kind == "dm":
        if words > DM_MAX_WORDS:
            problems.append(f"words {words}>{DM_MAX_WORDS}")
        if sentences > DM_MAX_SENTENCES:
            problems.append(f"sentences {sentences}>{DM_MAX_SENTENCES}")
    elif kind == "note":
        if chars > NOTE_MAX_CHARS:
            problems.append(f"chars {chars}>{NOTE_MAX_CHARS}")
    elif kind == "followup":
        if sentences != FOLLOWUP_SENTENCES:
            problems.append(f"sentences {sentences}!={FOLLOWUP_SENTENCES}")
        if words > FOLLOWUP_MAX_WORDS:
            problems.append(f"words {words}>{FOLLOWUP_MAX_WORDS}")
    return Result(name, kind, words, chars, sentences, problems)


def check_text(text: str) -> list[Result]:
    return [check(k, n, m) for k, n, m in parse_drafts(text)]


def format_table(results: list[Result]) -> str:
    header = ("name", "type", "words", "chars", "sentences", "result")
    rows = [header]
    for r in results:
        verdict = "PASS" if r.passed else "FAIL (" + "; ".join(r.problems) + ")"
        rows.append((r.name, r.type, str(r.words), str(r.chars), str(r.sentences), verdict))
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]
    return "\n".join(
        "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in rows
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_outreach_length.py <drafts.md>", file=sys.stderr)
        return 2
    results = check_text(Path(argv[1]).read_text(encoding="utf-8"))
    if not results:
        print("no drafts found (expected '### <dm|note|followup>: <name>' + '> ' lines)")
        return 1
    print(format_table(results))
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
