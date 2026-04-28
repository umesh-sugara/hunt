import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("GEMINI_API_KEY", "fake")

from hunt.coach.scorer import score_answer
from hunt.coach.models import Question


@pytest.mark.asyncio
async def test_score_returns_structured_score():
    fake = {
        "overall": 4.0, "star_coverage": 4.5, "depth": 3.5, "clarity": 4.0, "conciseness": 4.0,
        "strengths": ["Clear situation"], "suggestions": ["Quantify impact"],
    }
    q = Question(id="q1", category="behavioral", text="Tell me about a time you led a migration.")
    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake)):
        s = await score_answer(question=q, answer="When I led the X migration at Acme...")
    assert s.overall == 4.0
    assert "Quantify impact" in s.suggestions


@pytest.mark.asyncio
async def test_score_clamps_values_to_1_5():
    fake = {
        "overall": 7.0, "star_coverage": 0.5, "depth": 4.0, "clarity": 4.0, "conciseness": 4.0,
        "strengths": [], "suggestions": [],
    }
    q = Question(id="q1", category="behavioral", text="Q")
    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake)):
        s = await score_answer(question=q, answer="A")
    assert 1.0 <= s.overall <= 5.0
    assert 1.0 <= s.star_coverage <= 5.0
