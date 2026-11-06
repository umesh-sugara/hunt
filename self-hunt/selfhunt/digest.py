"""Daily digest markdown (C4). The same text is the GitHub issue body; GitHub's own notification
email carries it to Umesh's personal Gmail. Nothing here sends to a platform or a person."""
from __future__ import annotations

import subprocess

from selfhunt.models import Ranked

ISSUE_REPO = "umesh-sugara/hunt"  # never umeshsugara-ai (Vidysea-linked)


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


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
                f"| {i} | {r.score} | [{_cell(r.lead.title)}]({r.lead.url}){who} | {r.lead.source} | "
                f"{_budget(r)} | {_cell(', '.join(r.why)) or '—'} | {_cell(', '.join(r.red_flags)) or '—'} |"
            )
        lines += ["", "Tick the ones to send (you send them yourself on the platform):", ""]
        lines += [f"- [ ] #{i} `{r.lead.id}` {_cell(r.lead.title)}" for i, r in enumerate(ranked, 1)]
        lines.append("")
    status = " · ".join(f"{name}: {value}" for name, value in sources.items())
    lines += [f"Sources: {status}", "", "_Option A: nothing was sent. Every send is yours._", ""]
    return "\n".join(lines)


def open_issue(repo: str, title: str, body: str) -> None:
    if repo != ISSUE_REPO:
        raise ValueError(f"issues go only to {ISSUE_REPO}, not {repo}")
    subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body], check=True)
