"""Keyword fit score against the proof pack (C3). Costs no tokens; an LLM scorer can replace it
later behind the same TokenBudget (C6)."""
from __future__ import annotations

import re

from selfhunt.models import Lead, Ranked

# Skills Umesh can truthfully claim (master resume / portfolio); weights are fit, not seniority.
PROOF_PACK = {
    "n8n": 20, "zapier": 20, "make.com": 15, "apify": 20, "llm": 15, "rag": 15, "langgraph": 15,
    "chatbot": 15, "scraping": 15, "scraper": 15, "scrape": 15, "etl": 15, "data pipeline": 15,
    "langchain": 10, "agent": 10, "automation": 10, "workflow": 10, "python": 10, "playwright": 10,
    "airflow": 10, "fastapi": 10, "mongodb": 10, "openai": 10, "claude": 10, "pipeline": 5, "ai": 5,
}
RED_FLAGS = {
    "unpaid": r"\bunpaid\b", "test task": r"\btest task\b", "equity only": r"\bequity\b",
    "free trial work": r"\bfree trial\b", "rush": r"\b(asap|urgent)\b",
}
_KW = {k: re.compile(rf"(?<![\w.]){re.escape(k)}(?![\w])", re.IGNORECASE) for k in PROOF_PACK}
_FLAGS = {k: re.compile(p, re.IGNORECASE) for k, p in RED_FLAGS.items()}


class BudgetExceeded(RuntimeError):
    def __init__(self, msg: str, partial: list[Ranked] | None = None):
        super().__init__(msg)
        self.partial = partial or []


class TokenBudget:
    def __init__(self, cap: int):
        self.cap, self.used = cap, 0

    def charge(self, tokens: int) -> None:
        if self.used + tokens > self.cap:
            raise BudgetExceeded(f"token cap {self.cap} reached")
        self.used += tokens


def score(lead: Lead) -> Ranked:
    text = f"{lead.title}\n{lead.description}\n{' '.join(lead.tags)}"
    why = [k for k, rx in _KW.items() if rx.search(text)]
    flags = [k for k, rx in _FLAGS.items() if rx.search(text)]
    raw = sum(PROOF_PACK[k] for k in why) - 10 * len(flags)
    if lead.budget_usd is None:
        flags.append("no budget stated")  # shown, not penalised: most good HN posts omit it
    return Ranked(lead, max(0, min(100, raw)), why, flags)


MIN_SCORE = 10  # at least one proof-pack match; score-0 posts are noise in the digest


def _top(scored: list[Ranked], top_n: int, min_score: int) -> list[Ranked]:
    return sorted((r for r in scored if r.score >= min_score), key=lambda r: -r.score)[:top_n]


def rank(leads: list[Lead], *, top_n: int = 10, budget: TokenBudget | None = None,
         tokens_per_lead: int = 0, min_score: int = MIN_SCORE) -> list[Ranked]:
    """Score every lead (charging the budget first), highest first, top N at or above min_score.
    On BudgetExceeded the leads scored so far travel on the exception as `.partial`."""
    out: list[Ranked] = []
    for lead in leads:
        if budget is not None:
            try:
                budget.charge(tokens_per_lead)
            except BudgetExceeded as exc:
                raise BudgetExceeded(str(exc), _top(out, top_n, min_score)) from None
        out.append(score(lead))
    return _top(out, top_n, min_score)
