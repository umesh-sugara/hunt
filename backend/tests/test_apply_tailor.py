import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.tailor import tailor_for_job
from hunt.persona.models import ExperienceIn, PersonaIn, ProjectIn, SkillIn


@pytest.mark.asyncio
async def test_tailor_returns_resume_and_cover_letter():
    persona = PersonaIn(
        full_name="Alice Example",
        headline="Senior backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme", description="Built APIs")],
        projects=[ProjectIn(name="api-gateway", description="Python microservice")],
    )

    fake_llm = {
        "resume": {
            "full_name": "Alice Example",
            "headline": "Senior backend engineer",
            "contact_line": "alice@example.com",
            "summary": "Backend engineer with Python expertise.",
            "blocks": [
                {"heading": "Experience", "bullets": ["Built APIs at Acme"]},
                {"heading": "Skills", "bullets": ["Python, PostgreSQL"]},
            ],
        },
        "cover_letter": "Dear hiring manager, I am writing about the role...",
    }

    with patch("hunt.apply.tailor.extract_json", new=AsyncMock(return_value=fake_llm)):
        out = await tailor_for_job(
            persona=persona,
            jd_title="Backend Engineer",
            jd_company="Foo Inc",
            jd_description="We need a Python backend engineer with Postgres experience.",
        )

    assert out.resume.full_name == "Alice Example"
    assert "Python" in out.resume.summary or any("Python" in b.heading or " ".join(b.bullets).find("Python") >= 0 for b in out.resume.blocks)
    assert "hiring manager" in out.cover_letter.lower()
