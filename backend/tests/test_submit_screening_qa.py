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

    # Still dirty after the retry: None, so the caller blocks on this question instead of sending canned text
    assert out == {"Why?": None}


@pytest.mark.asyncio
async def test_mixed_clean_and_dirty_only_dirty_is_none():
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
    assert out["Q2?"] is None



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


def _aq_kwargs(questions):
    return dict(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y", jd_description="Z",
                questions=questions)


@pytest.mark.asyncio
async def test_answers_keyed_by_index_when_question_echo_is_mangled():
    qs = ["Years with Python?", "Why do you want to join us? *"]
    fake = {"answers": [{"index": 2, "question": "why do you want to join us", "answer": "Your RAG stack matches my work."},
                        {"index": 1, "question": "totally different echo", "answer": "4 years."}]}
    mock = AsyncMock(return_value=fake)
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Years with Python?": "4 years.", "Why do you want to join us? *": "Your RAG stack matches my work."}
    prompt = mock.call_args.kwargs["user_content"]
    assert "1. Years with Python?" in prompt and "2. Why do you want to join us? *" in prompt
    assert mock.call_count == 1


@pytest.mark.asyncio
async def test_answers_fall_back_to_normalised_echo_without_index():
    qs = ["Years of  Python experience?*", "Current Company"]
    fake = {"answers": [{"question": "1. years of python experience", "answer": "4 years."},
                        {"question": "CURRENT COMPANY:", "answer": "Vidysea."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Years of  Python experience?*": "4 years.", "Current Company": "Vidysea."}


@pytest.mark.asyncio
async def test_missing_and_unknown_answers_are_none_not_canned():
    qs = ["Answered?", "Skipped?", "Unsure?", "Blank?"]
    fake = {"answers": [{"index": 1, "question": "Answered?", "answer": "Yes, 4 years."},
                        {"index": 3, "question": "Unsure?", "answer": "UNKNOWN"},
                        {"index": 4, "question": "Blank?", "answer": "  "},
                        {"index": 99, "question": "Not asked", "answer": "stray"}]}
    mock = AsyncMock(return_value=fake)
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Answered?": "Yes, 4 years.", "Skipped?": None, "Unsure?": None, "Blank?": None}
    assert mock.call_count == 1  # missing/UNKNOWN is not a style violation, no retry


@pytest.mark.asyncio
async def test_malformed_entries_are_ignored():
    fake = {"answers": ["junk", None, {"index": "1", "answer": "4 years."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(["Years?"]))
    assert out == {"Years?": "4 years."}


@pytest.mark.asyncio
async def test_retry_keeps_earlier_clean_answers():
    qs = ["Q1?", "Q2?"]
    first = {"answers": [{"index": 1, "answer": "Clean one."}, {"index": 2, "answer": "I leverage cutting-edge tools."}]}
    second = {"answers": [{"index": 2, "answer": "Plain two."}]}
    mock = AsyncMock(side_effect=[first, second])
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Q1?": "Clean one.", "Q2?": "Plain two."}


@pytest.mark.asyncio
async def test_choose_options_by_index_and_normalised_echo():
    from hunt.submit.screening_qa import choose_options
    questions = [("Years of Python? *", ["0 - 3 years", "3 - 5 years"]),
                 ("Are you authorised to work in India?", ["Yes", "No"]),
                 ("Notice period", ["Immediate", "30 days"]),
                 ("Skipped?", ["Yes", "No"])]
    fake = {"choices": [{"index": 1, "question": "garbled", "choice": "3-5 years"},          # option punctuation differs
                        {"question": "are you authorised to work in india", "choice": "yes."},  # echo + option normalised
                        {"index": 3, "question": "Notice period", "choice": "UNKNOWN"}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await choose_options(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y",
                                   jd_description="Z", questions=questions, candidate_facts="")
    assert out == {"Years of Python? *": "3 - 5 years", "Are you authorised to work in India?": "Yes",
                   "Notice period": None, "Skipped?": None}


@pytest.mark.asyncio
async def test_choose_options_ambiguous_normalised_option_is_none():
    from hunt.submit.screening_qa import choose_options
    fake = {"choices": [{"index": 1, "choice": "3"}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await choose_options(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y",
                                   jd_description="Z", questions=[("Years?", ["<3", ">3"])], candidate_facts="")
    assert out == {"Years?": None}


@pytest.mark.asyncio
async def test_off_by_one_index_with_correct_echo_is_dropped_not_shifted():
    qs = ["Notice period?", "Are you authorised to work in India?", "Current CTC?"]
    # Model numbered from 0 / skipped: every index points at the next question, the echo says which one it meant.
    fake = {"answers": [{"index": 2, "question": "Notice period?", "answer": "30 days."},
                        {"index": 3, "question": "Are you authorised to work in India?", "answer": "Yes."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Notice period?": None, "Are you authorised to work in India?": None, "Current CTC?": None}


@pytest.mark.asyncio
async def test_index_and_echo_agreeing_via_normalised_match_is_kept():
    qs = ["Notice period? *", "Current CTC?"]
    fake = {"answers": [{"index": 1, "question": "notice period", "answer": "30 days."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Notice period? *": "30 days.", "Current CTC?": None}


@pytest.mark.asyncio
async def test_stray_index_falls_back_to_echo_match():
    fake = {"answers": [{"index": 99, "question": "Years?", "answer": "4 years."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(["Years?"]))
    assert out == {"Years?": "4 years."}


@pytest.mark.asyncio
async def test_ambiguous_normalised_echo_without_index_is_dropped():
    qs = ["Experience with C++?", "Experience with C#?"]
    # Both normalise to "experience with c": a non-verbatim echo cannot say which one was meant.
    fake = {"answers": [{"question": "experience with c", "answer": "3 years."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Experience with C++?": None, "Experience with C#?": None}


@pytest.mark.asyncio
async def test_verbatim_echo_disambiguates_c_plus_plus_from_c_sharp():
    qs = ["Experience with C++?", "Experience with C#?"]
    fake = {"answers": [{"question": "Experience with C#?", "answer": "None."},
                        {"question": "Experience with C++?", "answer": "3 years."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Experience with C++?": "3 years.", "Experience with C#?": "None."}


@pytest.mark.asyncio
async def test_duplicate_question_text_uses_each_answer_once():
    qs = ["Comments?", "Comments?"]
    fake = {"answers": [{"question": "Comments?", "answer": "First."}, {"question": "Comments?", "answer": "Second."}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await answer_questions(**_aq_kwargs(qs))
    assert out == {"Comments?": "First."}


@pytest.mark.asyncio
async def test_max_retries_zero_makes_one_call_and_dirty_is_none():
    bad = {"answers": [{"index": 1, "answer": "I leverage cutting-edge tools."}]}
    mock = AsyncMock(return_value=bad)
    with patch("hunt.submit.screening_qa.extract_json", new=mock):
        out = await answer_questions(**_aq_kwargs(["Why?"]), max_retries=0)
    assert out == {"Why?": None}
    assert mock.call_count == 1


@pytest.mark.asyncio
async def test_choose_options_non_dict_payload_is_all_none():
    from hunt.submit.screening_qa import choose_options
    qs = [("Authorised?", ["Yes", "No"]), ("Relocate?", ["Yes", "No"])]
    for payload in (["junk"], None, {"choices": "nope"}):
        with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=payload)):
            out = await choose_options(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y",
                                       jd_description="Z", questions=qs, candidate_facts="")
        assert out == {"Authorised?": None, "Relocate?": None}


@pytest.mark.asyncio
async def test_choose_options_off_by_one_index_with_correct_echo_is_dropped():
    from hunt.submit.screening_qa import choose_options
    qs = [("Authorised to work in India?", ["Yes", "No"]), ("Need visa sponsorship?", ["Yes", "No"])]
    fake = {"choices": [{"index": 2, "question": "Authorised to work in India?", "choice": "Yes"}]}
    with patch("hunt.submit.screening_qa.extract_json", new=AsyncMock(return_value=fake)):
        out = await choose_options(persona=_persona(), resume=_resume(), jd_title="X", jd_company="Y",
                                   jd_description="Z", questions=qs, candidate_facts="")
    assert out == {"Authorised to work in India?": None, "Need visa sponsorship?": None}
