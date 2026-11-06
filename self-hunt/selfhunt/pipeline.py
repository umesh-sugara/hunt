"""One daily run: sources -> filters -> rank -> digest, recorded in the ledger and trace (C1-C6)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from selfhunt import digest, filters, net, proofpack, proposer, rank
from selfhunt.ledger import Ledger
from selfhunt.models import Ranked
from selfhunt.sources import SourceSkipped, ats, hn, remoteok, wwr

DEFAULT_TOKEN_CAP = 200_000


def _draft(ranked: Ranked, pack: proofpack.ProofPack) -> proposer.Draft | None:
    """One lead's draft; any drafter exception becomes a withheld draft instead of killing the run."""
    try:
        return proposer.propose(ranked, pack)
    except Exception as exc:
        return proposer.Draft(ranked.lead.id, "", (), (f"drafter raised {type(exc).__name__}",))


@dataclass
class Result:
    leads: list[Ranked]
    markdown: str
    partial: bool
    sources: dict[str, object] = field(default_factory=dict)


def run_daily(root: Path, day: str, *, http_get: Callable[[str], str] = net.http_get, top_n: int = 10,
              with_ats: bool = False, token_cap: int = DEFAULT_TOKEN_CAP, tokens_per_lead: int = 0) -> Result:
    root = Path(root)
    led = Ledger(root / "data" / "ledger.jsonl")
    sources = [("hn", hn.fetch), ("remoteok", remoteok.fetch), ("wwr", wwr.fetch)]
    if with_ats:
        sources.append(("ats", ats.fetch))

    fetched, status = [], {}
    for name, fetch in sources:
        try:
            got = fetch(http_get)
            fetched += got
            status[name] = len(got)
        except SourceSkipped as exc:
            status[name] = f"skipped ({exc})"
        except Exception as exc:  # one dead feed never stops the run; the digest names it
            status[name] = f"FAILED ({exc})"

    # A rerun of the same day (crash, flaky feed, failed gh) rebuilds that day's digest instead of
    # treating its own leads as seen and overwriting the file with "No new leads today".
    today_ids = led.lead_ids_on(day)
    kept, dropped = filters.apply(fetched, seen_ids=led.seen_ids() - today_ids)
    budget = rank.TokenBudget(token_cap)
    try:
        ranked, partial = rank.rank(kept, top_n=top_n, budget=budget, tokens_per_lead=tokens_per_lead), False
    except rank.BudgetExceeded as exc:
        ranked, partial = exc.partial, True

    pack = proofpack.default_pack()
    drafts = {r.lead.id: d for r in ranked if (d := _draft(r, pack)) is not None}
    md = digest.render(day, ranked, status, partial=partial, drafts=drafts)
    out = root / "digests" / f"{day}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")  # digest first: a crash here leaves no lead marked seen but unshown
    for r in ranked:
        if r.lead.id not in today_ids:
            led.append("lead", lead_id=r.lead.id, source=r.lead.source, title=r.lead.title,
                       url=r.lead.url, score=r.score, day=day)

    trace = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "day": day, "sources": status,
        "fetched": len(fetched), "kept": len(kept), "dropped": len(dropped), "reported": len(ranked),
        "tokens": budget.used, "cost_inr": 0, "partial": partial,
        "drafts": sum(d.ok for d in drafts.values()), "withheld": sum(not d.ok for d in drafts.values()),
    }
    (root / "data").mkdir(parents=True, exist_ok=True)  # a zero-lead run has written no ledger line yet
    with (root / "data" / "trace.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(trace, ensure_ascii=False) + "\n")
    return Result(ranked, md, partial, status)
