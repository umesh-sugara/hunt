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
