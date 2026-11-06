"""Unit ledger-scout-digest: contract qa/contracts/daily-digest.md, criteria C1-C7.

Every test runs offline on recorded payloads in tests/fixtures; the scenario that reaches each
case is named in the test name or docstring.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from selfhunt import digest, filters, ledger, net, rank
from selfhunt.models import Lead
from selfhunt.pipeline import run_daily
from selfhunt.sources import hn, remoteok, wwr

FIX = Path(__file__).parent / "fixtures"
PKG = Path(__file__).resolve().parents[1] / "selfhunt"


def _fixture_get(url: str) -> str:
    """Stands in for net.http_get: maps each allowlisted feed URL to its recorded payload."""
    if "search_by_date" in url:
        return (FIX / "hn_search.json").read_text(encoding="utf-8")
    if "/api/v1/items/" in url:
        return (FIX / "hn_item.json").read_text(encoding="utf-8")
    if "remoteok.com" in url:
        return (FIX / "remoteok.json").read_text(encoding="utf-8")
    if "weworkremotely.com" in url:
        return (FIX / "wwr.xml").read_text(encoding="utf-8")
    raise AssertionError(f"unexpected url {url}")


# C1 — sources parse into typed Leads with stable ids; seen leads are not reported again

def test_c1_hn_reads_the_newest_who_is_hiring_thread_and_skips_seeking_work():
    # The freelancer thread ended in Oct 2025 (live probe 2026-11-06); the hiring thread is current.
    leads = hn.fetch(_fixture_get)
    assert [l.source for l in leads] == ["hn"] * 4  # the SEEKING WORK comment is dropped
    first = leads[0]
    assert "n8n" in first.description and first.url.endswith("item?id=45800101")
    assert first.company == "Acme Ops" and first.title.startswith("Acme Ops | n8n automation")
    assert first.budget_usd == 1500 and first.budget_kind == "fixed"


def test_c1_remoteok_skips_the_legal_notice_row_and_wwr_parses_rss_items():
    ro = remoteok.fetch(_fixture_get)
    assert [l.title for l in ro] == ["Contract Python Data Engineer (ETL, Airflow)", "Senior Backend Engineer"]
    ww = wwr.fetch(_fixture_get)
    assert ww[0].company == "BotWorks" and ww[0].job_type == "Contract"
    assert "LangGraph" in ww[0].description and "<p>" not in ww[0].description


def test_c1_lead_id_is_stable_for_the_same_source_and_url():
    a = Lead.make(source="hn", url="https://x/1", title="t")
    b = Lead.make(source="hn", url="https://x/1", title="other title")
    assert a.id == b.id and len(a.id) == 12


def test_c1_second_daily_run_does_not_report_leads_already_in_the_ledger(tmp_path):
    first = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    second = run_daily(tmp_path, "2026-11-07", http_get=_fixture_get)
    assert first.leads and second.leads == []


def test_c1_rerunning_the_same_day_keeps_that_days_digest_and_leads(tmp_path):
    first = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    again = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    assert [r.lead.id for r in again.leads] == [r.lead.id for r in first.leads] and first.leads
    assert (tmp_path / "digests" / "2026-11-06.md").read_text(encoding="utf-8") == again.markdown
    assert "No new leads today" not in again.markdown
    events = [json.loads(l) for l in (tmp_path / "data" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(events) == len(first.leads)  # no duplicate lead events from the rerun


def test_c1_wwr_items_without_a_link_are_skipped():
    xml = ("<rss><channel><item><title>A: Contract n8n</title><link></link></item>"
           "<item><title>B: Contract RAG</title><link>https://weworkremotely.com/x</link></item></channel></rss>")
    assert [l.company for l in wwr.fetch(lambda url: xml)] == ["B"]


# C2 — deterministic filters

def test_c2_filters_drop_edtech_low_budget_fulltime_and_seen():
    leads = hn.fetch(_fixture_get) + remoteok.fetch(_fixture_get) + wwr.fetch(_fixture_get)
    seen = {leads[0].id}
    kept, dropped = filters.apply(leads, seen_ids=seen)
    titles = " | ".join(l.title for l in kept)
    reasons = {d.lead.id: d.reason for d in dropped}
    assert reasons[leads[0].id] == "seen"
    assert any(r == "blocked:edtech" for r in reasons.values())  # the K-12 tutor bot post
    assert any(r == "budget-below-floor" for r in reasons.values())  # the $50 scrape
    assert "Senior Backend Engineer" not in titles and "Full Stack Engineer" not in titles
    # "contractors" in a full-time post's body is not a gig signal; only title/type/tags count
    assert not any("BigCorp" in l.title for l in kept)
    assert "Contract Python Data Engineer" in titles and "Freelance AI Chatbot" in titles


@pytest.mark.parametrize("text,amount,kind", [
    ("Budget $1,500 fixed", 1500, "fixed"),
    ("$40/hr", 40, "hourly"),
    ("$30 per hour", 30, "hourly"),
    ("no budget given", None, None),
    ("$180k base", 180000, "salary"),
    ("$171,500 - $200,000", 200000, "salary"),  # ranges take the upper figure (review 2026-11-06)
    ("$110K", 110000, "salary"),
    # review 2026-11-06: ranges take the upper figure, /h is hourly, funding amounts are not budgets
    ("$50-$80/hr", 80, "hourly"),
    ("$50-80/hr", 80, "hourly"),
    ("$40 - $60 per hour", 60, "hourly"),
    ("$50/h", 50, "hourly"),
    ("raised $20M", None, None),
    ("$1.5M funding; $60/hr", 60, "hourly"),
    ("$5 million raised", None, None),
    ("$5-10M round", None, None),
])
def test_c2_budget_parser_reads_what_posters_actually_write(text, amount, kind):
    assert filters.parse_budget(text) == (amount, kind)


def test_c2_hourly_floor_is_25_and_fixed_floor_is_100():
    hourly = Lead.make(source="hn", url="u1", title="Contract dev", description="$20/hr python")
    fixed = Lead.make(source="hn", url="u2", title="Freelance dev", description="$99 fixed")
    ok = Lead.make(source="hn", url="u3", title="Freelance dev", description="$25/hr python")
    kept, _ = filters.apply([hourly, fixed, ok], seen_ids=set())
    assert [l.id for l in kept] == [ok.id]


def test_c2_salaried_contract_posts_are_dropped_as_salary():
    lead = Lead.make(source="wwr", url="u9", title="Contract ML Engineer", description="$150,000 per year")
    _, dropped = filters.apply([lead], seen_ids=set())
    assert [d.reason for d in dropped] == ["salary-not-gig"]


# C3 — ranking

def test_c3_rank_scores_0_to_100_with_why_and_red_flags_top_n_highest_first():
    leads = [
        Lead.make(source="hn", url="a", title="Fix n8n workflow", description="python n8n automation, RAG chatbot, apify scraping"),
        Lead.make(source="hn", url="b", title="Logo design", description="need a logo, unpaid test task first"),
        Lead.make(source="hn", url="c", title="ETL", description="data pipeline in python"),
    ]
    ranked = rank.rank(leads, top_n=2)
    assert [r.lead.url for r in ranked] == ["a", "c"]
    assert all(0 <= r.score <= 100 for r in rank.rank(leads, top_n=10))
    assert "n8n" in ranked[0].why
    flagged = {r.lead.url: r for r in rank.rank(leads, top_n=10, min_score=0)}["b"]
    assert "unpaid" in flagged.red_flags


def test_c3_leads_with_no_proof_pack_match_are_not_reported():
    # Live run 2026-11-06: score-0 posts (designers, iOS) filled 4 of 10 digest rows.
    leads = [Lead.make(source="wwr", url="d", title="Freelance Designer", description="Figma brand work"),
             Lead.make(source="wwr", url="e", title="Contract ETL", description="python airflow etl")]
    assert [r.lead.url for r in rank.rank(leads)] == ["e"]


# C4 — digest file, issue body, zero-lead / source-down text, repo guard

def test_c4_digest_is_written_and_names_failed_sources_and_zero_leads(tmp_path):
    def broken_get(url: str) -> str:
        if "remoteok.com" in url:
            raise OSError("503 Service Unavailable")
        return _fixture_get(url)

    res = run_daily(tmp_path, "2026-11-06", http_get=broken_get)
    text = (tmp_path / "digests" / "2026-11-06.md").read_text(encoding="utf-8")
    assert text == res.markdown
    assert "remoteok: FAILED (503 Service Unavailable)" in text
    empty = digest.render("2026-11-07", [], {"hn": 0, "wwr": 0}, partial=False)
    assert "No new leads today" in empty


def test_c4_digest_golden_layout():
    lead = Lead.make(source="hn", url="https://news.ycombinator.com/item?id=1", title="Fix n8n workflow",
                     company="acme", description="n8n python", budget_usd=1500, budget_kind="fixed")
    md = digest.render("2026-11-06", rank.rank([lead], top_n=10), {"hn": 1}, partial=False)
    assert md.splitlines()[0] == "# Self Hunt digest 2026-11-06"
    assert "| 1 | " in md and "[Fix n8n workflow](https://news.ycombinator.com/item?id=1)" in md
    assert "$1500 fixed" in md
    assert "Sources: hn: 1" in md


def test_c4_open_issue_refuses_any_repo_but_umesh_sugara_hunt(monkeypatch):
    calls = []
    monkeypatch.setattr(digest.subprocess, "run", lambda *a, **k: calls.append(a))
    with pytest.raises(ValueError):
        digest.open_issue("umeshsugara-ai/hunt", "t", "body")
    assert calls == []
    digest.open_issue("umesh-sugara/hunt", "t", "body")
    assert calls and "umesh-sugara/hunt" in calls[0][0]


# C5 — ledger + summary

def test_c5_ledger_is_append_only_and_summary_reports_milestone(tmp_path):
    led = ledger.Ledger(tmp_path / "ledger.jsonl")
    led.append("lead", lead_id="x1")
    led.append("cost", amount_inr=200, note="connects")
    before = (tmp_path / "ledger.jsonl").read_text(encoding="utf-8")
    led.append("revenue", amount_inr=150, lead_id="x1")
    after = (tmp_path / "ledger.jsonl").read_text(encoding="utf-8")
    assert after.startswith(before)
    s = led.summary(today="2026-11-06")
    assert (s["leads"], s["spend_inr"], s["revenue_inr"]) == (1, 200, 150)
    assert s["milestone"] == "M2 (₹100 reached; next ₹1,000)" and s["kill_switch"] is False


@pytest.mark.parametrize("events,today,fired", [
    ([("cost", {"amount_inr": 1000})], "2026-11-06", True),        # cap spent, no revenue
    ([("cost", {"amount_inr": 999})], "2026-11-06", False),
    ([("lead", {"lead_id": "a"})], "2027-01-05", True),             # 60 days, no revenue
    ([("lead", {"lead_id": "a"}), ("revenue", {"amount_inr": 1})], "2027-01-05", False),
])
def test_c5_kill_switch_fires_on_cap_or_60_days_without_revenue(tmp_path, events, today, fired):
    led = ledger.Ledger(tmp_path / "l.jsonl", clock=lambda: "2026-11-06T07:00:00+05:30")
    for kind, fields in events:
        led.append(kind, **fields)
    assert led.summary(today=today)["kill_switch"] is fired


def test_c5_summary_cli_prints_rupee_on_a_cp1252_windows_console(tmp_path, monkeypatch, capsys):
    import io, sys
    import selfhunt.__main__ as cli
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    buf = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(buf, encoding="cp1252"))
    assert cli.main(["summary"]) == 0
    sys.stdout.flush()
    assert "₹0" in buf.getvalue().decode("utf-8")


def test_c5_corrupt_ledger_line_is_skipped_and_refunds_do_not_crash_summary(tmp_path):
    path = tmp_path / "l.jsonl"
    led = ledger.Ledger(path, clock=lambda: "2026-11-06T07:00:00+05:30")
    led.append("lead", lead_id="a")
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"ts": "2026-11-06T07:01:00+05:30", "type": "le')  # interrupted append
    led.append("revenue", amount_inr=-50)
    assert led.seen_ids() == {"a"}
    assert led.summary(today="2026-11-06")["milestone"].startswith("M0")


def test_c4_digest_neutralises_mentions_refs_and_link_breakers_from_feed_text():
    lead = Lead.make(source="hn", url="https://news.ycombinator.com/item?id=1 (x)",
                     title="@alice fixes #12 [n8n](evil)", company="@corp", description="n8n")
    md = digest.render("2026-11-06", rank.rank([lead]), {"hn": "FAILED (boom\nline2)"}, partial=False)
    assert "@alice" not in md and "@corp" not in md and "#12" not in md
    assert "(evil)" not in md.replace("\\(evil\\)", "") and "id=1%20%28x%29" in md
    assert "boom line2" in md


def test_c4_urls_status_and_checklist_cannot_inject_rows_mentions_or_issue_refs():
    # re-review 2026-11-06: F1 url with | and newline, F2 status line mentions, F3 literal #1 checklist refs
    bad = Lead.make(source="remoteok", url="https://x.com/a|b\n| fake | row |", title="Contract n8n", description="n8n")
    js = Lead.make(source="remoteok", url="javascript:alert(1)", title="Contract RAG", description="rag")
    md = digest.render("2026-11-06", rank.rank([bad, js]), {"hn": "FAILED (@octocat #3)"}, partial=False)
    assert "| fake | row |" not in md and "%7C" in md
    assert "](javascript" not in md
    assert "@octocat" not in md and "#3" not in md
    assert "- [ ] #1" not in md


def test_c5_append_after_an_interrupted_line_and_non_dict_lines_lose_nothing(tmp_path):
    path = tmp_path / "l.jsonl"
    path.write_text('123\n{"ts": "2026-11-06T07:00:00+05:30", "type": "le', encoding="utf-8")
    led = ledger.Ledger(path, clock=lambda: "2026-11-06T07:01:00+05:30")
    led.append("lead", lead_id="b")
    assert led.seen_ids() == {"b"}


# C6 — trace + token cap

def test_c6_each_run_appends_one_trace_line_with_source_counts(tmp_path):
    run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    run_daily(tmp_path, "2026-11-07", http_get=_fixture_get)
    lines = (tmp_path / "data" / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    t = json.loads(lines[0])
    assert t["sources"]["hn"] == 4 and t["partial"] is False and "tokens" in t and "cost_inr" in t


def test_c6_token_cap_stops_ranking_and_marks_partial(tmp_path):
    res = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get, token_cap=0, tokens_per_lead=1)
    assert res.partial is True and res.leads == []
    assert "Partial run" in res.markdown


# C7 — GET to allowlisted hosts only; no send/login/submit code

def test_c7_http_get_refuses_hosts_outside_the_allowlist():
    with pytest.raises(net.NotAllowed):
        net.http_get("https://www.upwork.com/nx/search/jobs")
    with pytest.raises(net.NotAllowed):
        net.http_get("http://hn.algolia.com/api/v1/search")  # plain http is refused too


def test_c7_redirects_are_checked_against_the_allowlist_too():
    import urllib.request
    handler = net.AllowlistRedirect()
    req = urllib.request.Request("https://remoteok.com/api")
    with pytest.raises(net.NotAllowed):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/api")
    with pytest.raises(net.NotAllowed):
        handler.redirect_request(req, None, 301, "Moved", {}, "http://remoteok.com/api")


def test_c7_no_module_outside_net_opens_connections_and_none_posts():
    offenders = []
    for py in PKG.rglob("*.py"):
        src = py.read_text(encoding="utf-8")
        if py.name != "net.py" and re.search(r"\b(urllib|http\.client|requests|httpx|socket)\b", src):
            offenders.append(py.name)
        if re.search(r"method\s*=\s*['\"](POST|PUT|PATCH|DELETE)|\.post\(|smtplib", src):
            offenders.append(py.name + ":write")
    assert offenders == []
