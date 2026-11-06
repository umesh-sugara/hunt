"""Daily digest markdown (C4). The same text is the GitHub issue body; GitHub's own notification
email carries it to Umesh's personal Gmail. Nothing here sends to a platform or a person."""
from __future__ import annotations

import subprocess

from selfhunt.models import Ranked

ISSUE_REPO = "umesh-sugara/hunt"  # never umeshsugara-ai (Vidysea-linked)


_ZWSP = "\u200b"


def _cell(text: str) -> str:
    """Feed text is untrusted: keep it on one line, keep it from breaking the table or link markup,
    and stop @mentions and #refs from notifying people or cross-linking issues on GitHub."""
    text = " ".join((text or "").split())[:300]
    for ch in "\\|[]()":
        text = text.replace(ch, "\\" + ch)
    return text.replace("@", "@" + _ZWSP).replace("#", "#" + _ZWSP)


def _url(url: str) -> str | None:
    """Percent-encode everything that could break the link or the table row; None for non-web schemes."""
    if not url.lower().startswith(("https://", "http://")):
        return None
    safe = set(":/?&=%#~.-_+,;!*'@$")  # only net.py may name the network library (C7 scan)
    return "".join(ch if (ch.isascii() and ch.isalnum()) or ch in safe
                   else "".join(f"%{b:02X}" for b in ch.encode("utf-8")) for ch in url)


def _status(value: object) -> str:
    text = " ".join(str(value).split())[:200]
    return text.replace("@", "@" + _ZWSP).replace("#", "#" + _ZWSP)


def _link(r: Ranked) -> str:
    url = _url(r.lead.url)
    return f"[{_cell(r.lead.title)}]({url})" if url else _cell(r.lead.title)


def _budget(r: Ranked) -> str:
    lead = r.lead
    if lead.budget_usd is None:
        return "—"
    return f"${lead.budget_usd}/h" if lead.budget_kind == "hourly" else f"${lead.budget_usd} fixed"


def render(day: str, ranked: list[Ranked], sources: dict[str, object], *, partial: bool) -> str:
    lines = [f"# Self Hunt digest {day}", ""]
    if partial:
        lines += ["> **Partial run:** the token cap was reached; only the leads scored before it are listed.", ""]
    if not ranked:
        lines += ["No new leads today.", ""]
    else:
        lines += ["| # | Score | Lead | Source | Budget | Why | Red flags |",
                  "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(ranked, 1):
            who = f" — {_cell(r.lead.company)}" if r.lead.company else ""
            lines.append(
                f"| {i} | {r.score} | {_link(r)}{who} | {r.lead.source} | "
                f"{_budget(r)} | {_cell(', '.join(r.why)) or '—'} | {_cell(', '.join(r.red_flags)) or '—'} |"
            )
        lines += ["", "Tick the ones to send (you send them yourself on the platform):", ""]
        lines += [f"- [ ] {i}. `{r.lead.id}` {_cell(r.lead.title)}" for i, r in enumerate(ranked, 1)]
        lines.append("")
    status = " · ".join(f"{name}: {_status(value)}" for name, value in sources.items())
    lines += [f"Sources: {status}", "", "_Option A: nothing was sent. Every send is yours._", ""]
    return "\n".join(lines)


def open_issue(repo: str, title: str, body: str) -> None:
    if repo != ISSUE_REPO:
        raise ValueError(f"issues go only to {ISSUE_REPO}, not {repo}")
    subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body], check=True)
