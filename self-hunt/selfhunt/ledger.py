"""Append-only JSONL ledger of leads, sends, outcomes, revenue and costs (C5)."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

SPEND_CAP_INR = 1000      # Umesh's cap, 2026-11-06
ZERO_REVENUE_DAYS = 60
MILESTONES = [(1000, "M3 (₹1,000 reached; next scale)"), (100, "M2 (₹100 reached; next ₹1,000)"),
              (1, "M1 (₹1 reached; next ₹100)"), (float("-inf"), "M0 (₹0 so far; next ₹1)")]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


MARK_STATUSES = ("sent", "won", "lost", "dead")


class LedgerError(ValueError):
    """A ledger write the rules refuse (unknown lead, bad status, bad amount, repeated status)."""


class Ledger:
    def __init__(self, path: Path, clock: Callable[[], str] = _now):
        self.path, self.clock = Path(path), clock

    def append(self, kind: str, **fields) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        glued = self.path.exists() and self.path.stat().st_size and not self.path.read_bytes().endswith(b"\n")
        with self.path.open("a", encoding="utf-8") as fh:  # append mode only: history is never rewritten
            if glued:  # the previous append was interrupted mid-line
                fh.write("\n")
            fh.write(json.dumps({"ts": self.clock(), "type": kind, **fields}, ensure_ascii=False) + "\n")

    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:  # an interrupted append; skip it rather than stop every later run
                continue
            if isinstance(event, dict) and "type" in event:
                out.append(event)
        return out

    def mark(self, lead_id: str, status: str, amount_inr: int | None = None) -> None:
        """Record sent/won/lost/dead for a lead. `won` with an amount also records revenue (C5)."""
        if status not in MARK_STATUSES:
            raise LedgerError(f"status must be one of {', '.join(MARK_STATUSES)}, not {status!r}")
        if lead_id not in self.seen_ids():
            raise LedgerError(f"lead id {lead_id} was never recorded as a lead")
        if amount_inr is not None and (status != "won" or amount_inr <= 0):
            raise LedgerError("amount applies only to won, and must be above 0")
        latest = [e.get("status") for e in self.events() if e["type"] == "mark" and e.get("lead_id") == lead_id]
        if latest and latest[-1] == status:
            raise LedgerError(f"lead {lead_id} is already marked {status}")
        self.append("mark", lead_id=lead_id, status=status, **({"amount_inr": amount_inr} if amount_inr else {}))
        if status == "won" and amount_inr:
            self.append("revenue", lead_id=lead_id, amount_inr=amount_inr)

    def seen_ids(self) -> set[str]:
        return {e["lead_id"] for e in self.events() if e["type"] == "lead" and "lead_id" in e}

    def lead_ids_on(self, day: str) -> set[str]:
        return {e["lead_id"] for e in self.events() if e["type"] == "lead" and e.get("day") == day}

    def summary(self, today: str | None = None) -> dict:
        ev = self.events()
        spend = sum(e.get("amount_inr", 0) for e in ev if e["type"] == "cost")
        revenue = sum(e.get("amount_inr", 0) for e in ev if e["type"] == "revenue")
        today_d = date.fromisoformat(today) if today else date.today()
        first = min((date.fromisoformat(e["ts"][:10]) for e in ev), default=today_d)
        days = (today_d - first).days
        milestone = next(label for floor, label in MILESTONES if revenue >= floor)
        return {
            "leads": sum(1 for e in ev if e["type"] == "lead"),
            "spend_inr": spend,
            "revenue_inr": revenue,
            "days_running": days,
            "milestone": milestone,
            "kill_switch": revenue <= 0 and (spend >= SPEND_CAP_INR or days >= ZERO_REVENUE_DAYS),
        }
