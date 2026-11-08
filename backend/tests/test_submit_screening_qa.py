import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.models import ResumeBlock, TailoredResume
from hunt.persona.models import ExperienceIn, PersonaIn, SkillIn
from hunt.submit.screening_qa import answer_questions


def _persona() -> PersonaIn:
    return PersonaIn(
        full_name="Umesh Sugara",
        headline="AI Engineer",
        location="India",
        skills=[
            SkillIn(name="Python", years=4),
            SkillIn(name="LangChain"),
            SkillIn(name="RAG"),
        ],
        experiences=[
            ExperienceIn(
                title="AI Engineer",
                company="Vidysea",
                start_date="2025-08",
                description="Multi-agent RAG over 59K career docs",
            )
        ],
    )


def _resume() -> TailoredResume:
    return TailoredResume(
        full_name="Umesh Sugara",
        headline="AI Engineer specializing in agentic systems",
        contact_line="umeshsugara@vidysea.com",
        summary="AI Engineer with 4 years of Python + LLM experience.",
        blocks=[ResumeBlock(heading="Skills", bullets=["Python, LangChain, RAG"])],
    )


@pytest.mark.asyncio
async def test_returns_clean_answers():
    fake = {
        "answers": [
            {"question": "Years with Python?", "answer": "4 years across production AI/ML projects at Vidysea, Google, and Paytm."},
            {"question": "Notice period?", "answer": "30 days."},
        ]
    }
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(
            persona=_persona(),
            resume=_resume(),
            jd_title="GenAI Engineer",
            jd_company="Acme",
            jd_description="Need Python + RAG.",
            questions=["Years with Python?", "Notice period?"],
        )

    assert out["Years with Python?"].startswith("4 years")
    assert out["Notice period?"] == "30 days."


@pytest.mark.asyncio
async def test_empty_question_list_returns_empty():
    out = await answer_questions(
        persona=_persona(),
        resume=_resume(),
        jd_title="X",
        jd_company="Y",
        jd_description="Z",
        questions=[],
    )
    assert out == {}


@pytest.mark.asyncio
async def test_style_violation_triggers_retry_with_clean_second_pass():
    bad = {"answers": [{"question": "Why this role?", "answer": "I'm passionate about cutting-edge AI."}]}
    good = {"answers": [{"question": "Why this role?", "answer": "Your RAG-heavy stack matches my Vidysea work on 59K-doc multi-agent extraction."}]}

    call_count = {"n": 0}

    async def fake_extract(**_kw):
        call_count["n"] += 1
        return bad if call_count["n"] == 1 else good

    with patch("hunt.submit.screening_qa.extract_json", side_effect=fake_extract):
        out = await answer_questions(
            persona=_persona(),
            resume=_resume(),
            jd_title="GenAI Engineer",
            jd_company="Acme",
            jd_description="...",
            questions=["Why this role?"],
        )

    assert call_count["n"] == 2  # retried once
    assert "Vidysea" in out["Why this role?"]


@pytest.mark.asyncio
async def test_repeated_violation_falls_back_to_canned():
    bad = {"answers": [{"question": "Why?", "answer": "I leverage cutting-edge tools."}]}

    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=bad)):
        out = await answer_questions(
            persona=_persona(),
            resume=_resume(),
            jd_title="X",
            jd_company="Y",
            jd_description="Z",
            questions=["Why?"],
        )

    # Canned fallback so submission is not blocked
    assert out["Why?"]
    assert "leverage" not in out["Why?"].lower()
    assert "cutting" not in out["Why?"].lower()


@pytest.mark.asyncio
async def test_mixed_clean_and_dirty_only_dirty_falls_back():
    bad = {
        "answers": [
            {"question": "Q1?", "answer": "Clean concrete answer with Python experience."},
            {"question": "Q2?", "answer": "As an AI, I would..."},
        ]
    }

    async def fake_extract(**_kw):
        # Both passes return the same mix — Q2 never clears
        return bad

    with patch("hunt.submit.screening_qa.extract_json", side_effect=fake_extract):
        out = await answer_questions(
            persona=_persona(),
            resume=_resume(),
            jd_title="X",
            jd_company="Y",
            jd_description="Z",
            questions=["Q1?", "Q2?"],
        )

    assert "Python" in out["Q1?"]
    assert "as an ai" not in out["Q2?"].lower()



@pytest.mark.asyncio
async def test_choose_options_keeps_only_listed_options():
    from hunt.submit.screening_qa import choose_options
    fake = {"choices": [
        {"question": "Years of Python?", "choice": "3 - 5 years"},
        {"question": "Office hub?", "choice": "UNKNOWN"},
        {"question": "Typescript years?", "choice": "7 years"},      # not an offered option
        {"question": "Gender", "choice": "decline to self-identify"},
    ]}
    questions = [("Years of Python?", ["0 - 3 years", "3 - 5 years"]),
                 ("Office hub?", ["San Francisco", "New York"]),
                 ("Typescript years?", ["0 - 3 years", "3 - 5 years"]),
                 ("Gender", ["Male", "Female", "Decline to self-identify"]),
                 ("Never answered?", ["Yes", "No"])]
    mock = AsyncMock(return_value=fake)
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        out = await choose_options(persona=_persona(), resume=_resume(), jd_title="GenAI Engineer", jd_company="Acme",
                                   jd_description="Need Python.", questions=questions,
                                   candidate_facts="Indian citizen based in India.")
    assert out == {"Years of Python?": "3 - 5 years", "Office hub?": None, "Typescript years?": None,
                   "Gender": "Decline to self-identify", "Never answered?": None}
    prompt = mock.call_args.kwargs["user_content"]
    assert "Indian citizen based in India." in prompt and "3 - 5 years" in prompt


@pytest.mark.asyncio
async def test_choose_options_empty_list_makes_no_call():
    from hunt.submit.screening_qa import choose_options
    mock = AsyncMock()
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        assert await choose_options(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y",
                                    jd_description="Z", questions=[], candidate_facts="") == {}
    mock.assert_not_called()
