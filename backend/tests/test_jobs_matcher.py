import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.jobs.matcher import persona_text, score_match
from hunt.persona.models import (
    ExperienceIn,
    PersonaIn,
    ProjectIn,
    SkillIn,
)


def _persona() -> PersonaIn:
    return PersonaIn(
        full_name="Alice",
        headline="Backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL"), SkillIn(name="FastAPI")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme", description="Built APIs")],
        projects=[ProjectIn(name="API gateway", description="Python microservice")],
    )


def test_persona_text_includes_skills_and_experience():
    text = persona_text(_persona())
    assert "Python" in text
    assert "PostgreSQL" in text
    assert "Senior Engineer" in text


def test_score_match_returns_score_in_0_to_1():
    score = score_match(_persona(), "Python backend role with FastAPI and Postgres")
    assert 0.0 <= score <= 1.0
    assert score > 0.6  # high overlap


def test_score_match_lower_for_unrelated():
    related = score_match(_persona(), "Python backend role with FastAPI and Postgres")
    unrelated = score_match(_persona(), "Senior product designer for a fashion brand")
    assert unrelated < related


# --- rank ordering: preferences order the queue, nothing is excluded (Umesh 2026-11-06) ---

from hunt.jobs.orchestrator import _rank_score


def _rank(**kw):
    base = dict(match=0.7, legitimacy=0.9, remote=False, salary_min=None, title="AI Engineer",
                location="Pune, India", description="", years_required=3, seniority=None)
    base.update(kw)
    return _rank_score(**base)


def test_rank_location_preference_order():
    remote = _rank(remote=True, location="Remote")
    blr = _rank(location="Bengaluru, Karnataka, India")
    india = _rank(location="Pune, India")
    visa = _rank(location="Berlin, Germany", description="We offer visa sponsorship and relocation.")
    abroad = _rank(location="Berlin, Germany")
    assert remote > blr > india > visa > abroad > 0


def test_rank_salary_preference_order_inr():
    assert _rank(salary_min=4_500_000) > _rank(salary_min=3_500_000) > _rank(salary_min=None) > _rank(salary_min=2_000_000)


def test_rank_title_preference_order():
    ai = _rank(title="Agentic AI Engineer")
    mlops = _rank(title="MLOps Engineer")
    backend = _rank(title="Backend Python Engineer")
    other = _rank(title="QA Analyst")
    assert ai > mlops > backend > other > 0


def test_rank_level_is_a_penalty_not_a_block():
    on_level = _rank(years_required=4)
    senior = _rank(seniority="senior", years_required=None)
    staff = _rank(seniority="staff", years_required=10)
    assert on_level > senior > staff > 0


def test_rank_stays_in_unit_range_and_keeps_order_at_the_top():
    best = dict(remote=True, location="Remote", salary_min=6_000_000, title="GenAI Engineer")
    a, b = _rank(match=1.0, legitimacy=1.0, **best), _rank(match=0.9, legitimacy=1.0, **best)
    assert 0 < b < a <= 1.0
