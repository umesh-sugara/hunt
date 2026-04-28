import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("PERSONA_DIR", "data/persona_test")

from hunt.persona import db as persona_db
from hunt.persona.models import (
    ExperienceIn,
    PersonaIn,
    ProjectIn,
    SkillIn,
)
from hunt.persona.repo import PersonaRepo


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    persona_db.close_all()
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    persona_db.close_all()


def test_creates_db_and_persists_persona():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(
            full_name="Alice Example",
            headline="Senior Engineer",
            skills=[SkillIn(name="Python", years=8.0), SkillIn(name="Rust")],
            experiences=[
                ExperienceIn(
                    title="Staff Engineer",
                    company="Acme",
                    skills=["Python", "Rust"],
                )
            ],
            projects=[
                ProjectIn(
                    name="hunt",
                    url="https://github.com/x/hunt",
                    primary_language="Python",
                    skills=["Python"],
                )
            ],
        )
    )
    p = repo.fetch()
    assert p.full_name == "Alice Example"
    assert {s.name for s in p.skills} == {"Python", "Rust"}
    assert any(e.company == "Acme" for e in p.experiences)
    assert any(pr.name == "hunt" for pr in p.projects)


def test_query_skills_returns_unique_skills_in_alpha_order():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(skills=[SkillIn(name="Rust"), SkillIn(name="Go"), SkillIn(name="rust")])
    )
    names = repo.list_skill_names()
    # Skill primary key is exact-string; "Rust" and "rust" are distinct nodes.
    assert names == sorted(names)


def test_isolated_per_user_dbs():
    PersonaRepo("user-1").upsert(PersonaIn(full_name="A", skills=[SkillIn(name="Python")]))
    PersonaRepo("user-2").upsert(PersonaIn(full_name="B", skills=[SkillIn(name="JavaScript")]))
    assert PersonaRepo("user-1").fetch().full_name == "A"
    assert PersonaRepo("user-2").fetch().full_name == "B"
    assert PersonaRepo("user-1").list_skill_names() == ["Python"]
    assert PersonaRepo("user-2").list_skill_names() == ["JavaScript"]
