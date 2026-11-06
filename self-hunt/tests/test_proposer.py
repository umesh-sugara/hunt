"""Unit 2 (proposer-proofpack): contract qa/contracts/proposer-proofpack.md C1-C6.
Offline: drafting is deterministic, the feeds are recorded payloads, and the resume is only read."""
from __future__ import annotations

import json
import re
import socket
from pathlib import Path

import pytest

from selfhunt import digest, proofpack, proposer, rank
from selfhunt.models import Lead
from selfhunt.pipeline import run_daily
from selfhunt.proofpack import ProofPackError
from selfhunt.ledger import Ledger, LedgerError

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "selfhunt"
FIX = Path(__file__).parent / "fixtures"
RESUME = Path("D:/hunt/data/resume/master.yaml")
PACK = proofpack.load()


def _fixture_get(url: str) -> str:
    if "search_by_date" in url:
        return (FIX / "hn_search.json").read_text(encoding="utf-8")
    if "/api/v1/items/" in url:
        return (FIX / "hn_item.json").read_text(encoding="utf-8")
    if "remoteok.com" in url:
        return (FIX / "remoteok.json").read_text(encoding="utf-8")
    if "weworkremotely.com" in url:
        return (FIX / "wwr.xml").read_text(encoding="utf-8")
    raise AssertionError(f"unexpected url {url}")


def _ranked(title="Fix n8n workflow", description="n8n python automation, RAG chatbot", company="acme"):
    lead = Lead.make(source="hn", url="https://news.ycombinator.com/item?id=9", title=title,
                     company=company, description=description)
    return rank.score(lead)


def _tokens(text: str) -> tuple[set[str], set[str]]:
    nums = {n.lower().rstrip(".,") for n in re.findall(r"\d[\d,]*(?:\.\d+)*", text)}
    caps = {w.lower().rstrip(".,-") for w in re.findall(r"\b[A-Z][\w+#.]*", text)}
    return nums, caps


# C1 - the proof pack file, its loader, and the scorer reading from it

def test_c1_proof_pack_lists_numbered_facts_each_citing_a_resume_line():
    ids = [f.id for f in PACK.facts]
    assert ids == [f"F{i}" for i in range(1, len(ids) + 1)] and len(ids) >= 10
    for f in PACK.facts:
        assert f.source.startswith("master.yaml:L") and 1 <= f.first_line <= f.last_line
        assert f.text.startswith("I ") and f.text.endswith(".")


@pytest.mark.skipif(not RESUME.exists(), reason="Umesh's master resume is not on this machine")
def test_c1_every_fact_is_traceable_to_the_cited_resume_lines():
    lines = RESUME.read_text(encoding="utf-8").splitlines()
    for f in PACK.facts:
        cited = " ".join(lines[f.first_line - 1:f.last_line])
        fact_nums, fact_caps = _tokens(f.text)
        cited_nums, cited_caps = _tokens(cited)
        cited_words = {w.lower().rstrip(".,-") for w in re.findall(r"[A-Za-z][\w+#.]*", cited)}
        assert fact_nums <= cited_nums, f"{f.id}: numbers not on cited lines: {fact_nums - cited_nums}"
        assert {c for c in fact_caps if c != "i"} <= cited_words, \
            f"{f.id}: terms not on cited lines: {({c for c in fact_caps if c != 'i'}) - cited_words}"


def test_c1_pack_leaves_out_pay_notice_name_and_contact_fields():
    text = (ROOT / "skills" / "proof-pack" / "SKILL.md").read_text(encoding="utf-8")
    facts = " ".join(f.text for f in PACK.facts)
    for banned in ("LPA", "CTC", "notice", "30 days", "Ratan", "9761401674", "@gmail", "ECTC", "salary"):
        assert banned.lower() not in facts.lower(), banned
    assert "+91" not in text and "umeshratansinghsugara" not in text


def test_c1_rank_keywords_come_from_the_loaded_pack_not_a_hard_coded_dict(tmp_path):
    assert rank.PROOF_PACK == PACK.keywords and "n8n" in rank.PROOF_PACK
    custom = tmp_path / "SKILL.md"
    custom.write_text("- F1 | I tune zebras. | master.yaml:L1 (cv.name) | kw: zebra=40\n", encoding="utf-8")
    lead = Lead.make(source="hn", url="z", title="Zebra wrangler", description="zebra care and n8n")
    scored = rank.score(lead, proofpack.load(custom))
    assert scored.score == 40 and scored.why == ["zebra"]
    assert rank.score(lead).why == ["n8n"]


@pytest.mark.parametrize("line, fragment", [
    ("- F1 | I do x. | master.yaml:L1 (cv.name) | kw: a=0", "bad keyword"),
    ("- F1 | I do x. | somewhere else | kw: -", "must cite a resume line"),
    ("- F1 I do x. no columns", "not a fact line"),
    ("- F1 | I do x. | master.yaml:L9-3 (cv.name) | kw: -", "backwards"),
])
def test_c1_malformed_pack_lines_fail_loudly(line, fragment):
    with pytest.raises(ProofPackError, match=fragment):
        proofpack.parse(line)


def test_c1_duplicate_ids_and_an_empty_pack_fail_loudly():
    one = "- F1 | I do x. | master.yaml:L1 (cv.name) | kw: -\n"
    with pytest.raises(ProofPackError, match="duplicate"):
        proofpack.parse(one + one)
    with pytest.raises(ProofPackError, match="no facts"):
        proofpack.parse("# nothing here\n")


# C2 - deterministic drafts, <=150 words, with the fact ids they used

def test_c2_draft_is_at_most_150_words_and_lists_the_fact_ids_it_used():
    draft = proposer.compose(_ranked(), PACK)
    assert draft is not None and len(draft.text.split()) <= 150
    assert draft.fact_ids and all(PACK.by_id(i) for i in draft.fact_ids)
    for fid in draft.fact_ids:
        assert PACK.by_id(fid).text in draft.text
    assert draft.text.startswith('Hello, your post "Fix n8n workflow"')


def test_c2_draft_is_deterministic_and_uses_the_facts_that_match_the_lead():
    a, b = proposer.compose(_ranked(), PACK), proposer.compose(_ranked(), PACK)
    assert a == b and "F14" in a.fact_ids  # the n8n skill line
    graph = proposer.compose(_ranked("LangGraph agent build", "langgraph human-in-the-loop agent"), PACK)
    assert "F5" in graph.fact_ids or "F13" in graph.fact_ids
    assert graph.fact_ids != a.fact_ids


def test_c2_a_very_long_lead_title_still_leaves_the_draft_within_150_words():
    long_title = "n8n " + " ".join(f"word{i}" for i in range(300))
    draft = proposer.compose(_ranked(title=long_title), PACK)
    assert len(draft.text.split()) <= 150 and "word250" not in draft.text


def test_c2_a_lead_that_matches_no_fact_gets_no_draft():
    assert proposer.compose(_ranked("Logo design", "need a logo, unpaid"), PACK) is None


# C3 - the guard

def test_c3_guard_fails_a_draft_that_claims_a_number_or_a_company_the_pack_lacks():
    ranked = _ranked()
    good = proposer.compose(ranked, PACK)
    assert proposer.check(good, ranked, PACK) == []
    fake = proposer.Draft(ranked.lead.id, good.text + " I also saved $5M at Netflix and have 12 years of experience.",
                          good.fact_ids)
    problems = proposer.check(fake, ranked, PACK)
    assert "unsupported term netflix" in problems
    assert "unsupported number 5m" in problems and "unsupported number 12" in problems
    hidden = proposer.Draft(ranked.lead.id, good.text + " Also hybrid-Netflix work.", good.fact_ids)
    assert "unsupported term netflix" in proposer.check(hidden, ranked, PACK)
    assert proposer.propose(ranked, PACK).ok


def test_c3_guard_passes_every_draft_generated_for_the_recorded_feeds(tmp_path):
    res = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    assert res.leads
    for r in res.leads:
        draft = proposer.propose(r, PACK)
        assert draft is not None and draft.ok, (r.lead.title, draft and draft.problems)


def test_c3_guard_rejects_unknown_fact_ids_missing_ids_and_over_long_drafts():
    ranked = _ranked()
    base = proposer.compose(ranked, PACK)
    assert "cites unknown fact F99" in proposer.check(proposer.Draft(base.lead_id, base.text, ("F99",)), ranked, PACK)
    assert "cites no proof-pack fact" in proposer.check(proposer.Draft(base.lead_id, base.text, ()), ranked, PACK)
    long = proposer.Draft(base.lead_id, base.text + " " + " ".join(["more"] * 150), base.fact_ids)
    assert any("over the 150 limit" in p for p in proposer.check(long, ranked, PACK))


# C4 - drafts in the digest; a failed draft is withheld with the reason

def test_c4_digest_shows_each_leads_draft_collapsed_and_neutralised():
    ranked = _ranked(title="n8n fix @octocat #7 <b>bold</b>", description="n8n python")
    draft = proposer.propose(ranked, PACK)
    md = digest.render("2026-11-06", [ranked], {"hn": 1}, partial=False, drafts={ranked.lead.id: draft})
    assert "<details>" in md and "</details>" in md and "Facts used: " + ", ".join(draft.fact_ids) in md
    drafts_section = md[md.index("<details>"):]
    assert "@octocat" not in drafts_section and "#7" not in drafts_section and "<b>" not in drafts_section
    assert "&lt;b&gt;" in drafts_section
    assert "matches work I have done" in md


def test_c4_a_draft_that_fails_the_guard_is_withheld_with_the_reason_and_never_shown():
    ranked = _ranked()
    bad = proposer.Draft(ranked.lead.id, "I saved $5M at Netflix.", ("F6",),
                         ("unsupported term netflix", "unsupported number 5m"))
    md = digest.render("2026-11-06", [ranked], {"hn": 1}, partial=False, drafts={ranked.lead.id: bad})
    assert "Draft withheld" in md and "unsupported term netflix" in md
    assert "Netflix" not in md and "$5M" not in md


def test_c4_the_daily_run_writes_guard_checked_drafts_into_the_digest_file_and_trace(tmp_path):
    res = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    out = (tmp_path / "digests" / "2026-11-06.md").read_text(encoding="utf-8")
    assert out == res.markdown and out.count("<details>") == len(res.leads) >= 1
    trace = json.loads((tmp_path / "data" / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert trace["drafts"] == len(res.leads) and trace["withheld"] == 0


def test_c4_the_daily_run_withholds_a_draft_that_fails_the_guard(tmp_path, monkeypatch):
    real = proposer.compose
    monkeypatch.setattr(proposer, "compose", lambda r, p: proposer.Draft(
        real(r, p).lead_id, "I led a team of 40 at Netflix.", real(r, p).fact_ids))
    res = run_daily(tmp_path, "2026-11-06", http_get=_fixture_get)
    assert "Draft withheld" in res.markdown and "Netflix" not in res.markdown
    trace = json.loads((tmp_path / "data" / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert trace["withheld"] == len(res.leads) and trace["drafts"] == 0


# C5 - selfhunt mark

def _led(tmp_path) -> Ledger:
    led = Ledger(tmp_path / "data" / "ledger.jsonl")
    led.append("lead", lead_id="abc123def456", source="hn", title="t", url="u", score=40, day="2026-11-06")
    return led


def test_c5_mark_appends_one_event_and_won_with_an_amount_also_records_revenue(tmp_path):
    led = _led(tmp_path)
    led.mark("abc123def456", "sent")
    assert [e["type"] for e in led.events()] == ["lead", "mark"]
    led.mark("abc123def456", "won", amount_inr=4500)
    kinds = [(e["type"], e.get("status")) for e in led.events()]
    assert kinds == [("lead", None), ("mark", "sent"), ("mark", "won"), ("revenue", None)]
    summary = led.summary()
    assert summary["revenue_inr"] == 4500 and summary["milestone"].startswith("M3")


def test_c5_mark_refuses_an_id_that_was_never_recorded_as_a_lead(tmp_path):
    led = _led(tmp_path)
    before = (tmp_path / "data" / "ledger.jsonl").read_bytes()
    with pytest.raises(LedgerError, match="never recorded as a lead"):
        led.mark("000000000000", "sent")
    assert (tmp_path / "data" / "ledger.jsonl").read_bytes() == before


def test_c5_mark_refuses_bad_amounts_bad_statuses_and_a_repeated_status(tmp_path):
    led = _led(tmp_path)
    with pytest.raises(LedgerError, match="status"):
        led.mark("abc123def456", "ghosted")
    with pytest.raises(LedgerError, match="amount"):
        led.mark("abc123def456", "sent", amount_inr=100)
    with pytest.raises(LedgerError, match="amount"):
        led.mark("abc123def456", "won", amount_inr=0)
    led.mark("abc123def456", "won", amount_inr=100)
    with pytest.raises(LedgerError, match="already"):
        led.mark("abc123def456", "won", amount_inr=100)  # would double the revenue
    assert led.summary()["revenue_inr"] == 100


def test_c5_mark_keeps_the_ledger_append_only(tmp_path):
    led = _led(tmp_path)
    path = tmp_path / "data" / "ledger.jsonl"
    before = path.read_bytes()
    led.mark("abc123def456", "sent")
    led.mark("abc123def456", "lost")
    after = path.read_bytes()
    assert after.startswith(before) and len(after) > len(before)


def test_c5_mark_cli_writes_to_the_ledger_and_exits_nonzero_on_an_unknown_id(tmp_path, monkeypatch, capsys):
    import selfhunt.__main__ as cli
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    _led(tmp_path)
    assert cli.main(["mark", "abc123def456", "sent"]) == 0
    assert cli.main(["mark", "abc123def456", "won", "--amount-inr", "2500"]) == 0
    assert cli.main(["mark", "ffffffffffff", "sent"]) == 1
    assert "never recorded as a lead" in capsys.readouterr().err
    assert cli.main(["mark", "abc123def456", "dead", "--amount-inr", "5"]) == 1
    events = Ledger(tmp_path / "data" / "ledger.jsonl").events()
    assert [e["type"] for e in events] == ["lead", "mark", "mark", "revenue"]
    assert json.loads(json.dumps(Ledger(tmp_path / "data" / "ledger.jsonl").summary()))["revenue_inr"] == 2500


# C6 - still no new network code, send, login or submit path

def test_c6_new_modules_name_no_network_library_and_no_write_verbs():
    for name in ("proofpack.py", "proposer.py"):
        src = (PKG / name).read_text(encoding="utf-8")
        assert not re.search(r"\b(urllib|http\.client|requests|httpx|socket|smtplib|subprocess)\b", src), name
        assert not re.search(r"method\s*=\s*['\"](POST|PUT|PATCH|DELETE)|\.post\(", src), name


def test_c6_loading_drafting_guarding_and_marking_work_with_the_network_disabled(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("network touched")
    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    pack = proofpack.load()
    ranked = _ranked()
    draft = proposer.propose(ranked, pack)
    assert draft.ok
    led = _led(tmp_path)
    led.mark("abc123def456", "sent")
    digest.render("2026-11-06", [ranked], {"hn": 1}, partial=False, drafts={ranked.lead.id: draft})
