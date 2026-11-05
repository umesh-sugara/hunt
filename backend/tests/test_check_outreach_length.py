import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_outreach_length as c  # noqa: E402


def _one(kind: str, msg: str) -> c.Result:
    return c.check_text(f"### {kind}: Test\n> {msg}\n")[0]


def test_all_pass_and_url_excluded():
    text = (
        "### dm: A\n> Hi A, I applied (R1). Could you refer me? Resume attached.\n"
        "> https://www.linkedin.com/jobs/view/1/\n\n"
        "### note: B\n> Hi B, would like to connect.\n\n"
        "### followup: C\n> Hi C, gently following up on R1.\n"
    )
    results = c.check_text(text)
    assert [r.passed for r in results] == [True, True, True]
    assert results[0].words == 11  # URL not counted


def test_dm_too_many_words():
    r = _one("dm", " ".join(["word"] * 46) + ".")
    assert not r.passed and any("words" in p for p in r.problems)


def test_dm_too_many_sentences():
    r = _one("dm", "One. Two. Three. Four.")
    assert not r.passed and any("sentences" in p for p in r.problems)


def test_note_too_long():
    r = _one("note", "x" * 201)
    assert not r.passed and any("chars" in p for p in r.problems)


def test_followup_two_sentences_fails():
    r = _one("followup", "Hi C, following up. Any update?")
    assert not r.passed and any("sentences" in p for p in r.problems)


def test_followup_too_many_words():
    r = _one("followup", " ".join(["word"] * 26) + ".")
    assert not r.passed and any("words" in p for p in r.problems)


def test_url_trailing_period_keeps_sentence_boundary_dm():
    r = _one("dm", "Applied for R1 https://x.com/j/1. Could you refer me? Resume attached.")
    assert r.sentences == 3
    assert r.passed


def test_url_trailing_period_keeps_sentence_boundary_followup():
    r = _one("followup", "Following up on https://x/1. Any update?")
    assert r.sentences == 2
    assert not r.passed


def test_standalone_trailing_url_is_not_a_sentence():
    r = _one("dm", "Applied for R1. Could you refer me? Resume attached. https://x.com/j/1")
    assert r.sentences == 3


def test_url_words_still_excluded():
    r = _one("dm", "Applied for R1 https://x.com/j/1. Could you refer me?")
    assert r.words == 7


def test_url_regex_does_not_swallow_trailing_punctuation():
    m = c.URL_RE.search("see https://x.com/j/1. Next")
    assert m and m.group(0) == "https://x.com/j/1"


def test_note_length_counts_raw_url_chars():
    url = "https://www.linkedin.com/jobs/view/" + "1" * 200
    r = _one("note", f"Hi {url}")
    assert r.chars == len(f"Hi {url}")
    assert not r.passed and any("chars" in p for p in r.problems)


def test_abbreviation_mr_does_not_split():
    r = _one("dm", "Hi Mr. Rao, I applied. Could you refer me? Resume attached.")
    assert r.sentences == 3


def test_other_abbreviations_do_not_split():
    for msg in (
        "Hi Dr. Rao, thanks.",
        "Hi Prof. Rao and Mrs. Rao, thanks.",
        "Hi Ms. Rao, e.g. a referral, thanks.",
        "Hi Rao, i.e. a referral vs. nothing, thanks.",
        "Hi Sr. Rao, Jr. Rao and St. Rao, thanks.",
    ):
        assert _one("dm", msg).sentences == 1, msg


def test_job_id_with_decimal_does_not_split():
    r = _one("dm", "Applied for job 123.45 today. Could you refer me?")
    assert r.sentences == 2


def test_heading_without_body_fails_empty():
    results = c.check_text("### dm: A\n\n### note: B\n> Hi B.\n")
    assert [r.name for r in results] == ["A", "B"]
    assert not results[0].passed and any("empty" in p for p in results[0].problems)
    assert results[1].passed


def test_trailing_heading_without_body_fails_empty():
    results = c.check_text("### followup: Z\n")
    assert len(results) == 1 and not results[0].passed
    assert any("empty" in p for p in results[0].problems)


def test_markdown_heading_flushes_block():
    text = "### dm: A\n> Hi A.\n\n## note: C\n> Stray quote.\n"
    results = c.check_text(text)
    assert len(results) == 1
    assert results[0].name == "A" and results[0].words == 2


def test_main_exit_codes(tmp_path):
    good = tmp_path / "g.md"
    good.write_text("### note: B\n> Hi B.\n", encoding="utf-8")
    bad = tmp_path / "b.md"
    bad.write_text("### note: B\n> " + "x" * 300 + "\n", encoding="utf-8")
    assert c.main(["x", str(good)]) == 0
    assert c.main(["x", str(bad)]) == 1
