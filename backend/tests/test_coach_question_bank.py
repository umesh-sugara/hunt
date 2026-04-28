import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.coach.question_bank import generate_question_bank
from hunt.persona.models import ExperienceIn, PersonaIn, SkillIn


@pytest.mark.asyncio
async def test_generate_returns_30_stratified_questions():
    persona = PersonaIn(
        full_name="Alice",
        headline="Backend engineer",
        skills=[SkillIn(name="Python"), SkillIn(name="PostgreSQL")],
        experiences=[ExperienceIn(title="Senior Engineer", company="Acme")],
    )

    fake = {
        "questions": [
            {"category": "behavioral", "text": f"Tell me about a time {i}", "rationale": "..."}
            for i in range(8)
        ] + [
            {"category": "technical", "text": f"How would you do X{i}", "rationale": "..."}
            for i in range(8)
        ] + [
            {"category": "system_design", "text": f"Design Y{i}", "rationale": "..."}
            for i in range(7)
        ] + [
            {"category": "company_fit", "text": f"Why us {i}", "rationale": "..."}
            for i in range(7)
        ]
    }

    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake)):
        bank = await generate_question_bank(
            persona=persona, jd_title="Backend Engineer", jd_company="Foo", jd_description="Python role"
        )

    assert len(bank) == 30
    cats = [q.category for q in bank]
    assert "behavioral" in cats and "technical" in cats and "system_design" in cats and "company_fit" in cats
    assert all(q.id and q.text for q in bank)


@pytest.mark.asyncio
async def test_generate_assigns_unique_ids():
    persona = PersonaIn(full_name="Alice")
    fake = {"questions": [{"category": "behavioral", "text": f"q{i}"} for i in range(30)]}
    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake)):
        bank = await generate_question_bank(
            persona=persona, jd_title="X", jd_company="Y", jd_description="Z"
        )
    assert len({q.id for q in bank}) == 30
