"""Daily digest markdown (C4). The same text is the GitHub issue body; GitHub's own notification
email carries it to Umesh's personal Gmail. Nothing here sends to a platform or a person."""
from __future__ import annotations

import re
import subprocess

from selfhunt.models import Ranked
from selfhunt.proposer import Draft

ISSUE_REPO = "umesh-sugara/hunt"  # never umeshsugara-ai (Vidysea-linked)


_ZWSP = "\u200b"


def _cell(text: str, limit: int = 300) -> str:
    """Feed text is untrusted: keep it on one line, keep it from breaking the table or link markup,
    and stop @mentions and #refs from notifying people or cross-linking issues on GitHub."""
    text = _html_safe(" ".join((text or "").split())[:limit])  # no <a>/<img> from feed text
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
    text = _html_safe(" ".join(str(value).split())[:200])
    return text.replace("@", "@" + _ZWSP).replace("#", "#" + _ZWSP)


def _link(r: Ranked) -> str:
    url = _url(r.lead.url)
    return f"[{_cell(r.lead.title)}]({url})" if url else _cell(r.lead.title)


def _budget(r: Ranked) -> str:
    lead = r.lead
    if lead.budget_usd is None:
        return "—"
    return f"${lead.budget_usd}/h" if lead.budget_kind == "hourly" else f"${lead.budget_usd} fixed"


def _html_safe(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fence(text: str) -> str:
    """A backtick fence longer than any backtick run inside the text, so the text cannot close it."""
    return "`" * max(3, max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)


def _drafts(ranked: list[Ranked], drafts: dict[str, Draft]) -> list[str]:
    """One collapsed block per lead. A draft that failed the guard is withheld with its reason (C4)."""
    lines = ["Drafts (they cite proof-pack facts only; edit before you send):", ""]
    for i, r in enumerate(ranked, 1):
        draft = drafts.get(r.lead.id)
        if draft is None:
            continue
        if draft.ok:
            fence = _fence(draft.text)  # a code block: pasted raw, so no escape backslashes or invisible characters
            body = [fence, draft.text, fence, "", f"Facts used: {', '.join(draft.fact_ids)}"]
        else:
            why = _cell("; ".join(draft.problems), 400)
            body = [f"Draft withheld: failed the proof-pack guard ({why})."]
        lines += [f"<details><summary>Draft {i} · <code>{r.lead.id}</code></summary>", "", *body, "", "</details>", ""]
    return lines if len(lines) > 2 else []


def render(day: str, ranked: list[Ranked], sources: dict[str, object], *, partial: bool,
           drafts: dict[str, Draft] | None = None) -> str:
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
        lines += _drafts(ranked, drafts or {})
    status = " · ".join(f"{name}: {_status(value)}" for name, value in sources.items())
    lines += [f"Sources: {status}", "", "_Option A: nothing was sent. Every send is yours._", ""]
    return "\n".join(lines)


def open_issue(repo: str, title: str, body: str) -> None:
    if repo != ISSUE_REPO:
        raise ValueError(f"issues go only to {ISSUE_REPO}, not {repo}")
    subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body], check=True)
