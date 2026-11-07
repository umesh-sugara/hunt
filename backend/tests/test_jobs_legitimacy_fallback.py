"""Legitimacy scoring never blocks discovery."""
import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs import legitimacy
from hunt.jobs.models import RawJob


def _raw(source):
    return RawJob(source=source, external_id="x", title="AI Engineer", company="Acme",
                  url="https://example.com/1", description="Build agents")


def test_official_ats_board_skips_the_llm(monkeypatch):
    def boom(prompt):
        raise AssertionError("no LLM call for an official board")
    monkeypatch.setattr(legitimacy, "extract_json_fast", boom)
    for source in ("greenhouse", "lever", "ashby"):
        score, reasons = legitimacy.score_legitimacy(_raw(source))
        assert score == 0.95 and reasons


def test_provider_outage_gives_neutral_score_instead_of_raising(monkeypatch):
    class ServiceUnavailable(Exception):
        pass
    def outage(prompt):
        raise ServiceUnavailable("503")
    monkeypatch.setattr(legitimacy, "extract_json_fast", outage)
    score, reasons = legitimacy.score_legitimacy(_raw("remotive"))
    assert score == 0.5 and "ServiceUnavailable" in reasons[0]


def test_tailored_resume_pipes_become_middle_dots():
    from hunt.apply.models import ResumeBlock, TailoredResume
    from hunt.apply.orchestrator import _normalize_separators
    resume = TailoredResume(full_name="A", headline="AI Engineer | Agents", contact_line="a@x.com | Bengaluru",
                            summary="s", blocks=[ResumeBlock(heading="Skills", bullets=["Python|SQL | FastAPI"])])
    _normalize_separators(resume)
    assert resume.contact_line == "a@x.com · Bengaluru" and resume.headline == "AI Engineer · Agents"
    assert resume.blocks[0].bullets == ["Python · SQL · FastAPI"]
