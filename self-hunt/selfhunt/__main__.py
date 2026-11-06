"""CLI: `python -m selfhunt daily [--open-issue] [--with-ats]` and `python -m selfhunt summary`.
Run from the self-hunt/ directory."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from selfhunt import digest
from selfhunt.ledger import Ledger
from selfhunt.pipeline import run_daily

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252, which has no ₹ or ·
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="selfhunt")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("daily", help="fetch, filter, rank and write today's digest")
    d.add_argument("--date", default=datetime.now(IST).date().isoformat())
    d.add_argument("--top", type=int, default=10)
    d.add_argument("--with-ats", action="store_true", help="also read HUNT's ATS boards (needs the backend)")
    d.add_argument("--open-issue", action="store_true", help=f"open the digest as an issue in {digest.ISSUE_REPO}")
    sub.add_parser("summary", help="milestone, spend, revenue and kill-switch state")
    args = p.parse_args(argv)

    if args.cmd == "daily":
        res = run_daily(ROOT, args.date, top_n=args.top, with_ats=args.with_ats)
        print(f"{len(res.leads)} leads · sources {res.sources} · partial={res.partial}")
        if args.open_issue:
            digest.open_issue(digest.ISSUE_REPO, f"Self Hunt digest {args.date}", res.markdown)
        return 0
    print(json.dumps(Ledger(ROOT / "data" / "ledger.jsonl").summary(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
