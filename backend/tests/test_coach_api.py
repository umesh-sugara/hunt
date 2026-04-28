import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_coach_requires_auth(client):
    r = await client.post("/coach/somejobid/start")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_coach_full_flow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    await client.post("/auth/signup", json={"email": "c@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    user_id = me["id"]

    from hunt.jobs.models import Job
    job = Job(
        user_id=user_id, source="manual", external_id="x1",
        title="Backend Engineer", company="Foo", url="https://foo.co",
        description="Python role.",
        legitimacy_score=0.9, legitimacy_reasons=["ok"],
        match_score=0.8, rank_score=0.85,
    )
    await job.insert()

    fake_questions = {"questions": [
        {"category": "behavioral", "text": "Tell me about a time you led a project.", "rationale": "Leadership signal."},
        {"category": "technical", "text": "Explain Python's GIL.", "rationale": "Core language depth."},
    ]}
    fake_score = {
        "overall": 4.0, "star_coverage": 4.0, "depth": 4.0, "clarity": 4.0, "conciseness": 4.0,
        "strengths": ["clear structure"], "suggestions": ["quantify impact"],
    }

    with patch("hunt.coach.question_bank.extract_json", new=AsyncMock(return_value=fake_questions)):
        r = await client.post(f"/coach/{job.id}/start")

    assert r.status_code == 201
    sess = r.json()
    assert len(sess["questions"]) == 2
    qid = sess["questions"][0]["id"]
    sess_id = sess["id"]

    with patch("hunt.coach.scorer.extract_json", new=AsyncMock(return_value=fake_score)):
        r2 = await client.post(
            f"/coach/{sess_id}/answer",
            json={"question_id": qid, "answer_text": "I led a billing migration at Acme..."},
        )

    assert r2.status_code == 200
    sess2 = r2.json()
    assert len(sess2["turns"]) == 1
    assert sess2["turns"][0]["score"]["overall"] == 4.0
    assert "quantify impact" in sess2["turns"][0]["score"]["suggestions"]

    r3 = await client.post(
        f"/coach/{sess_id}/reflect",
        json={"actual_questions_asked": ["What's your favourite project?"], "user_rating": 4, "user_notes": "Felt fine."},
    )
    assert r3.status_code == 200
    sess3 = r3.json()
    assert sess3["user_rating"] == 4
    assert sess3["completed_at"] is not None

    r4 = await client.get("/coach")
    assert r4.status_code == 200
    assert len(r4.json()) == 1
