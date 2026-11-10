import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")


@pytest.mark.asyncio
async def test_tailor_requires_auth(client):
    r = await client.post("/apply/somejobid/tailor")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_tailor_full_flow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    from hunt.persona import db as persona_db
    persona_db.close_all()

    # Sign up + create persona
    await client.post("/auth/signup", json={"email": "a@b.co", "password": "hunter2!"})
    await client.post("/persona/ingest/linkedin", json={"raw": {
        "profile": {"firstName": "Alice", "lastName": "Test", "headline": "Engineer"},
        "skills": ["Python"],
    }})

    # Insert a fake Job manually
    from hunt.jobs.models import Job
    me = (await client.get("/auth/me")).json()
    job = Job(
        user_id=me["id"],
        source="manual", external_id="x1",
        title="Backend Engineer", company="Foo", url="https://foo.co/jobs/1",
        description="Looking for a Python engineer.",
        legitimacy_score=0.9, legitimacy_reasons=["clear"],
        match_score=0.8, rank_score=0.85,
    )
    await job.insert()

    fake_tailor = {
        "resume": {
            "full_name": "Alice Test",
            "headline": "Engineer",
            "contact_line": "a@b.co",
            "summary": "Python backend engineer.",
            "blocks": [{"heading": "Skills", "bullets": ["Python"]}],
        },
        "cover_letter": "Dear hiring manager, I am applying to Foo for the Backend role.",
    }
    fake_critic = {"no_fabrication": True, "jd_keywords_top_third": True, "cover_letter_specific": True,
                   "ats_structure_ok": True, "no_overclaim": True, "issues": []}

    with patch("hunt.apply.tailor.extract_json", new=AsyncMock(return_value=fake_tailor)), \
         patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake_critic)):
        r = await client.post(f"/apply/{job.id}/tailor")

    assert r.status_code == 201
    body = r.json()
    assert body["resume"]["full_name"] == "Alice Test"
    assert body["critic_verdict"]["verdict"] == "pass"
    assert body["pdf_url"] == f"/apply/{job.id}/resume.pdf?artifact_id={body['id']}"

    # Confirm PDF can be downloaded
    r2 = await client.get(f"/apply/{job.id}/resume.pdf")
    assert r2.status_code == 200
    assert r2.headers["content-type"] == "application/pdf"
    assert r2.content[:4] == b"%PDF"


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["foreign_owner", "wrong_job", "missing", "invalid", "blocked"])
async def test_exact_pdf_download_rejects_wrong_packet_without_db(scenario):
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from fastapi import HTTPException
    from hunt.apply.router import download_resume
    from hunt.apply.models import TailoredArtifact
    packet = SimpleNamespace(user_id="owner", job_id="job", critic_verdict=SimpleNamespace(verdict="pass"))
    if scenario == "foreign_owner": packet.user_id = "other"
    if scenario == "wrong_job": packet.job_id = "other"
    if scenario == "missing": packet = None
    if scenario == "blocked": packet.critic_verdict.verdict = "block"
    with patch.object(TailoredArtifact, "get", AsyncMock(return_value=packet)), patch("hunt.apply.router.ensure_resume_pdf", AsyncMock()) as render:
        with pytest.raises(HTTPException) as error:
            await download_resume("job", user=SimpleNamespace(id="owner"), artifact_id="invalid" if scenario=="invalid" else str(PydanticObjectId()))
        assert error.value.status_code == 404
        render.assert_not_awaited()


@pytest.mark.asyncio
async def test_exact_pdf_download_and_latest_without_db(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from unittest.mock import MagicMock
    from hunt.apply.router import download_resume, get_tailored
    from hunt.apply.models import TailoredArtifact, TailoredResume
    from hunt.apply.pdf import ensure_resume_pdf
    from pypdf import PdfReader
    monkeypatch.chdir(tmp_path)
    first = SimpleNamespace(id=PydanticObjectId(), user_id="owner", job_id="job", pdf_path=None, save=AsyncMock(), resume=TailoredResume(full_name="First Candidate", headline="Engineer", summary="First version", blocks=[]), critic_verdict=SimpleNamespace(verdict="pass"))
    second = SimpleNamespace(**{**vars(first), "id":PydanticObjectId(), "pdf_path":None, "save":AsyncMock(), "resume":TailoredResume(full_name="Second Candidate", headline="Engineer", summary="Second version", blocks=[])})
    query = MagicMock()
    query.sort.return_value = query
    query.limit.return_value = query
    query.to_list = AsyncMock(return_value=[second])
    with patch.object(TailoredArtifact, "get", AsyncMock(return_value=first)), patch.object(TailoredArtifact, "find", return_value=query):
        exact = await download_resume("job", user=SimpleNamespace(id="owner"), artifact_id=str(first.id))
        latest = await download_resume("job", user=SimpleNamespace(id="owner"))
    assert "First Candidate" in PdfReader(exact.path).pages[0].extract_text()
    assert "Second Candidate" in PdfReader(latest.path).pages[0].extract_text()
    assert exact.path != latest.path


@pytest.mark.asyncio
async def test_retailoring_retains_prior_packets_without_db():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from beanie import PydanticObjectId
    from hunt.apply import orchestrator as flow
    from hunt.apply.models import TailoredResume, CriticVerdict
    prior = object()
    stored = [prior]
    job_id = str(PydanticObjectId())
    job = SimpleNamespace(id=job_id, user_id="owner", title="Engineer", company="Acme", description="Python")
    output = SimpleNamespace(resume=TailoredResume(full_name="Candidate", headline="Engineer", summary="Python", blocks=[]), cover_letter="Hello")
    def construct(**kwargs):
        doc = SimpleNamespace(id=PydanticObjectId(), **kwargs)
        async def insert(): stored.append(doc)
        doc.insert = insert
        return doc
    documents = MagicMock(side_effect=construct)
    with (
        patch.object(flow.Job, "get", AsyncMock(return_value=job)),
        patch.object(flow, "PersonaRepo", return_value=MagicMock(fetch=MagicMock(return_value=MagicMock()))),
        patch.object(flow, "tailor_for_job", AsyncMock(return_value=output)),
        patch.object(flow, "critique", AsyncMock(return_value=CriticVerdict(verdict="pass", score=0.95))),
        patch.object(flow, "TailoredArtifact", documents),
        patch("hunt.cockpit.bus.event_bus.emit", AsyncMock()),
    ):
        first = await flow.tailor_with_critic(user_id="owner", job_id=job_id)
        second = await flow.tailor_with_critic(user_id="owner", job_id=job_id)
    assert stored == [prior, first, second]
    assert first.id != second.id
    documents.find.assert_not_called()


@pytest.mark.asyncio
async def test_reviewer_notes_survive_critic_revisions_without_db(monkeypatch):
    from unittest.mock import MagicMock
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.apply import orchestrator as flow
    from hunt.apply.models import TailoredResume, CriticVerdict
    from hunt.apply.tailor import TailorOutput
    notes=["Keep project scope accurate"]
    resume=TailoredResume(full_name="Candidate",headline="Engineer",summary="Summary",blocks=[])
    output=TailorOutput(resume=resume,cover_letter="Letter")
    documents=MagicMock()
    documents.return_value=SimpleNamespace(id=PydanticObjectId(),insert=AsyncMock(),revision_count=1)
    job_id=str(PydanticObjectId())
    monkeypatch.setattr(flow.Job,"get",AsyncMock(return_value=SimpleNamespace(user_id="owner",title="Engineer",company="Co",description="JD")))
    monkeypatch.setattr(flow,"PersonaRepo",lambda _:SimpleNamespace(fetch=lambda:None))
    monkeypatch.setattr("hunt.cockpit.bus.event_bus.emit",AsyncMock())
    tailor=AsyncMock(return_value=output)
    monkeypatch.setattr(flow,"tailor_for_job",tailor)
    monkeypatch.setattr(flow,"critique",AsyncMock(side_effect=[CriticVerdict(verdict="revise",score=.7,issues=["Improve alignment"]),CriticVerdict(verdict="pass",score=.9,issues=[])]))
    monkeypatch.setattr(flow,"TailoredArtifact",documents)
    await flow.tailor_with_critic(user_id="owner",job_id=job_id,reviewer_notes=notes)
    assert tailor.await_args_list[0].kwargs["revision_notes"]==notes
    assert tailor.await_args_list[1].kwargs["revision_notes"]==notes+["Improve alignment"]
    assert notes==["Keep project scope accurate"]


@pytest.mark.asyncio
async def test_low_keyword_coverage_adds_revision_note_and_retries(monkeypatch):
    from unittest.mock import MagicMock
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.apply import orchestrator as flow
    from hunt.apply.models import TailoredResume, CriticVerdict
    from hunt.apply.tailor import TailorOutput
    from hunt.persona.models import PersonaIn, SkillIn
    persona = PersonaIn(skills=[SkillIn(name="Python"), SkillIn(name="LangGraph"), SkillIn(name="FastAPI")])
    weak = TailorOutput(resume=TailoredResume(full_name="C", headline="Engineer", summary="Engineer.", blocks=[]), cover_letter="L")
    strong = TailorOutput(resume=TailoredResume(full_name="C", headline="Engineer",
        summary="Core stack: Python, LangGraph, FastAPI.", blocks=[]), cover_letter="L")
    documents = MagicMock(return_value=SimpleNamespace(id=PydanticObjectId(), insert=AsyncMock(), revision_count=1))
    job_id = str(PydanticObjectId())
    monkeypatch.setattr(flow.Job, "get", AsyncMock(return_value=SimpleNamespace(
        user_id="owner", title="Agentic AI Engineer", company="Co",
        description="Python, LangGraph and FastAPI for agents. Kubernetes is a plus.")))
    monkeypatch.setattr(flow, "PersonaRepo", lambda _: SimpleNamespace(fetch=lambda: persona))
    monkeypatch.setattr("hunt.cockpit.bus.event_bus.emit", AsyncMock())
    tailor = AsyncMock(side_effect=[weak, strong])
    critic = AsyncMock(return_value=CriticVerdict(verdict="pass", score=.9, issues=[]))
    monkeypatch.setattr(flow, "tailor_for_job", tailor)
    monkeypatch.setattr(flow, "critique", critic)
    monkeypatch.setattr(flow, "TailoredArtifact", documents)
    await flow.tailor_with_critic(user_id="owner", job_id=job_id)
    assert tailor.await_count == 2
    second_notes = tailor.await_args_list[1].kwargs["revision_notes"]
    assert "langgraph" in second_notes[0].lower() and "fastapi" in second_notes[0].lower()
    assert "kubernetes" not in second_notes[0].lower()   # persona lacks it: never demanded
    assert critic.await_count == 1                        # weak attempt never reached the critic
    stored = documents.call_args.kwargs
    assert stored["keyword_coverage"] >= 0.70
    assert stored["missing_keywords"] == []
    assert stored["jd_profile"].role_family == "agentic_ai_engineer"


@pytest.mark.asyncio
async def test_coverage_gate_gives_up_after_max_revisions_and_stores_gap(monkeypatch):
    from unittest.mock import MagicMock
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.apply import orchestrator as flow
    from hunt.apply.models import TailoredResume, CriticVerdict
    from hunt.apply.tailor import TailorOutput
    from hunt.persona.models import PersonaIn, SkillIn
    persona = PersonaIn(skills=[SkillIn(name="Python"), SkillIn(name="LangGraph")])
    weak = TailorOutput(resume=TailoredResume(full_name="C", headline="Engineer", summary="Engineer.", blocks=[]), cover_letter="L")
    documents = MagicMock(return_value=SimpleNamespace(id=PydanticObjectId(), insert=AsyncMock(), revision_count=2))
    monkeypatch.setattr(flow.Job, "get", AsyncMock(return_value=SimpleNamespace(
        user_id="owner", title="AI Engineer", company="Co", description="Python and LangGraph.")))
    monkeypatch.setattr(flow, "PersonaRepo", lambda _: SimpleNamespace(fetch=lambda: persona))
    monkeypatch.setattr("hunt.cockpit.bus.event_bus.emit", AsyncMock())
    tailor = AsyncMock(return_value=weak)
    monkeypatch.setattr(flow, "tailor_for_job", tailor)
    monkeypatch.setattr(flow, "critique", AsyncMock(return_value=CriticVerdict(verdict="pass", score=.9, issues=[])))
    monkeypatch.setattr(flow, "TailoredArtifact", documents)
    await flow.tailor_with_critic(user_id="owner", job_id=str(PydanticObjectId()))
    assert tailor.await_count == flow.MAX_REVISIONS + 1
    stored = documents.call_args.kwargs
    assert stored["keyword_coverage"] < 0.70
    assert set(stored["missing_keywords"]) == {"python", "langgraph"}
    assert any("coverage" in i.lower() for i in stored["critic_verdict"].issues)


def test_render_resume_pdf_returns_page_count_and_warns_when_long(tmp_path):
    from hunt.apply.models import ResumeBlock, TailoredResume
    from hunt.apply import pdf
    short = TailoredResume(full_name="A", headline="h", summary="s", blocks=[ResumeBlock(heading="Skills", bullets=["Python"])])
    assert pdf.render_resume_pdf(short, tmp_path / "s.pdf") == 1
    long = TailoredResume(full_name="A", headline="h", summary="s",
        blocks=[ResumeBlock(heading=f"Role {j}", bullets=[f"Bullet number {i} " * 6 for i in range(2)]) for j in range(40)])
    with patch.object(pdf, "log") as log:
        assert pdf.render_resume_pdf(long, tmp_path / "l.pdf") >= 2
    assert log.warning.called


# --- review round 1: fabrication gate, revision-note hygiene, coverage retry ----------

def _gate_persona():
    from hunt.persona.models import EducationIn, ExperienceIn, PersonaIn, ProjectIn, SkillIn
    return PersonaIn(
        full_name="Alice Test", headline="AI Engineer", summary="Builds agents with Python.",
        skills=[SkillIn(name="Python", years=4), SkillIn(name="LangGraph"), SkillIn(name="FastAPI")],
        experiences=[ExperienceIn(title="AI Engineer", company="Acme Corp", start_date="2021-01",
                                  end_date="2024-07", description="Cut latency by 40% for 10K students")],
        projects=[ProjectIn(name="agent-kit", description="LangGraph agents served by FastAPI")],
        educations=[EducationIn(degree="BTech", institution="Delhi Institute", field="CS")],
    )


def _out(summary="Python and LangGraph engineer.", headline="AI Engineer", bullets=None, cover="Dear team."):
    from hunt.apply.models import ResumeBlock, TailoredResume
    from hunt.apply.tailor import TailorOutput
    return TailorOutput(
        resume=TailoredResume(full_name="Alice Test", headline=headline, summary=summary,
                              contact_line="alice@example.com +91 98765 43210",
                              blocks=[ResumeBlock(heading="Experience", bullets=bullets or ["Built LangGraph agents with Python"])]),
        cover_letter=cover)


def test_validate_clean_artifact_has_no_failures():
    from hunt.apply.orchestrator import _validate_artifact
    out = _out(bullets=["Cut latency by 40% for 10K students using Python and FastAPI at Acme Corp"],
               cover="Dear team at Foo Inc, I have 3+ years building LangGraph agents.")
    assert _validate_artifact(_gate_persona(), out, company="Foo Inc") == []


def test_validate_flags_unsupported_skill_term():
    from hunt.apply.orchestrator import _validate_artifact
    fails = _validate_artifact(_gate_persona(), _out(bullets=["Deployed on Kubernetes with Kafka"]))
    joined = " ".join(fails).lower()
    assert "kubernetes" in joined and "kafka" in joined


def test_validate_flags_unknown_employer_and_institution():
    from hunt.apply.orchestrator import _validate_artifact
    fails = _validate_artifact(_gate_persona(), _out(bullets=["Led agents at Globex Technologies",
                                                              "Studied at Oxford University"]))
    joined = " ".join(fails)
    assert "Globex" in joined and "Oxford" in joined


def test_validate_flags_inflated_years():
    from hunt.apply.orchestrator import _validate_artifact
    assert any("years" in f for f in _validate_artifact(_gate_persona(), _out(summary="8+ years of Python.")))
    assert not any("years" in f for f in _validate_artifact(_gate_persona(), _out(summary="3+ years of Python.")))


def test_validate_flags_seniority_words_not_in_persona():
    from hunt.apply.orchestrator import _validate_artifact
    fails = _validate_artifact(_gate_persona(), _out(headline="Principal AI Architect"))
    joined = " ".join(fails).lower()
    assert "principal" in joined and "architect" in joined


def test_validate_numeric_provenance():
    from hunt.apply.orchestrator import _validate_artifact
    fails = _validate_artifact(_gate_persona(), _out(bullets=["Improved accuracy by 95%", "Served 500 users",
                                                              "Cut latency by 40%", "Reached 10K students in 2024"]))
    joined = " ".join(fails)
    assert "95%" in joined and "500" in joined
    assert "40%" not in joined and "10K" not in joined and "2024" not in joined


def test_validate_skipped_when_persona_unknown():
    from hunt.apply.orchestrator import _validate_artifact
    assert _validate_artifact(None, _out(bullets=["Kubernetes 99%"])) == []


def test_evidence_warnings_core_stack_and_repetition():
    from hunt.apply.models import ResumeBlock, TailoredResume
    from hunt.apply.orchestrator import _evidence_warnings
    from hunt.apply.tailor import TailorOutput
    out = TailorOutput(cover_letter="c", resume=TailoredResume(
        full_name="A", headline="h", summary="Python and Python engineer. Core stack: Python, LangGraph, FastAPI.",
        blocks=[ResumeBlock(heading="Experience", bullets=["Python Python Python Python service"])]))
    joined = " ".join(_evidence_warnings(out))
    assert "langgraph" in joined and "fastapi" in joined   # no bullet evidence
    assert "'python' appears 3 times" in joined and "max 2" in joined   # summary + core line


def test_evidence_warnings_count_only_headline_summary_and_core_line():
    from hunt.apply.models import ResumeBlock, TailoredResume
    from hunt.apply.orchestrator import _evidence_warnings
    from hunt.apply.tailor import TailorOutput
    # Skills used in many Experience/Projects bullets are fine; core line stops at the sentence end.
    out = TailorOutput(cover_letter="c", resume=TailoredResume(
        full_name="A", headline="AI Engineer", summary="Builds agents.",
        blocks=[ResumeBlock(heading="Skills", bullets=["Core stack: Python, LangGraph. Also Python and Python here"]),
                ResumeBlock(heading="Experience", bullets=["Python service", "Python jobs", "Python tests", "LangGraph"])]))
    assert not any("appears" in w for w in _evidence_warnings(out))
    out.resume.blocks[0].bullets = ["Core stack: Python, Python, Python"]
    assert any("'python' appears 3 times" in w for w in _evidence_warnings(out))


async def _run_flow(monkeypatch, persona, outputs, verdicts, job_desc, *, reviewer_notes=None, title="AI Engineer",
                    submit_after_pass=False):
    from unittest.mock import MagicMock
    from types import SimpleNamespace
    from beanie import PydanticObjectId
    from hunt.apply import orchestrator as flow
    documents = MagicMock(return_value=SimpleNamespace(id=PydanticObjectId(), insert=AsyncMock(), revision_count=0))
    monkeypatch.setattr(flow.Job, "get", AsyncMock(return_value=SimpleNamespace(
        user_id="owner", title=title, company="Foo Inc", description=job_desc)))
    monkeypatch.setattr(flow, "PersonaRepo", lambda _: SimpleNamespace(fetch=lambda: persona))
    monkeypatch.setattr("hunt.cockpit.bus.event_bus.emit", AsyncMock())
    tailor = AsyncMock(side_effect=outputs)
    critic = AsyncMock(side_effect=verdicts)
    monkeypatch.setattr(flow, "tailor_for_job", tailor)
    monkeypatch.setattr(flow, "critique", critic)
    monkeypatch.setattr(flow, "TailoredArtifact", documents)
    await flow.tailor_with_critic(user_id="owner", job_id=str(PydanticObjectId()), reviewer_notes=reviewer_notes,
                                  submit_after_pass=submit_after_pass)
    return tailor, critic, documents.call_args.kwargs


@pytest.mark.asyncio
async def test_fabrication_gate_retries_with_remove_note_before_critic(monkeypatch):
    from hunt.apply.models import CriticVerdict
    bad = _out(bullets=["Deployed on Kubernetes"])
    good = _out(bullets=["Built LangGraph agents with Python"])
    ok = CriticVerdict(verdict="pass", score=.9, issues=[])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), [bad, good], [ok],
                                             "Python LangGraph role")
    assert tailor.await_count == 2 and critic.await_count == 1
    note = tailor.await_args_list[1].kwargs["revision_notes"][0]
    assert note.startswith("Remove:") and "kubernetes" in note.lower()
    assert stored["validation_issues"] == []
    assert stored["critic_verdict"].verdict == "pass"


@pytest.mark.asyncio
async def test_persistent_fabrication_forces_revise_never_pass(monkeypatch):
    from hunt.apply import orchestrator as flow
    from hunt.apply.models import CriticVerdict
    # a different failure each attempt, so the repeated-failure shortcut does not apply
    bad = [_out(bullets=["Deployed on Kubernetes"]), _out(bullets=["Deployed on Kafka"]),
           _out(bullets=["Deployed on Kubernetes with Kafka"])]
    ok = CriticVerdict(verdict="pass", score=.95, issues=[])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), bad, [ok],
                                             "Python LangGraph role")
    assert tailor.await_count == flow.MAX_REVISIONS + 1 and critic.await_count == 1
    v = stored["critic_verdict"]
    assert v.verdict == "revise" and v.score < 0.80
    assert any("kubernetes" in i.lower() for i in v.issues)
    assert stored["validation_issues"]


@pytest.mark.asyncio
async def test_only_issues_feed_revision_notes_not_flags_for_human(monkeypatch):
    from hunt.apply.models import CriticVerdict
    out = _out(bullets=["Built LangGraph agents with Python"])
    revise = CriticVerdict(verdict="revise", score=.7, issues=["tighten summary"],
                           flags_for_human=["JD asks 10+ years; candidate has 3"])
    ok = CriticVerdict(verdict="pass", score=.9, issues=[])
    tailor, _, stored = await _run_flow(monkeypatch, _gate_persona(), [out, out], [revise, ok],
                                        "Python LangGraph role")
    notes = tailor.await_args_list[1].kwargs["revision_notes"]
    assert "tighten summary" in " ".join(notes)
    assert "10+ years" not in " ".join(notes)


@pytest.mark.asyncio
async def test_reviewer_notes_survive_coverage_gate_retry(monkeypatch):
    from hunt.apply.models import CriticVerdict, TailoredResume
    from hunt.apply.tailor import TailorOutput
    weak = TailorOutput(cover_letter="c", resume=TailoredResume(full_name="A", headline="AI Engineer", summary="Engineer.", blocks=[]))
    strong = _out(summary="Core stack: Python, LangGraph, FastAPI.", bullets=["Built LangGraph agents with Python and FastAPI"])
    ok = CriticVerdict(verdict="pass", score=.9, issues=[])
    notes = ["Keep project scope accurate"]
    tailor, _, _ = await _run_flow(monkeypatch, _gate_persona(), [weak, strong], [ok],
                                   "Python, LangGraph and FastAPI for agents.", reviewer_notes=notes)
    assert tailor.await_args_list[0].kwargs["revision_notes"] == notes
    second = tailor.await_args_list[1].kwargs["revision_notes"]
    assert second[0] == notes[0]
    assert "Missing JD keywords that ARE in the persona" in second[1]
    assert "Never repeat a keyword more than twice in the summary and Core stack line combined" in second[1]
    assert "Experience and Projects bullets may use a skill wherever the persona genuinely shows it" in second[1]


# --- round 3: contextual ambiguity checks, headline, years, seniority, org, ATS (2026-10-04) ---

def _fails(persona, out, **kw):
    from hunt.apply.orchestrator import _validate_artifact
    return _validate_artifact(persona, out, **kw)


def test_go_to_market_prose_is_not_a_skill_claim():
    out = _out(summary="Python engineer who ran go-to-market analytics. Go beyond the basics.")
    assert _fails(_gate_persona(), out) == []


def test_skills_go_fails_when_persona_lacks_go_and_passes_when_it_has_it():
    from hunt.persona.models import SkillIn
    persona = _gate_persona()
    out = _out(bullets=["Go"])
    assert any("Go" in f for f in _fails(persona, out))
    out2 = _out(bullets=["Python, Go, FastAPI"])
    assert any("Go" in f for f in _fails(persona, out2))
    assert any("Go" in f for f in _fails(persona, _out(bullets=["Services in Golang"])))
    with_go = persona.model_copy(update={"skills": [*persona.skills, SkillIn(name="Go")]})
    assert _fails(with_go, out) == [] and _fails(with_go, out2) == []


@pytest.mark.parametrize("text,label", [
    ("Backend in Node.js", "Node"),
    ("Backend in NodeJS", "Node"),
    ("Designed RESTful API layers", "REST"),
    ("Built REST API endpoints", "REST"),
    ("Fine-tuned models from Hugging Face", "Hugging"),
    ("Ran a vector database", "vector"),
    ("Added vector search", "vector"),
])
def test_contextual_ambiguous_terms_fail_without_persona_evidence(text, label):
    fails = _fails(_gate_persona(), _out(bullets=[text]))
    assert any(label.lower() in f.lower() for f in fails), fails


def test_contextual_ambiguous_terms_pass_when_persona_has_them():
    persona = _gate_persona().model_copy(update={"summary": "Builds agents with Python, Node.js, REST API design, "
                                                  "Hugging Face and vector search."})
    out = _out(bullets=["Node.js services", "REST API design", "Hugging Face models", "vector search"])
    assert _fails(persona, out) == []
    # the bare English words stay harmless
    assert _fails(_gate_persona(), _out(summary="Python engineer. Prompt design, voice of the customer, evaluation, "
                                                "a rest day, a node in the graph, vector of values.")) == []


def test_headline_must_be_real_headline_or_title():
    persona = _gate_persona()
    assert _fails(persona, _out(headline="AI Engineer")) == []
    assert _fails(persona, _out(headline="ai  engineer.")) == []
    assert any("headline" in f for f in _fails(persona, _out(headline="Agentic AI Engineer")))
    other = persona.model_copy(update={"headline": "Builder of agents"})
    assert _fails(other, _out(headline="AI Engineer")) == []          # real job title
    assert any("headline" in f for f in _fails(other, _out(headline="Staff ML Platform Owner")))
    from hunt.persona.models import PersonaIn, SkillIn
    bare = PersonaIn(skills=[SkillIn(name="Python")])
    assert not any("headline" in f for f in _fails(bare, _out(headline="Anything Goes", summary="Python.")))


def test_seniority_word_needs_headline_or_title_not_summary():
    persona = _gate_persona().model_copy(update={"summary": "Worked with senior leadership, a founder and a fellow."})
    for word in ("Senior", "Sr", "Chief", "VP", "Distinguished", "Fellow", "Founder"):
        fails = _fails(persona, _out(headline=f"{word} AI Engineer"))
        assert any(f"'{word.lower()}'" in f for f in fails), (word, fails)
    senior = persona.model_copy(update={"headline": "Senior AI Engineer"})
    assert not any("seniority" in f for f in _fails(senior, _out(headline="Senior AI Engineer")))


def test_years_skill_specific_and_general_ceiling():
    persona = _gate_persona()    # total ~3.5y -> floor 3; Python 4y; LangGraph no years
    assert not any("years" in f for f in _fails(persona, _out(summary="4 years of Python.")))
    assert any("years" in f for f in _fails(persona, _out(summary="5 years of Python.")))
    assert not any("years" in f for f in _fails(persona, _out(summary="3+ years with LangGraph.")))
    assert any("years" in f for f in _fails(persona, _out(summary="4+ years in LangGraph.")))
    assert any("years" in f for f in _fails(persona, _out(summary="4+ years building agents.")))   # general: floor(total)
    assert not any("years" in f for f in _fails(persona, _out(summary="3+ years building agents.")))


def test_years_without_total_must_appear_verbatim_in_persona():
    from hunt.persona.models import ExperienceIn, PersonaIn, SkillIn
    persona = PersonaIn(headline="AI Engineer", skills=[SkillIn(name="Python")], summary="Over 6 years shipping software.",
                        experiences=[ExperienceIn(title="AI Engineer", company="Acme", start_date="2018-01",
                                                  end_date="not a date")])
    assert any("years" in f for f in _fails(persona, _out(summary="9+ years of Python.")))
    assert not any("years" in f for f in _fails(persona, _out(summary="6+ years of Python.")))


def test_org_heuristic_ignores_common_phrases_and_jd_names_in_cover_letter():
    persona = _gate_persona()
    out = _out(bullets=["Designed Distributed Systems for agents", "Ran agents at Scale", "Worked at Production speed",
                        "Operated at The edge"])
    assert _fails(persona, out) == []
    cover = "Dear team, Globex Corp builds products that serve 500 customers."
    assert any("Globex" in f for f in _fails(persona, _out(cover=cover)))
    assert any("500" in f for f in _fails(persona, _out(cover=cover)))
    jd = "Globex Corp is hiring. We serve 500 customers."
    assert _fails(persona, _out(cover=cover), jd_description=jd) == []
    # no JD exemption for the resume body
    assert any("500" in f for f in _fails(persona, _out(bullets=["Served 500 customers"]), jd_description=jd))


def test_org_suffix_restricted():
    persona = _gate_persona()
    assert any("Initech Pvt" in f for f in _fails(persona, _out(bullets=["Built agents for Initech Pvt"])))
    assert _fails(persona, _out(bullets=["Built agents with Cloud Solutions Labs patterns"])) == []


def test_ats_heading_and_character_checks():
    from hunt.apply.models import ResumeBlock
    persona = _gate_persona()
    ok = _out()
    for heading in ("Skills", "experience", "PROJECTS", "Education", "Certifications"):
        ok.resume.blocks = [ResumeBlock(heading=heading, bullets=["Built LangGraph agents with Python"])]
        assert _fails(persona, ok) == []
    for heading in ("Summary", "Technical Wizardry"):
        ok.resume.blocks = [ResumeBlock(heading=heading, bullets=["Built LangGraph agents with Python"])]
        assert any("heading" in f.lower() for f in _fails(persona, ok)), heading
    for bad in ("Python | LangGraph", "Python\tLangGraph", "**Python** agents", "# Python agents"):
        fails = _fails(persona, _out(bullets=["fine line", bad]))
        assert any("ATS format" in f for f in fails), bad
    # contact line may use separators
    assert _fails(persona, _out()) == []


def test_ats_resume_word_limit():
    persona = _gate_persona()
    long = _out(bullets=["Built Python agents " * 40] * 8)      # 8 * 120 words
    assert any("words" in f for f in _fails(persona, long))
    assert not any("words" in f for f in _fails(persona, _out()))


@pytest.mark.asyncio
async def test_flags_for_human_block_auto_submit(monkeypatch):
    # level flags block auto-submit only while LEVEL_GATE_ENABLED is on (2026-11-06); the gate is read through
    # hunt.submit.tier_router.level_gate_enabled (the same switch submit/orchestrator.py uses)
    from unittest.mock import AsyncMock
    from hunt.apply.models import CriticVerdict
    out = _out(bullets=["Built LangGraph agents with Python"])
    attempt = AsyncMock()
    monkeypatch.setattr("hunt.submit.orchestrator.attempt_single", attempt)
    flagged = CriticVerdict(verdict="pass", score=.95, issues=[], flags_for_human=["JD asks 10+ years"])
    monkeypatch.setattr("hunt.submit.tier_router.level_gate_enabled", lambda: True)
    await _run_flow(monkeypatch, _gate_persona(), [out], [flagged], "Python LangGraph role", submit_after_pass=True)
    attempt.assert_not_awaited()
    monkeypatch.setattr("hunt.submit.tier_router.level_gate_enabled", lambda: False)
    flagged = CriticVerdict(verdict="pass", score=.95, issues=[], flags_for_human=["JD asks 10+ years"])
    await _run_flow(monkeypatch, _gate_persona(), [out], [flagged], "Python LangGraph role", submit_after_pass=True)
    attempt.assert_awaited_once()
    attempt.reset_mock()
    monkeypatch.setattr("hunt.submit.tier_router.level_gate_enabled", lambda: True)
    clean = CriticVerdict(verdict="pass", score=.95, issues=[])
    await _run_flow(monkeypatch, _gate_persona(), [out], [clean], "Python LangGraph role", submit_after_pass=True)
    attempt.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", ["Resume fabricates a Kubernetes role", "unsupported claim: 8 years of Rust",
                                  "skill not in the persona: Go", "misleading employer name"])
async def test_non_level_flags_block_auto_submit_even_with_level_gate_off(monkeypatch, flag):
    from unittest.mock import AsyncMock
    from hunt.apply.models import CriticVerdict
    out = _out(bullets=["Built LangGraph agents with Python"])
    attempt = AsyncMock()
    monkeypatch.setattr("hunt.submit.orchestrator.attempt_single", attempt)
    monkeypatch.setattr("hunt.submit.tier_router.level_gate_enabled", lambda: False)
    flagged = CriticVerdict(verdict="pass", score=.95, issues=[], flags_for_human=["JD asks 10+ years", flag])
    await _run_flow(monkeypatch, _gate_persona(), [out], [flagged], "Python LangGraph role", submit_after_pass=True)
    attempt.assert_not_awaited()


def test_blocking_human_flag_rules():
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag(["JD asks 10+ years"], gate_on=False) is None
    assert blocking_human_flag([" ", ""], gate_on=True) is None
    assert blocking_human_flag(["JD asks 10+ years", "x"], gate_on=True) == "JD asks 10+ years"
    assert blocking_human_flag(["Staff level", "Unverifiable metric"], gate_on=False) == "Unverifiable metric"
    assert blocking_human_flag(None, gate_on=False) is None


@pytest.mark.parametrize("flag", [
    "Not supported by persona", "fake degree", "Exaggerated leadership scope", "made-up employer", "lied about tenure",
    "Title inflation", "Role requires US work authorization", "Requires security clearance",
    "Senior role requires US work authorization", "Staff level; fake degree", "unverifiable metric", "something odd",
    "Overstated senior experience", "Misrepresents years at Acme", "Embellished staff-level scope", "Padded years of experience",
    "Contradicts persona on seniority", "Cannot verify 8 years of Kubernetes", "Can't verify senior title",
    "Senior titles don't match persona", "Years of experience doesn't match resume", "Seniority mismatch with persona facts",
    "Unsupportable principal-level claim", "Senior level requires Kubernetes", "7 years at Google",
])
def test_blocking_human_flag_parks_anything_that_is_not_known_level_wording(flag):
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag(["JD asks 10+ years", flag], gate_on=False) == flag


@pytest.mark.parametrize("flag", [
    "JD asks 10+ years", "Staff-level role", "seniority mismatch: needs 7 yrs", "Principal engineer scope",
    "Senior level, above persona years", "role is above level", "Overqualified for this role", "Under-qualified: needs level 5",
    "Requires 10+ years of experience", "Principal / Staff level",
])
def test_blocking_human_flag_lets_known_level_wording_rank_only(flag):
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag([flag], gate_on=False) is None


@pytest.mark.parametrize("flag", [
    "Missing observability keywords", "Resume lacks Kafka experience", "No hands-on experience with Spark",
    "JD wants eval frameworks; not mentioned in resume", "Keyword gap: Kafka, Spark", "Limited exposure to Airflow",
    "4 yrs vs 5+ required", "JD asks 5+ years, persona has 4 years", "Only 4 years of experience vs 5+",
    "Years of experience short of the 5+ asked", "Seniority gap: Senior role, persona is mid-level",
])
def test_blocking_human_flag_gate_off_ignores_keyword_and_years_gaps(flag):
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag([flag], gate_on=False) is None


@pytest.mark.parametrize("flag", [
    "Resume claims Kafka experience the persona does not have", "Fabricated Spark production experience",
    "Unsupported claim: led a team of 10", "Missing Kafka but the resume claims it",
    "Requires active TS/SCI security clearance", "Missing US work authorization", "Must be a US citizen",
    "Location legally required: must reside in Germany", "Eligible to work in the EU only",
    "Missing Kafka; lacks evidence of an employer", "something odd", "Kafka looks off",
    # resume-side assertions with a gap word (review 2026-11-10): the resume may hold what the persona lacks
    "Resume includes Kafka, which the persona lacks", "Resume lists Spark, absent from persona",
    "Resume says led team of 10; persona has no experience managing",
    "Persona has no experience with Kafka but resume describes production Kafka work",
    # hard-requirement eligibility and resume-quality wording
    "Candidate lacks US-based presence", "Missing Singapore PR", "Lacks fluent German (required)",
    "Missing required PhD degree", "Missing AWS certification required", "Keyword stuffing detected",
])
def test_blocking_human_flag_gate_off_still_blocks_fabrication_eligibility_unknown(flag):
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag([flag], gate_on=False) == flag


@pytest.mark.parametrize("flag", [
    "Missing observability keywords", "4 yrs vs 5+ required", "JD asks 10+ years", "Staff-level role",
])
def test_blocking_human_flag_gate_on_blocks_gap_and_level_flags(flag):
    from hunt.apply.orchestrator import blocking_human_flag
    assert blocking_human_flag([flag], gate_on=True) == flag


def test_unsupported_senior_is_stripped_before_the_gate():
    # qwen3 keeps writing 'Senior' into headline/summary; dropping an unsupported adjective is truthful,
    # and it stops every packet failing the fabrication gate on its last attempt (2026-11-08).
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(headline="Senior AI Engineer", summary="Sr. AI engineer building agents. Senior-level Python.")
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.headline == "AI Engineer"
    assert "senior" not in out.resume.summary.lower() and "sr" not in out.resume.summary.lower().split()
    assert not any("seniority" in f for f in _fails(_gate_persona(), out))
    kept = _out(headline="Senior AI Engineer")
    _strip_unsupported_seniority(_gate_persona().model_copy(update={"headline": "Senior AI Engineer"}), kept.resume)
    assert kept.resume.headline == "Senior AI Engineer"
    arch = _out(headline="Architect AI Engineer")
    _strip_unsupported_seniority(_gate_persona(), arch.resume)
    assert arch.resume.headline == "Architect AI Engineer"   # other words still go to the gate


def test_unsupported_lead_is_stripped_from_headline_and_summary():
    # qwen3 writes 'Lead AI Engineer'; the gate flags 'lead' (not in any real title), so every attempt failed.
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(headline="Lead AI Engineer", summary="A Lead AI engineer building agents. Staff Python developer.")
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.headline == "AI Engineer"
    assert out.resume.summary == "An AI engineer building agents. Python developer."
    assert not any("seniority" in f for f in _fails(_gate_persona(), out))
    kept = _out(headline="Lead AI Engineer")
    _strip_unsupported_seniority(_gate_persona().model_copy(update={"headline": "Lead AI Engineer"}), kept.resume)
    assert kept.resume.headline == "Lead AI Engineer"
    other = _out(headline="Principal AI Engineer")
    _strip_unsupported_seniority(_gate_persona().model_copy(update={"headline": "Lead AI Engineer"}), other.resume)
    assert other.resume.headline == "AI Engineer"   # a persona 'lead' never excuses 'principal'


@pytest.mark.parametrize("text", [
    "Led a team of 5 engineers.", "Leading the agent platform.", "Lead the migration to LangGraph.",
    "Senior/Lead AI Engineer", "Team of engineers; staff of ten.",
])
def test_lead_strip_leaves_verbs_and_glued_forms(text):
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(summary=text)
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.summary == text


def test_experience_bullets_are_never_touched_by_the_seniority_strip():
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(bullets=["Led a team of 5 on LangGraph agents", "Worked as Lead AI Engineer"])
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == ["Led a team of 5 on LangGraph agents", "Worked as Lead AI Engineer"]


def _skills_out(skills=None, core=None, bullets=None, summary="Python and LangGraph engineer."):
    from hunt.apply.models import ResumeBlock
    out = _out(summary=summary, bullets=bullets)
    skill_bullets = ([f"Core stack: {core}"] if core else []) + (skills or [])
    out.resume.blocks = [ResumeBlock(heading="Skills", bullets=skill_bullets), *out.resume.blocks]
    return out


def test_unsupported_skills_are_stripped_from_skills_and_core_stack():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(core="Python, observability, LangGraph, Java",
                      skills=["Languages: Python, Java, FastAPI", "Observability, Kafka", "Frameworks: Kubernetes"])
    assert any("skill" in f for f in _fails(_gate_persona(), out))
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == ["Core stack: Python, LangGraph", "Languages: Python, FastAPI"]
    assert not any("skill" in f for f in _fails(_gate_persona(), out))


def test_strip_unsupported_skills_handles_body_summary_core_and_and():
    from hunt.apply.models import ResumeBlock
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _out(summary="Builds agents. Core stack: Python, Kafka and LangGraph. Ships fast.")
    out.resume.blocks = [ResumeBlock(heading="Skills", body="Python, Java, Cloud (FastAPI, LangGraph)"),
                         ResumeBlock(heading="Experience", bullets=["Built LangGraph agents with Python"])]
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.summary == "Builds agents. Core stack: Python and LangGraph. Ships fast."
    assert out.resume.blocks[0].body == "Python, Cloud (FastAPI, LangGraph)"
    gone = _out(summary="Builds agents. Core stack: Java. Ships fast.")
    _strip_unsupported_skills(_gate_persona(), gone.resume)
    assert gone.resume.summary == "Builds agents. Ships fast."


def test_supported_skills_stay_untouched():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(core="Python, LangGraph, FastAPI", skills=["Languages: Python", "Agents; Prompt design"])
    before = [list(b.bullets) for b in out.resume.blocks]
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert [list(b.bullets) for b in out.resume.blocks] == before


def test_skills_strip_never_rewrites_experience_or_prose_skill_lines():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(core="Python", skills=["Deployed models on Kubernetes, Docker and Kafka at scale"],
                      bullets=["Deployed on Kubernetes with Kafka, Java"])
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[1].bullets == ["Deployed on Kubernetes with Kafka, Java"]
    assert out.resume.blocks[0].bullets[1] == "Deployed models on Kubernetes, Docker and Kafka at scale"
    fails = " ".join(_fails(_gate_persona(), out)).lower()
    assert "kubernetes" in fails and "kafka" in fails and "java" in fails   # the gate still catches them


def test_core_stack_block_folds_into_skills():
    # The prompt asks for a 'Core stack:' line; qwen3 makes it a section heading, which the ATS gate rejects.
    from hunt.apply.models import ResumeBlock
    from hunt.apply.orchestrator import _fold_core_stack_block
    out = _out()
    out.resume.blocks = [ResumeBlock(heading="Core stack:", bullets=["Python", "LangGraph"]),
                         ResumeBlock(heading="Experience", bullets=["Built LangGraph agents with Python"]),
                         ResumeBlock(heading="Skills", bullets=["FastAPI"])]
    _fold_core_stack_block(out.resume)
    assert [b.heading for b in out.resume.blocks] == ["Experience", "Skills"]
    assert out.resume.blocks[1].bullets == ["Core stack: Python, LangGraph", "FastAPI"]
    alone = _out()
    alone.resume.blocks = [ResumeBlock(heading="Core Stack", body="Python, LangGraph"),
                           ResumeBlock(heading="Experience", bullets=["Built LangGraph agents with Python"])]
    _fold_core_stack_block(alone.resume)
    assert [(b.heading, b.bullets) for b in alone.resume.blocks][0] == ("Skills", ["Core stack: Python, LangGraph"])
    assert not any("heading" in f for f in _fails(_gate_persona(), alone))


@pytest.mark.parametrize("text,expected", [
    ("Worked as a senior AI engineer.", "Worked as an AI engineer."),
    ("A Senior engineer who ships.", "An engineer who ships."),
    ("Built X. Senior engineer who ships.", "Built X. Engineer who ships."),
    ("Reported to the senior.", "Reported to the."),
    ("Sr. AI engineer.", "AI engineer."),
    ("Senior-level Python.", "Python."),
    ("A senior data engineer.", "A data engineer."),
    ("Para one.\n\nPara two.", "Para one.\n\nPara two."),
    ("Built agents with LangGraph.", "Built agents with LangGraph."),
    ("Senior/Lead AI Engineer", "Senior/Lead AI Engineer"),
    ("AI Engineer (Senior)", "AI Engineer (Senior)"),
    ("senior-most leader", "senior-most leader"),
    ("Seniority matters.", "Seniority matters."),
])
def test_senior_strip_keeps_text_well_formed(text, expected):
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(summary=text)
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.summary == expected


# --- seniority strip is limited to the candidate's OWN title adjective (2026-11-08) ---

@pytest.mark.parametrize("text", [
    "Built a lead scoring model.", "Tech Lead Python Developer", "Team Lead AI Engineer", "Technical Lead ML Engineer",
    "Worked with the lead engineer.", "Built lead generation tooling with the lead gen analyst.",
    "Cut lead time for the data engineer.", "Applied principal component analysis as a data scientist.",
    "Ran a staff augmentation programme with a staff developer.", "Mentored the principal engineer.",
    "Lead scoring engineer building models.", "Lead generation specialist.", "Lead gen analyst.",
    "Lead time analyst.", "Principal component analyst.", "Staff augmentation consultant.",
])
def test_non_title_lead_principal_staff_phrases_stay_untouched(text):
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    for field in ("summary", "headline"):
        out = _out()
        setattr(out.resume, field, text)
        _strip_unsupported_seniority(_gate_persona(), out.resume)
        assert getattr(out.resume, field) == text


def test_rank_strip_applies_only_at_title_position():
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out(headline="Lead AI Engineer", summary="Lead AI Engineer with 4 years of Python. Built a lead scoring model.")
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.headline == "AI Engineer"
    assert out.resume.summary == "AI Engineer with 4 years of Python. Built a lead scoring model."
    sentence = _out(summary="A lead ML engineer who ships agents. Worked with the lead engineer. Principal Data Scientist.")
    _strip_unsupported_seniority(_gate_persona(), sentence.resume)
    assert sentence.resume.summary == "An ML engineer who ships agents. Worked with the lead engineer. Data Scientist."


@pytest.mark.parametrize("text,expected", [
    ("Lead Gen AI Engineer", "Gen AI Engineer"),
    ("Lead AI/ML Engineer", "AI/ML Engineer"),
    ("Lead C++ Developer", "C++ Developer"),
    ("Principal Data Scientist", "Data Scientist"),
    ("Staff Backend Software Engineer", "Backend Software Engineer"),
    ("Lead the engineer team.", "Lead the engineer team."),
    ("Lead data analyst training for new hires.", "Lead data analyst training for new hires."),
    ("Principal data scientist.", "Principal data scientist."),
    ("Lead Gen analyst", "Gen analyst"),
    ("Lead gen analyst", "Lead gen analyst"),
])
def test_rank_strip_requires_title_case_words_before_the_role_noun(text, expected):
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    for field in ("summary", "headline"):
        out = _out()
        setattr(out.resume, field, text)
        _strip_unsupported_seniority(_gate_persona(), out.resume)
        assert getattr(out.resume, field) == expected


@pytest.mark.parametrize("text,expected", [
    ("A lead UI engineer", "A UI engineer"),
    ("A lead UX designer", "A UX designer"),
    ("A lead US Cloud developer", "A US Cloud developer"),
    ("A lead ML engineer", "An ML engineer"),
    ("A lead LLM engineer", "An LLM engineer"),
    ("A lead SRE engineer", "An SRE engineer"),
    ("A lead MLOps engineer", "An MLOps engineer"),
    ("A lead NLP engineer", "An NLP engineer"),
    ("A lead R&D engineer", "An R&D engineer"),
    ("A lead AI engineer", "An AI engineer"),
    ("An lead Data engineer", "A Data engineer"),
    ("A lead Embedded engineer", "An Embedded engineer"),
    ("A lead Python Developer", "A Python Developer"),
    ("A Lead European Software Engineer", "A European Software Engineer"),
    ("An lead European Data Engineer", "A European Data Engineer"),
])
def test_article_after_rank_strip(text, expected):
    from hunt.apply.orchestrator import _strip_unsupported_seniority
    out = _out()
    out.resume.summary = text
    _strip_unsupported_seniority(_gate_persona(), out.resume)
    assert out.resume.summary == expected


@pytest.mark.parametrize("text,expected", [
    ("a UI", "a"), ("a use", "a"), ("an umbrella", "an"), ("a unit", "a"),
    ("a European", "a"), ("an Euro", "a"), ("an engineer", "an"),
])
def test_article_helper(text, expected):
    from hunt.apply.orchestrator import _article_for
    assert _article_for(text.split(" ", 1)[1]) == expected


def test_skills_strip_splits_slash_but_keeps_known_tokens():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(skills=["Languages: Python/Java", "Practices: TCP/IP, A/B testing", "Tools: CI/CD"])
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets[0] == "Languages: Python"
    assert out.resume.blocks[0].bullets[1] == "Practices: TCP/IP, A/B testing"   # known slash tokens stay whole
    assert out.resume.blocks[0].bullets[2:] == []                                # CI/CD is one unsupported item


def test_skills_label_with_slash_is_a_label_and_values_are_kept():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(skills=["CI/CD: Python, FastAPI", "Frontend/Backend: React, Python", "Languages: Python"])
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == ["Python, FastAPI", "Frontend/Backend: Python", "Languages: Python"]


def test_skills_strip_filters_inside_parentheses():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(skills=["Cloud (FastAPI, Kafka)", "Cloud (Kafka)", "Cloud (FastAPI, LangGraph, Python)"])
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == ["Cloud (FastAPI)", "Cloud", "Cloud (FastAPI, LangGraph, Python)"]
    assert not any("skill" in f for f in _fails(_gate_persona(), out))
    bad_outer = _skills_out(skills=["Kubernetes (Python)"])
    _strip_unsupported_skills(_gate_persona(), bad_outer.resume)
    assert bad_outer.resume.blocks[0].bullets == []


def test_unsupported_label_is_dropped_and_the_kept_items_stay_as_a_bare_list():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(skills=["Observability: LangGraph, Python", "Observability: Kafka"])
    assert any("skill" in f for f in _fails(_gate_persona(), out))
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == ["LangGraph, Python"]
    assert not any("skill" in f for f in _fails(_gate_persona(), out))


@pytest.mark.parametrize("line,expected", [
    ("Kafka: 8 years, Python: 3 years", ["Python: 3 years"]),     # inline 'Skill: qualifier': the whole segment goes
    ("Python: 3 years, Kafka: 8 years", ["Python: 3 years"]),
    ("Kafka: 8 years", []),                                        # qualifier-only value: drop the bullet
    ("Kafka: expert", []),
    ("Led Kafka migration: saved 40% cost", []),
    ("Observability: LangGraph, Python", ["LangGraph, Python"]),   # every kept item is a recognised skill: kept
    ("Observability: 5 years, Python", []),                        # digit-led kept item: drop the bullet
    ("Observability: Python, advanced", []),                       # qualifier-only kept item: drop the bullet
])
def test_flagged_label_keeps_values_only_when_every_item_is_a_skill(line, expected):
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(skills=[line])
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.blocks[0].bullets == expected


def test_every_core_stack_line_is_cleaned():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _skills_out(core="Python, Java", skills=["Core stack: Kafka, LangGraph"],
                      summary="Core stack: Java, Python. Builds agents. CORE STACK: LangGraph, Kafka. Ships fast.")
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.summary == "Core stack: Python. Builds agents. CORE STACK: LangGraph. Ships fast."
    assert out.resume.blocks[0].bullets == ["Core stack: Python", "Core stack: LangGraph"]
    assert not any("skill" in f for f in _fails(_gate_persona(), out))
    gone = _out(summary="Core stack: Java. Builds agents. Core stack: Kafka. Ships fast.")
    _strip_unsupported_skills(_gate_persona(), gone.resume)
    assert gone.resume.summary == "Builds agents. Ships fast."


def test_core_stack_inside_parentheses_ends_at_the_closing_paren():
    from hunt.apply.orchestrator import _strip_unsupported_skills
    out = _out(summary="Builds agents (core stack: Python, Java) daily.")
    _strip_unsupported_skills(_gate_persona(), out.resume)
    assert out.resume.summary == "Builds agents (core stack: Python) daily."
    gone = _out(summary="Builds agents (core stack: Java) daily.")
    _strip_unsupported_skills(_gate_persona(), gone.resume)
    assert gone.resume.summary == "Builds agents daily."



# --- round 4: org capture, cover-letter strip, lacked JD keywords, repeated-failure shortcut (2026-11-08) ---

def _cover_fails(cover, **kw):
    return _fails(_gate_persona(), _out(cover=cover), **kw)


def test_org_at_does_not_cross_a_sentence_boundary_and_company_parenthetical_is_dropped():
    cover = "I am excited about the role at Jobgether. My experience building LangGraph agents with Python fits."
    assert _cover_fails(cover, company="Jobgether (partner employer undisclosed)") == []
    fails = _cover_fails(cover, company="Acme")
    assert any("'Jobgether'" in f for f in fails), fails
    assert not any("My" in f for f in fails)


def test_org_at_still_sees_a_name_wrapped_onto_the_next_line():
    from hunt.apply.orchestrator import _ORG_AT
    assert [m.group(1) for m in _ORG_AT.finditer("I worked at\nGoogle on LangGraph.")] == ["Google"]
    assert [m.group(1) for m in _ORG_AT.finditer("I worked at\r\n  Google Cloud\nlast year.")] == ["Google Cloud"]


def test_org_at_keeps_dotted_names_but_not_sentence_periods():
    fails = _cover_fails("I admire the work at Amazon.com. Then I built LangGraph agents.")
    assert any("'Amazon.com'" in f for f in fails), fails
    fails = _cover_fails("I admire the work at Fakecorp Inc. Later I built LangGraph agents.")
    assert any("Fakecorp Inc" in f for f in fails), fails
    fails = _cover_fails("I admire the work at Jobgether.\nMy LangGraph agents fit.")
    assert [f for f in fails if f.startswith("organisation")] == ["organisation 'Jobgether' is not in the persona"]


def test_org_at_passes_the_personas_own_employer_across_a_sentence_boundary():
    persona = _gate_persona()
    assert _fails(persona, _out(cover="At Acme Corp. I led LangGraph agents.")) == []
    assert _fails(persona, _out(cover="I worked at Acme Corp. I led LangGraph agents.")) == []
    persona.experiences[0].company = "Vidysea Education Private Limited"
    assert _fails(persona, _out(cover="At Vidysea Education Private Limited. I led LangGraph agents.")) == []
    assert _fails(persona, _out(cover="I worked at Vidysea Education Private Limited. I led LangGraph agents.")) == []


def test_org_suffixed_does_not_cross_a_sentence_or_line_boundary():
    cover = "Dear team. I am keen on Jobgether. Stanford University taught me LangGraph agents with Python."
    for company in ("Jobgether (partner employer undisclosed)", "Jobgether", "Acme"):
        orgs = [f for f in _cover_fails(cover, company=company) if f.startswith("organisation")]
        assert orgs == ["organisation 'Stanford University' is not in the persona"], (company, orgs)
    nl = "Dear team,\nI like Jobgether\nStanford University taught me LangGraph agents with Python."
    orgs = [f for f in _cover_fails(nl, company="Jobgether") if f.startswith("organisation")]
    assert orgs == ["organisation 'Stanford University' is not in the persona"], orgs


def test_org_suffixed_persona_employer_with_suffix_is_not_split_into_unknown_suffix():
    persona = _gate_persona()
    persona.experiences[0].company = "Acme Corp Private Limited"
    for cover in ("At Acme Corp Private Limited I led LangGraph agents with Python.",
                  "I worked with Acme Corp Private Limited. I led LangGraph agents with Python."):
        orgs = [f for f in _fails(persona, _out(cover=cover)) if f.startswith("organisation")]
        assert orgs == [], orgs


_OBS = ("Dear team. My background in hybrid-RAG systems and observability frameworks makes me a strong fit. "
        "I built LangGraph agents with Python.")


def test_cover_sentences_with_unsupported_skills_are_dropped_whole():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences
    out = _out(cover=_OBS)
    assert _fails(_gate_persona(), out)                      # the gate sees observability
    removed = _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter == "Dear team. I built LangGraph agents with Python."
    assert len(removed) == 1 and "observability" in removed[0]
    assert _fails(_gate_persona(), out) == []                # strip and gate agree


def test_cover_strip_keeps_paragraphs_and_leaves_clean_or_short_letters_alone():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences
    out = _out(cover="Dear team,\n\nI use Kafka daily. I built LangGraph agents with Python.\n\nRegards,\nAlice")
    _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter == "Dear team,\n\nI built LangGraph agents with Python.\n\nRegards,\nAlice"
    out = _out(cover="Dear team,\n\nI like LangGraph. I use Kafka daily.\n\nI built agents with Python.\n\nRegards,\nAlice")
    _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter == "Dear team,\n\nI like LangGraph.\n\nI built agents with Python.\n\nRegards,\nAlice"
    clean = _out(cover="Dear team. I built LangGraph agents.")
    assert _strip_unsupported_cover_sentences(_gate_persona(), clean) == []
    assert clean.cover_letter == "Dear team. I built LangGraph agents."
    short = _out(cover="I use Kafka. I use Kubernetes.")       # fewer than 2 sentences would remain
    assert _strip_unsupported_cover_sentences(_gate_persona(), short) == []
    assert short.cover_letter == "I use Kafka. I use Kubernetes."
    assert _fails(_gate_persona(), short)                    # so the gate reports it
    assert _strip_unsupported_cover_sentences(_gate_persona(), _out(cover="")) == []


_EVAL_JD = "We need agent, eval and python experience."


def _core_out(core="Core stack: agent, eval", cover="Dear team. I built LangGraph agents with Python."):
    from hunt.apply.models import ResumeBlock
    out = _out(cover=cover)
    out.resume.blocks = [ResumeBlock(heading="Skills", bullets=[core]), *out.resume.blocks]
    return out


def test_lacked_jd_keyword_in_core_stack_skills_or_cover_is_a_failure():
    persona = _gate_persona()
    assert any("skill 'eval' is not in the persona" in f for f in _fails(persona, _core_out(), jd_description=_EVAL_JD))
    assert _fails(persona, _core_out(), jd_description="We need agent and python experience.") == []   # not a JD keyword
    assert _fails(persona, _core_out(core="Core stack: agent, python"), jd_description=_EVAL_JD) == []
    skills_block = _core_out(core="Python, eval")
    assert any("'eval'" in f for f in _fails(persona, skills_block, jd_description=_EVAL_JD))
    in_summary = _out(summary="Python engineer. Core stack: agent, eval.")
    assert any("'eval'" in f for f in _fails(persona, in_summary, jd_description=_EVAL_JD))
    cover = _out(cover="Dear team. I will bring eval to your agents. I built LangGraph agents with Python.")
    assert any("'eval'" in f for f in _fails(persona, cover, jd_description=_EVAL_JD))
    # prose use of the word in an experience bullet stays exempt
    prose = _out(bullets=["Built agents and an eval harness with Python"])
    assert _fails(persona, prose, jd_description=_EVAL_JD) == []


def test_strips_remove_lacked_jd_keywords_so_gate_and_strip_agree():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences, _strip_unsupported_skills
    persona = _gate_persona()
    out = _core_out(cover="Dear team. Your team's eval needs are clear. I built LangGraph agents with Python.")
    out.resume.summary = "Python engineer. Core stack: agent, eval."
    lacks = {"eval"}
    assert _strip_unsupported_skills(persona, out.resume) == []              # without lacks: nothing to strip
    assert _strip_unsupported_skills(persona, out.resume, lacks)
    removed = _strip_unsupported_cover_sentences(persona, out, lacks)
    assert len(removed) == 1 and "eval" in removed[0]
    assert out.resume.blocks[0].bullets == ["Core stack: agent"]
    assert out.resume.summary == "Python engineer. Core stack: agent."
    assert out.cover_letter == "Dear team. I built LangGraph agents with Python."
    assert _fails(persona, out, jd_description=_EVAL_JD) == []


@pytest.mark.asyncio
async def test_tailor_flow_strips_lacked_keyword_and_cover_sentences_before_the_gate(monkeypatch):
    from hunt.apply.models import CriticVerdict
    out = _core_out(cover=_OBS)
    ok = CriticVerdict(verdict="pass", score=.9, issues=[])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), [out], [ok], _EVAL_JD, title="Agent Engineer")
    assert tailor.await_count == 1 and critic.await_count == 1
    assert stored["validation_issues"] == []
    assert stored["cover_letter"] == "Dear team. I built LangGraph agents with Python."
    assert stored["resume"].blocks[0].bullets == ["Core stack: agent"]
    assert stored["critic_verdict"].verdict == "pass"


@pytest.mark.asyncio
async def test_repeated_identical_gate_failures_skip_the_next_tailor_call(monkeypatch):
    from hunt.apply.models import CriticVerdict
    bad = _out(bullets=["Deployed on Kubernetes"])
    ok = CriticVerdict(verdict="pass", score=.95, issues=[])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), [bad] * 3, [ok], "Python LangGraph role")
    assert tailor.await_count == 2 and critic.await_count == 1       # attempt 2 repeated attempt 1: no third call
    v = stored["critic_verdict"]
    assert v.verdict == "revise" and v.score < 0.80
    assert any("kubernetes" in i.lower() for i in v.issues) and stored["validation_issues"]


@pytest.mark.asyncio
async def test_stalled_failures_do_not_loop_when_the_critic_asks_for_revision(monkeypatch):
    from hunt.apply.models import CriticVerdict
    bad = _out(bullets=["Deployed on Kubernetes"])
    revise = CriticVerdict(verdict="revise", score=.7, issues=["tighten"])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), [bad] * 3, [revise], "Python LangGraph role")
    assert tailor.await_count == 2 and critic.await_count == 1
    assert stored["critic_verdict"].verdict == "revise"


def _uni_persona():
    persona = _gate_persona()
    persona.educations[0].institution = "Delhi University"
    return persona


def _org_fails(cover, company="Acme"):
    return [f for f in _fails(_uni_persona(), _out(cover=cover), company=company) if f.startswith("organisation")]


@pytest.mark.parametrize("joiner", [" ", " ", " ", "　", "\n"])
def test_org_suffixed_joiners_cover_unicode_spaces_and_a_lone_suffix_never_passes(joiner):
    cover = f"Dear team. Stanford{joiner}University taught me LangGraph with Python."
    assert _org_fails(cover) == ["organisation 'Stanford University' is not in the persona"], repr(joiner)


def test_org_suffixed_own_institution_passes_and_lone_suffix_fails_closed():
    assert _org_fails("Dear team. Delhi University taught me LangGraph with Python.") == []
    assert _org_fails("Dear team. Delhi University taught me LangGraph with Python.") == []
    assert _org_fails("Dear team. Delhi\nUniversity taught me LangGraph with Python.") == []
    lone = _org_fails("Dear team.\n\nUniversity taught me LangGraph with Python.")
    assert lone == ["organisation 'University' is not in the persona"], lone


def test_cover_strip_does_not_split_after_abbreviations():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences
    out = _out(cover="Dear team. I build tools, e.g. Kafka and Python. I built LangGraph agents.")
    removed = _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter in ("Dear team. I built LangGraph agents.",
                                "Dear team. I build tools, e.g. Kafka and Python. I built LangGraph agents.")
    assert "e.g. I built" not in out.cover_letter
    assert removed == [] or "e.g. Kafka and Python." in removed[0]
    kept_letter = "Dear team. I know Kafka, i.e. streaming. I built LangGraph agents with Python."
    out = _out(cover=kept_letter)
    _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter in ("Dear team. I built LangGraph agents with Python.", kept_letter)
    for abbr in ("vs.", "etc.", "Mr.", "Dr.", "Inc.", "Ltd."):
        letter = f"Dear team. I use Kafka {abbr} Python daily. I built LangGraph agents with Python."
        out = _out(cover=letter)
        removed = _strip_unsupported_cover_sentences(_gate_persona(), out)
        assert out.cover_letter in ("Dear team. I built LangGraph agents with Python.", letter), abbr
        assert removed in ([], [f"I use Kafka {abbr} Python daily."]), (abbr, removed)


def test_cover_strip_keeps_a_comma_salutation_as_its_own_unit():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences
    out = _out(cover="Dear team,\nI use Kafka.\nI built agents with Python. I like LangGraph.")
    removed = _strip_unsupported_cover_sentences(_gate_persona(), out)
    assert out.cover_letter == "Dear team,\nI built agents with Python. I like LangGraph."
    assert removed == ["I use Kafka."]


def test_cover_strip_keeps_the_letter_when_a_drop_would_leave_a_fragment():
    from hunt.apply.orchestrator import _strip_unsupported_cover_sentences
    for cover in ("Dear team. I use Kafka daily. and I built LangGraph agents with Python.",      # lowercase neighbour
                  "Dear team\n\nI use Kafka daily. I built LangGraph agents with Python."):        # no terminal before
        out = _out(cover=cover)
        assert _strip_unsupported_cover_sentences(_gate_persona(), out) == []
        assert out.cover_letter == cover
        assert _fails(_gate_persona(), out)                                       # so the gate reports it


# --- summary / headline / bullet strips: the gate's unsupported-skill predicate, applied to prose -------------

_OBS_SUMMARY = "Proven track record in scalable agent systems, observability, and retrieval-augmented generation."


def test_summary_list_item_with_unsupported_skill_is_removed_and_grammar_fixed():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    out = _out(summary=_OBS_SUMMARY)
    assert any("observability" in f for f in _fails(_gate_persona(), out))      # the real failing case
    removed = _strip_unsupported_summary(_gate_persona(), out.resume)
    assert out.resume.summary == "Proven track record in scalable agent systems and retrieval-augmented generation."
    assert removed == ["observability"]
    assert _fails(_gate_persona(), out) == []                                  # strip and gate agree


def test_summary_list_keeps_oxford_comma_with_three_or_more_items_left():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    out = _out(summary="Experienced in agent systems, Python, observability, and FastAPI.")
    assert _strip_unsupported_summary(_gate_persona(), out.resume) == ["observability"]
    assert out.resume.summary == "Experienced in agent systems, Python, and FastAPI."
    out = _out(summary="Experienced in agent systems, Kafka, observability, and Python.")
    assert _strip_unsupported_summary(_gate_persona(), out.resume) == ["Kafka", "observability"]
    assert out.resume.summary == "Experienced in agent systems and Python."
    out = _out(summary="Python engineer. Strong in agent systems and Kafka. Builds LangGraph agents.")
    _strip_unsupported_summary(_gate_persona(), out.resume)
    assert out.resume.summary == "Python engineer. Strong in agent systems. Builds LangGraph agents."


def test_summary_sentence_outside_a_list_is_dropped_whole_when_two_remain():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    out = _out(summary="Python engineer. I run Kafka clusters daily. Builds LangGraph agents.")
    removed = _strip_unsupported_summary(_gate_persona(), out.resume)
    assert out.resume.summary == "Python engineer. Builds LangGraph agents."
    assert removed == ["I run Kafka clusters daily."]
    assert _fails(_gate_persona(), out) == []


def test_summary_is_kept_when_a_drop_would_leave_fewer_than_two_sentences():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    for summary in ("I run Kafka clusters daily.", "Python engineer. I run Kafka clusters daily."):
        out = _out(summary=summary)
        assert _strip_unsupported_summary(_gate_persona(), out.resume) == []
        assert out.resume.summary == summary
        assert _fails(_gate_persona(), out)                                     # so the gate still reports it
    clean = _out(summary="Python engineer. Builds LangGraph agents.")
    assert _strip_unsupported_summary(_gate_persona(), clean.resume) == []


def test_headline_is_never_rewritten_it_is_left_to_the_gate():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    for headline in ("AI Engineer, Kafka and Python", "Kafka | AI Engineer"):
        out = _out(headline=headline)
        assert _strip_unsupported_summary(_gate_persona(), out.resume) == []
        assert out.resume.headline == headline
        assert _fails(_gate_persona(), out)                                     # so the gate still reports it


# Sentences whose list is not a clean noun-list tail: left unchanged (a one-sentence summary cannot be dropped
# either), so the gate still reports them.
_NOT_A_CLEAN_TAIL = [
    "Deep expertise in agent systems and Kafka, with 3 years building production LLM apps.",   # trailing clause
    "Built agent systems (LangGraph, Kafka), and Python services.",                           # parentheses
    "Experienced in agent systems and Kafka, plus Python.",                                  # 'plus' is not an item
    "Agent systems, Kafka, and Python; shipped to 10K students.",                            # semicolon clause
    "Built agents, Kafka and Python.",                                                       # verb-phrase lead
    "Experienced in agent systems, Kafka, and delivering Python services.",                  # verb-phrase item
    "Experienced in agent systems, Kafka, and Python pipelines for large teams.",            # long item
]


@pytest.mark.parametrize("summary", _NOT_A_CLEAN_TAIL)
def test_summary_list_that_is_not_a_clean_noun_tail_is_left_unchanged_and_the_gate_reports_it(summary):
    from hunt.apply.orchestrator import _drop_list_items, _strip_unsupported_summary
    out = _out(summary=summary)
    assert _strip_unsupported_summary(_gate_persona(), out.resume) == []
    assert out.resume.summary == summary
    assert any("kafka" in f for f in _fails(_gate_persona(), out))
    assert _drop_list_items(summary, lambda t: "Kafka" in t) == (summary, [])


def test_thousands_comma_in_a_list_sentence_is_never_split_into_items():
    from hunt.apply.orchestrator import _drop_list_items
    s = "Experienced in agent systems, Kafka, and 10,000 users."
    assert _drop_list_items(s, lambda t: "Kafka" in t) == (s, [])
    assert _drop_list_items("Experienced in agent systems, Kafka, 1,200,000 records.",
                            lambda t: "Kafka" in t) == ("Experienced in agent systems, Kafka, 1,200,000 records.", [])
    # decimals and a comma NOT between digits still work
    assert _drop_list_items("Experienced in agent systems, Kafka, and Python 3.11.",
                            lambda t: "Kafka" in t) == ("Experienced in agent systems and Python 3.11.", ["Kafka"])


def test_oxford_comma_follows_the_final_separator_of_a_mixed_list():
    from hunt.apply.orchestrator import _drop_list_items
    out, removed = _drop_list_items("Experienced in agent systems, Kafka and FastAPI, and AWS.",
                                    lambda t: "Kafka" in t)
    assert removed == ["Kafka"] and out == "Experienced in agent systems, FastAPI, and AWS."
    out, removed = _drop_list_items("Experienced in agent systems, FastAPI, Kafka, and AWS.",
                                    lambda t: "Kafka" in t)
    assert removed == ["Kafka"] and out == "Experienced in agent systems, FastAPI, and AWS."


def test_summary_unclean_sentence_is_dropped_whole_when_two_other_sentences_remain():
    from hunt.apply.orchestrator import _strip_unsupported_summary
    out = _out(summary="Python engineer. Built agents, Kafka and Python. Builds LangGraph agents.")
    assert _strip_unsupported_summary(_gate_persona(), out.resume) == ["Built agents, Kafka and Python."]
    assert out.resume.summary == "Python engineer. Builds LangGraph agents."
    assert _fails(_gate_persona(), out) == []


def test_bullet_with_unsupported_skill_is_dropped_only_when_two_bullets_remain():
    from hunt.apply.orchestrator import _strip_unsupported_bullets
    out = _out(bullets=["Built LangGraph agents with Python", "Deployed on Kubernetes",
                        "Cut latency by 40% for 10K students using FastAPI at Acme Corp"])
    assert _strip_unsupported_bullets(_gate_persona(), out.resume) == ["Deployed on Kubernetes"]
    assert out.resume.blocks[0].bullets == ["Built LangGraph agents with Python",
                                            "Cut latency by 40% for 10K students using FastAPI at Acme Corp"]
    out = _out(bullets=["Built LangGraph agents with Python", "Deployed on Kubernetes"])
    assert _strip_unsupported_bullets(_gate_persona(), out.resume) == []        # only 1 would remain
    assert len(out.resume.blocks[0].bullets) == 2 and _fails(_gate_persona(), out)
    only = _out(bullets=["Deployed on Kubernetes"])
    assert _strip_unsupported_bullets(_gate_persona(), only.resume) == []


def test_blank_bullets_do_not_count_toward_the_two_bullet_minimum():
    from hunt.apply.orchestrator import _strip_unsupported_bullets
    out = _out(bullets=["Built LangGraph agents with Python", "", "  ", "Deployed on Kubernetes"])
    assert _strip_unsupported_bullets(_gate_persona(), out.resume) == []        # only 1 real bullet would remain
    assert len(out.resume.blocks[0].bullets) == 4 and _fails(_gate_persona(), out)


def test_bullet_strip_handles_block_body_like_the_gate():
    from hunt.apply.orchestrator import _strip_unsupported_bullets
    out = _out(bullets=["Built LangGraph agents with Python", "Served agents with FastAPI"])
    out.resume.blocks[0].body = "Ran Kafka clusters"
    assert any("kafka" in f for f in _fails(_gate_persona(), out))              # the gate scans the body
    assert _strip_unsupported_bullets(_gate_persona(), out.resume) == ["Ran Kafka clusters"]
    assert out.resume.blocks[0].body is None
    assert _fails(_gate_persona(), out) == []
    multi = _out(bullets=["Built LangGraph agents with Python"])
    multi.resume.blocks[0].body = "Served agents with FastAPI\nRan Kafka clusters"
    assert _strip_unsupported_bullets(_gate_persona(), multi.resume) == ["Ran Kafka clusters"]
    assert multi.resume.blocks[0].body == "Served agents with FastAPI"
    trailing = _out(bullets=["Built LangGraph agents with Python", "Served agents with FastAPI"])
    trailing.resume.blocks[0].body = "Ran Kafka clusters\n"                       # trailing blank line
    assert _strip_unsupported_bullets(_gate_persona(), trailing.resume) == ["Ran Kafka clusters"]
    assert trailing.resume.blocks[0].body is None                                  # not a whitespace-only "\n"
    short = _out(bullets=["Built LangGraph agents with Python"])
    short.resume.blocks[0].body = "Ran Kafka clusters"                          # only 1 line would remain
    assert _strip_unsupported_bullets(_gate_persona(), short.resume) == []
    assert short.resume.blocks[0].body == "Ran Kafka clusters" and _fails(_gate_persona(), short)


def test_core_stack_strip_runs_first_and_the_summary_strip_composes_with_it():
    # tailor_with_critic order: _strip_unsupported_skills (Skills block + 'Core stack:' lines, with `lacks`) runs
    # before _strip_unsupported_summary, so the summary strip only sees what the skills strip left behind.
    from hunt.apply.orchestrator import _strip_unsupported_skills, _strip_unsupported_summary
    out = _out(summary="Python engineer. Core stack: Python, Kafka, LangGraph. "
                       "Proven track record in agent systems, observability, and FastAPI.")
    assert _strip_unsupported_skills(_gate_persona(), out.resume) == ["Kafka"]
    assert _strip_unsupported_summary(_gate_persona(), out.resume) == ["observability"]
    assert out.resume.summary == ("Python engineer. Core stack: Python, LangGraph. "
                                  "Proven track record in agent systems and FastAPI.")
    assert _fails(_gate_persona(), out) == []


@pytest.mark.asyncio
async def test_tailor_flow_strips_unsupported_summary_skill_before_the_gate(monkeypatch):
    from hunt.apply.models import CriticVerdict
    out = _out(summary=_OBS_SUMMARY)
    ok = CriticVerdict(verdict="pass", score=.9, issues=[])
    tailor, critic, stored = await _run_flow(monkeypatch, _gate_persona(), [out], [ok], "Python LangGraph role")
    assert tailor.await_count == 1 and critic.await_count == 1
    assert stored["validation_issues"] == []
    assert stored["resume"].summary == "Proven track record in scalable agent systems and retrieval-augmented generation."
    assert stored["critic_verdict"].verdict == "pass"
