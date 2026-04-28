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
