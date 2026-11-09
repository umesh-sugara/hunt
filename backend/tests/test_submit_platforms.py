"""Platform submitter tests.

We don't launch a real browser here. Each test mocks `Page` (and `query_selector`
return values) to verify the shared flow's branching:
  - happy path → SubmitResult.status == SUBMITTED
  - captcha early-exit → status == CAPTCHA
  - confirmation failure → status == FAILED
  - timeout → status == FAILED with timeout error

Real-DOM selector tuning is verified later via live smoke (Phase E).
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.models import CriticVerdict, ResumeBlock, TailoredArtifact, TailoredResume
from hunt.jobs.models import Job
from hunt.submit.models import SubmitStatus
from hunt.submit.platforms.foundit import FounditSubmitter
from hunt.submit.platforms.indeed import IndeedSubmitter
from hunt.submit.platforms.linkedin import LinkedInEasyApplySubmitter
from hunt.submit.platforms.naukri import NaukriSubmitter
from hunt.submit.platforms.wellfound import WellfoundSubmitter


ALL_SUBMITTERS = [
    (NaukriSubmitter, "naukri"),
    (IndeedSubmitter, "indeed"),
    (WellfoundSubmitter, "wellfound"),
    (FounditSubmitter, "foundit"),
    (LinkedInEasyApplySubmitter, "linkedin_easy_apply"),
]


def _job() -> Job:
    # model_construct bypasses Beanie's __init__ collection-getter — these are
    # pure unit tests, no DB involvement, no lifespan needed.
    return Job.model_construct(
        user_id="u1",
        source="naukri",
        external_id="x1",
        title="GenAI Engineer",
        company="Test Co",
        url="https://example.test/jobs/1",
        description="Need Python + RAG.",
        location=None,
        remote=False,
        posted_at=None,
        salary_min=None,
        salary_max=None,
        legitimacy_score=0.95,
        legitimacy_reasons=[],
        match_score=0.85,
        rank_score=0.9,
        status="shortlisted",
    )


def _artifact() -> TailoredArtifact:
    resume = TailoredResume(
        full_name="Umesh",
        headline="AI Engineer",
        summary="...",
        blocks=[ResumeBlock(heading="Skills", bullets=["Python"])],
    )
    return TailoredArtifact.model_construct(
        user_id="u1",
        job_id="job1",
        tailored_artifact_id=None,
        resume=resume,
        cover_letter="...",
        critic_verdict=CriticVerdict(verdict="pass", score=0.92, issues=[]),
        revision_count=0,
        pdf_path=None,
    )


def _mock_page(
    *,
    captcha_present: bool = False,
    success: bool = True,
    questions: list[str] | None = None,
) -> MagicMock:
    """Build a MagicMock that simulates the Playwright Page contract used by the flow."""
    page = MagicMock()
    page.url = "https://example.test/jobs/1/applied"
    page.goto = AsyncMock()
    page.click = AsyncMock()
    page.set_input_files = AsyncMock()
    page.wait_for_selector = AsyncMock()
    page.screenshot = AsyncMock()
    page.evaluate = AsyncMock(return_value=True)
    page.keyboard = MagicMock()
    page.keyboard.type = AsyncMock()

    captcha_el = MagicMock() if captcha_present else None
    success_el = MagicMock() if success else None
    if success_el is not None:
        success_el.is_visible = AsyncMock(return_value=True)
    question_els: list[MagicMock] = []
    if questions:
        for q in questions:
            el = MagicMock()
            el.inner_text = AsyncMock(return_value=q)
            el.click = AsyncMock()
            el.fill = AsyncMock()
            el.evaluate = AsyncMock(return_value={"tag":"input","type":"text","labels":[q],"labelled":[],"aria":None})
            question_els.append(el)

    async def _query_selector(selector: str):
        if "captcha" in selector.lower():
            return captcha_el
        if "file" in selector.lower() or "submit" in selector.lower():
            element = MagicMock()
            element.is_enabled = AsyncMock(return_value=True)
            element.evaluate = AsyncMock(side_effect=[True, {"count":1,"name":"None.pdf"}])
            return element
        if "success" in selector.lower() or "applied" in selector.lower() or "sent" in selector.lower():
            return success_el
        return None

    async def _query_selector_all(selector: str):
        if "question" in selector.lower() or "label" in selector.lower():
            return question_els
        if "answer" in selector.lower() or "input" in selector.lower():
            return question_els  # 1:1 pairing for the default _fill_answers
        return []

    page.query_selector = AsyncMock(side_effect=_query_selector)
    page.query_selector_all = AsyncMock(side_effect=_query_selector_all)
    return page


@pytest.fixture(autouse=True)
def _zero_humanlike_delay(monkeypatch):
    """Skip the humanlike sleep so tests stay fast."""
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.human_delay",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "hunt.submit.playwright_session._HUMAN_DELAY_RANGE",
        (0.0, 0.0),
    )


@pytest.fixture(autouse=True)
def _resume_upload_file(tmp_path, monkeypatch):
    """Keep platform tests from depending on a profile-saved resume fallback."""
    monkeypatch.chdir(tmp_path)
    resume_path = Path("data/resumes/u1/None.pdf")
    resume_path.parent.mkdir(parents=True, exist_ok=True)
    resume_path.write_bytes(b"%PDF test tailored resume")


@pytest.fixture
def auto_submit_mode(monkeypatch):
    """Force AUTO_SUBMIT mode for tests that exercise the click-submit path."""
    monkeypatch.setenv("SUBMIT_MODE", "auto_submit")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.fixture
def form_fill_mode(monkeypatch):
    """Force FORM_FILL_ONLY mode (default but explicit for test clarity)."""
    monkeypatch.setenv("SUBMIT_MODE", "form_fill_only")
    monkeypatch.setenv("SUBMIT_HANDOFF_SECONDS", "0")
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.mark.parametrize("submitter_cls,name", ALL_SUBMITTERS)
def test_each_submitter_has_required_selectors(submitter_cls, name):
    sel = submitter_cls.selectors
    assert sel.apply_button
    assert sel.submit_button
    assert sel.confirmation_success
    assert sel.confirmation_failure
    assert submitter_cls.platform_name == name


@pytest.mark.parametrize("submitter_cls,_", ALL_SUBMITTERS)
@pytest.mark.asyncio
async def test_form_fill_mode_returns_ready_for_submit(submitter_cls, _, form_fill_mode, monkeypatch):
    """Default mode — form filled, banner injected, NO submit click, status=READY_FOR_SUBMIT."""
    page = _mock_page(success=True)
    sub = submitter_cls()
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.READY_FOR_SUBMIT
    assert result.platform == submitter_cls.platform_name
    # evaluate() called to inject highlight banner
    assert page.evaluate.called


@pytest.mark.parametrize("submitter_cls,_", ALL_SUBMITTERS)
@pytest.mark.asyncio
async def test_auto_submit_mode_returns_submitted(submitter_cls, _, auto_submit_mode, monkeypatch):
    """Opt-in AUTO_SUBMIT mode — actually clicks submit, status=SUBMITTED on success."""
    page = _mock_page(success=True)
    sub = submitter_cls()
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.SUBMITTED
    assert result.platform == submitter_cls.platform_name
    assert result.confirmation_url


@pytest.mark.asyncio
async def test_naukri_captcha_returns_early():
    page = _mock_page(captcha_present=True)
    sub = NaukriSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.CAPTCHA
    assert result.error == "captcha_detected"


@pytest.mark.asyncio
async def test_failure_outcome_returns_failed(auto_submit_mode):
    """Confirmation-failure is only meaningful in AUTO_SUBMIT mode."""
    page = _mock_page(success=False)
    sub = WellfoundSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED
    assert "confirmation_failure" in (result.error or "")


@pytest.mark.asyncio
async def test_unexpected_exception_is_captured():
    page = _mock_page()
    page.goto = AsyncMock(side_effect=RuntimeError("network down"))
    sub = WellfoundSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED
    assert "RuntimeError" in (result.error or "")
    assert "network down" in (result.error or "")


@pytest.mark.asyncio
async def test_missing_tailored_resume_fails_before_upload(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("data/resumes/u1/None.pdf").unlink()
    page = _mock_page(success=True)
    sub = LinkedInEasyApplySubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED
    assert "tailored_resume_missing" in (result.error or "")
    page.set_input_files.assert_not_called()


@pytest.mark.asyncio
async def test_screening_questions_are_answered(form_fill_mode, monkeypatch, tmp_path):
    """Screening QA runs in both modes; verify in FORM_FILL_ONLY (the default)."""
    page = _mock_page(success=True, questions=["Years of Python?", "Notice period?"])

    fake_answers = {"Years of Python?": "4 years.", "Notice period?": "30 days."}

    async def fake_answer(**_kw):
        return fake_answers

    monkeypatch.setattr("hunt.submit.platforms._shared.answer_questions", fake_answer)
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )

    sub = NaukriSubmitter()
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.READY_FOR_SUBMIT
    assert result.screening_answers == fake_answers


@pytest.mark.asyncio
@pytest.mark.parametrize("blank", [None, ""])
async def test_single_page_flow_never_types_an_unanswered_screening_question(form_fill_mode, monkeypatch, blank):
    """answer_questions maps a question it could not answer to None: the single-page flow must stop, like the wizard."""
    page = _mock_page(success=True, questions=["Years of Python?", "Notice period?"])

    async def fake_answer(**_kw):
        return {"Years of Python?": "4 years.", "Notice period?": blank}

    monkeypatch.setattr("hunt.submit.platforms._shared.answer_questions", fake_answer)
    monkeypatch.setattr(
        "hunt.submit.platforms._shared.PersonaRepo",
        MagicMock(return_value=MagicMock(fetch=lambda: MagicMock())),
    )
    result = await NaukriSubmitter().submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert result.status == SubmitStatus.FAILED and result.error == "screening_answer_requires_review"
    page.keyboard.type.assert_not_called()          # not even the answered question is typed into a form that cannot be completed


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome,expected", [("success", SubmitStatus.SUBMITTED), ("failure", SubmitStatus.FAILED), ("timeout", SubmitStatus.READY_FOR_SUBMIT)])
async def test_human_handoff_waits_without_submit_click(form_fill_mode, monkeypatch, outcome, expected):
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    monkeypatch.setenv("SUBMIT_HANDOFF_SECONDS", "5")
    get_settings.cache_clear()
    page = _mock_page()
    sub = NaukriSubmitter()
    timeline = []
    async def emit(**kwargs):
        timeline.append("ready")
        assert kwargs["payload"]["handoff_seconds"] == 5
    async def wait(*args, **kwargs):
        timeline.append("wait")
        assert kwargs["timeout_ms"] == 5000
        return outcome
    monkeypatch.setattr(event_bus, "emit", emit)
    monkeypatch.setattr(sub, "_wait_for_outcome", wait)
    result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
    assert timeline == ["ready", "wait"]
    assert result.status == expected
    assert result.error == ("handoff_timeout" if outcome == "timeout" else "human_submission_failed" if outcome == "failure" else None)
    assert all(call.args[0] != sub.selectors.submit_button for call in page.click.call_args_list)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome,expected", [("success", SubmitStatus.SUBMITTED), ("failure", SubmitStatus.FAILED), ("timeout", SubmitStatus.READY_FOR_SUBMIT)])
async def test_human_handoff_real_local_browser(form_fill_mode, monkeypatch, outcome, expected):
    """Local fixture: visible form persists until independent test actor clicks."""
    import asyncio
    from dataclasses import replace
    from playwright.async_api import async_playwright
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    monkeypatch.setenv("SUBMIT_HANDOFF_SECONDS", "5")
    get_settings.cache_clear()
    monkeypatch.setattr(event_bus, "emit", AsyncMock())
    sub = NaukriSubmitter()
    sub.selectors = replace(sub.selectors, apply_button="#apply", resume_upload_input=None,
                            screening_question_text=None, screening_answer_input=None,
                            captcha_marker=None, submit_button="#submit",
                            confirmation_success="#hidden-success, #success", confirmation_failure="#failure")
    html = """<div id="hidden-success" hidden>Stale success template</div><button id="apply" onclick="document.querySelector('#submit').hidden=false">Apply</button>
    <button id="submit" hidden onclick="document.querySelector('#success').hidden=false">Submit</button>
    <div id="success" hidden>Application received</div><div id="failure" hidden>Error</div>"""
    if outcome == "failure":
        html = html.replace("document.querySelector('#success').hidden=false", "document.querySelector('#failure').hidden=false")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.route("https://example.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))
            task = asyncio.create_task(sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page))
            try:
                await page.wait_for_selector("#submit", state="visible")
                await asyncio.sleep(0.05)
                assert not task.done() and not page.is_closed()
                assert not await page.locator("#success").is_visible()
                if outcome != "timeout":
                    await page.click("#submit")  # independent actor, never the submitter
                result = await task
                assert result.status == expected
                if outcome == "timeout":
                    assert result.error == "handoff_timeout"
                    assert not await page.locator("#success").is_visible()
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_hidden_success_does_not_override_visible_failure():
    sub = NaukriSubmitter()
    page = _mock_page(success=True)
    hidden_success = MagicMock()
    hidden_success.is_visible = AsyncMock(return_value=False)
    page.query_selector = AsyncMock(return_value=hidden_success)
    assert await sub._wait_for_outcome(page) == "failure"


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario,expected_error", [
    ("normal", None), ("missing_upload", "wizard_resume_upload_missing"),
    ("stuck", "wizard_step_limit"), ("captcha", "captcha_detected"),
    ("required_unknown", "required_fields_need_review"),
    ("hidden_upload", "wizard_resume_upload_missing"),
    ("disabled_next", "wizard_navigation_missing"),
    ("missing_next", "wizard_navigation_missing"),
])
async def test_real_multistep_wizard(form_fill_mode, scenario, expected_error):
    from dataclasses import replace
    from playwright.async_api import async_playwright
    sub = NaukriSubmitter()
    sub.selectors = replace(sub.selectors, apply_button="#apply", next_button="#next, #review",
        resume_upload_input="#resume", screening_question_text=None, screening_answer_input=None,
        submit_button="#submit", confirmation_success="#success", confirmation_failure="#error", captcha_marker="#captcha")
    html = """<button id="apply" onclick="document.querySelector('#contact').hidden=false">Apply</button>
    <section id="contact" hidden><input required value="known contact"><button id="next"
      onclick="document.querySelector('#contact').hidden=true;document.querySelector('#upload').hidden=false">Next</button></section>
    <section id="upload" hidden><input id="resume" type="file" required><button id="review"
      onclick="document.querySelector('#upload').hidden=true;document.querySelector('#final').hidden=false">Review</button></section>
    <section id="final" hidden><button id="submit" onclick="document.querySelector('#success').hidden=false">Submit</button></section>
    <div id="success" hidden>Sent</div><div id="error" hidden>Error</div><div id="captcha" hidden>Captcha</div>"""
    if scenario == "missing_upload":
        html = html.replace("document.querySelector('#contact').hidden=false", "document.querySelector('#final').hidden=false").replace('id="resume"', 'id="unused-resume"')
    if scenario == "hidden_upload":
        html = html.replace("document.querySelector('#contact').hidden=false", "document.querySelector('#final').hidden=false")
    if scenario == "disabled_next":
        html = html.replace('id="next"', 'id="next" disabled')
    if scenario == "missing_next":
        html = html.replace('id="next"', 'id="unused-next"')
    if scenario == "stuck":
        html = html.replace("document.querySelector('#contact').hidden=true;document.querySelector('#upload').hidden=false", "void(0)")
    if scenario == "captcha":
        html = html.replace("document.querySelector('#upload').hidden=false", "document.querySelector('#upload').hidden=false;document.querySelector('#captcha').hidden=false")
    if scenario == "required_unknown":
        html = html.replace('value="known contact"', 'value=""')
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.route("https://example.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))
            result = await sub.submit(user_id="u1", job=_job(), artifact=_artifact(), page=page)
            assert result.error == expected_error
            assert not await page.locator("#success").is_visible()
            if scenario == "normal":
                assert result.status == SubmitStatus.READY_FOR_SUBMIT
                assert await page.locator("#submit").is_visible()
                assert await page.locator("#resume").evaluate("el => el.files.length") == 1
            elif scenario == "captcha":
                assert result.status == SubmitStatus.CAPTCHA
            else:
                assert result.status == SubmitStatus.FAILED
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_real_screening_control_association_and_dropdown(form_fill_mode):
    from dataclasses import replace
    from playwright.async_api import async_playwright
    sub = NaukriSubmitter()
    sub.selectors = replace(sub.selectors, screening_answer_input="input, select")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content("""<label for="a">Authorized?</label><label for="b">Name?</label>
                <input id="b" value="old"><select id="a"><option>Yes</option><option>No</option></select>""")
            await sub._fill_answers(page, {"Authorized?":"No", "Name?":"Umesh"})
            assert await page.locator("#b").input_value() == "Umesh"
            assert await page.locator("#a").input_value() == "No"
            await sub._fill_answers(page, {"Authorized?":"Yes", "Name?":"Umesh"})
            assert await page.locator("#b").input_value() == "Umesh"
            assert await page.locator("#a").input_value() == "Yes"
            await page.set_content('<input type="radio" aria-label="Authorized?">')
            with pytest.raises(ValueError, match="control_requires_review"):
                await sub._fill_answers(page, {"Authorized?":"No"})
        finally:
            await browser.close()


@pytest.mark.parametrize('url,expected',[
 ('https://jobs.lever.co/acme/role','lever'),
 ('https://jobs.eu.lever.co/acme/role','lever'),
 ('https://job-boards.greenhouse.io/acme/jobs/42','greenhouse'),
 ('https://jobs.ashbyhq.com/acme/role','ashby'),
 ('https://fixture.wd5.myworkdayjobs.com/Careers/job/Bengaluru/AI_JR12345','workday'),
 ('https://jobs.lever.co.evil.test/acme/role',None),
 ('https://user@jobs.lever.co/acme/role',None),
 ('https://jobs.lever.co:443/acme/role',None),
 ('http://jobs.lever.co/acme/role',None),
])
def test_hosted_ats_destination_without_db(url,expected):
    from hunt.submit.platforms import hosted_ats_platform
    from hunt.submit.orchestrator import resolve_submit_platform
    assert hosted_ats_platform(url)==expected
    assert resolve_submit_platform('remotive',url)==expected
    assert resolve_submit_platform('ashby','https://jobs.lever.co/acme/role') is None
    assert resolve_submit_platform('lever','https://evil.test/role') is None
    assert resolve_submit_platform('lever','https://fixture.wd5.myworkdayjobs.com/Careers/job/Bengaluru/AI_JR12345') is None
    assert resolve_submit_platform('workday','https://jobs.lever.co/acme/role') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('provider',['greenhouse','lever','ashby'])
@pytest.mark.parametrize('scenario',['human_success','native_success','timeout','required_phone','prefilled','readonly','wrong_posting','otp','disabled','aria_required','field_redirect','stale_success','ashby_div','lever_button_success','lever_button_timeout','lever_button_disabled','lever_button_synthetic','lever_button_retained','native_context_once','native_context_always','native_context_unrelated'])
async def test_hosted_ats_real_local_browser_without_db(monkeypatch,tmp_path,provider,scenario):
    import asyncio
    if scenario.startswith('lever_button') and provider!='lever':pytest.skip('Lever visible button layout')
    if scenario=='ashby_div' and provider!='ashby':pytest.skip('Ashby div application layout')
    from types import SimpleNamespace
    from playwright.async_api import async_playwright
    from hunt.submit import platforms
    from hunt.auth.models import User
    from hunt.persona.repo import PersonaRepo
    from hunt.apply import pdf as pdf_module
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    classes={'greenhouse':platforms.GreenhouseSubmitter,'lever':platforms.LeverSubmitter,'ashby':platforms.AshbySubmitter}
    urls={'greenhouse':'https://job-boards.greenhouse.io/acme/jobs/42','lever':'https://jobs.lever.co/acme/role','ashby':'https://jobs.ashbyhq.com/acme/role'}
    markers={'greenhouse':'id="application_confirmation"','lever':'class="application-confirmation"','ashby':'data-testid="application-success"'}
    job=_job();job.user_id='owner';job.id='job';job.source=provider;job.url=urls[provider]
    artifact=_artifact();artifact.user_id='owner';artifact.job_id='job';artifact.id='artifact'
    pdf=tmp_path/'artifact.pdf';pdf.write_bytes(b'fixture exact PDF');artifact.pdf_path=str(pdf)
    monkeypatch.setattr(pdf_module,'resume_pdf_path',lambda *args:pdf)
    async def owner_get(identity):
        assert identity=='owner'
        return SimpleNamespace(email='fixture@test.co')
    monkeypatch.setattr(User,'get',owner_get)
    monkeypatch.setattr(PersonaRepo,'fetch',lambda self:SimpleNamespace(full_name='Fixture Applicant'))
    settings=get_settings();monkeypatch.setattr(settings,'submit_mode','auto_submit');monkeypatch.setattr(settings,'submit_handoff_seconds',1)
    monkeypatch.setattr(settings,'applicant_phone','')   # the required_phone scenario is a phone nobody configured
    handoff=asyncio.Event()
    async def emit(**kwargs):handoff.set()
    monkeypatch.setattr(event_bus,'emit',emit)
    monkeypatch.setattr(platforms,'take_confirmation_screenshot',AsyncMock(return_value=tmp_path/'proof.png'))
    extra='<input name="phone" required>' if scenario=='required_phone' else '<input autocomplete="one-time-code">' if scenario=='otp' else ''
    if scenario=='aria_required':extra='<input role="combobox" aria-required="true" name="unknown_question">'
    email='value="other@test.co"'+(' readonly' if scenario=='readonly' else '') if scenario in ('prefilled','readonly') else ''
    disabled=' disabled' if scenario in ('disabled','lever_button_disabled') else ''
    success='<div '+markers[provider]+'>Application received</div>'
    html='<form method="post"><label>Name<input name="name" required oninput="window.nameReadback=this.value"></label><label>Email<input name="email" type="email" required '+email+'></label><input type="file" name="resume" required>'+extra+'<button type="submit"'+disabled+'>Submit</button></form>'
    if scenario.startswith('lever_button'):
        html=html.replace('<button type="submit"'+disabled+'>Submit</button>', '<button type="submit" id="hcaptchaSubmitBtn" style="display:none"></button><button type="button" id="btn-submit"'+disabled+'><span>Submit application</span></button>')
        remove='' if scenario=='lever_button_retained' else 'document.querySelector("form").remove();'
        html+='<script>document.querySelector("#btn-submit").onclick=()=>{'+remove+'document.body.insertAdjacentHTML("beforeend",'+repr(success)+');};</script>'
    if scenario=='field_redirect':html=html.replace('window.nameReadback=this.value',"window.nameReadback=this.value;history.replaceState({},'',location.pathname.replace('acme','other'))")
    if scenario=='ashby_div':
        html=html.replace('<form method="post">','<div id="form" role="tabpanel">').replace('</form>','</div>').replace('name="resume"','id="_systemfield_resume"')
        # real Ashby: the submit button has no type attribute and reads "Submit Application"
        html=html.replace('<button type="submit"'+disabled+'>Submit</button>','<button class="_button_zyh3g_28"'+disabled+'>Submit Application</button>')
        html+='<script>document.querySelector("button").onclick=()=>{document.querySelector("#form").remove();document.body.insertAdjacentHTML("beforeend",'+repr(success)+');};</script>'
    elif scenario not in ('native_success','native_context_once','native_context_always','native_context_unrelated'):html+='<script>document.querySelector("form").onsubmit=e=>{e.preventDefault();document.querySelector("form").remove();document.body.insertAdjacentHTML("beforeend",'+repr(success)+');};</script>'
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        try:
            page=await browser.new_page()
            if scenario=='wrong_posting':
                original_goto=page.goto
                async def redirected_goto(url,**kwargs):
                    return await original_goto(url.replace('acme','other'),**kwargs)
                monkeypatch.setattr(page,'goto',redirected_goto)
            async def respond(route):
                await route.fulfill(body=success if route.request.method=='POST' else html,content_type='text/html')
            if scenario.startswith('native_context'):
                from playwright.async_api import Error
                original_locator = page.locator
                injected = 0
                def polling_locator(selector, *args, **kwargs):
                    locator = original_locator(selector, *args, **kwargs)
                    if selector == classes[provider].success_selector:
                        original_evaluate = locator.evaluate_all
                        async def evaluate_with_navigation_error(*args, **kwargs):
                            nonlocal injected
                            if injected == 0 or scenario == 'native_context_always':
                                injected += 1
                                raise Error('Unrelated browser failure' if scenario == 'native_context_unrelated' else 'Execution context was destroyed, most likely because of a navigation')
                            return await original_evaluate(*args, **kwargs)
                        locator.evaluate_all = evaluate_with_navigation_error
                    return locator
                monkeypatch.setattr(page, 'locator', polling_locator)
            await page.route('**/*',respond)
            task=asyncio.create_task(classes[provider]().submit(user_id='owner',job=job,artifact=artifact,page=page))
            try:
                if scenario in ('readonly','wrong_posting','otp','field_redirect','native_context_unrelated'):
                    result=await asyncio.wait_for(task,10)
                    assert result.status==(SubmitStatus.CAPTCHA if scenario=='otp' else SubmitStatus.FAILED)
                    if scenario in ('wrong_posting','field_redirect'):assert result.error=='ats_redirect_unsupported'
                    if scenario == 'native_context_unrelated':
                        assert result.error == 'ats_browser_error:Error'
                        assert result.submission_certainty == 'unknown'
                    else:
                        assert not await page.locator('input[type="file"]').evaluate_all('els => els.some(el => el.files.length)')
                else:
                    await asyncio.wait_for(handoff.wait(),10)
                    assert not task.done()  # AUTO mode still waits for the separate human actor.
                    assert await page.locator('input[name="email"]').input_value()=='fixture@test.co'
                    assert await page.evaluate('window.nameReadback')=='Fixture Applicant'
                    assert await page.locator('input[type="file"]').evaluate('el => el.files[0].name')==pdf.name
                    if scenario in ('human_success','native_success','native_context_once','native_context_always'):await page.click('button[type="submit"]')
                    if scenario=='ashby_div':await page.click('button:has-text("Submit Application")')
                    if scenario in ('lever_button_success','lever_button_retained'):await page.click('#btn-submit span')
                    if scenario=='lever_button_synthetic':await page.evaluate('document.querySelector("#btn-submit").click()')
                    if scenario=='stale_success':
                        await page.evaluate('(markup) => {document.querySelector("form").remove();document.body.insertAdjacentHTML("beforeend",markup)}',success)
                    result=await asyncio.wait_for(task,3)
                    expected=SubmitStatus.SUBMITTED if scenario in ('human_success','native_success','ashby_div','lever_button_success','native_context_once') else SubmitStatus.FAILED if scenario in ('required_phone','disabled','aria_required','lever_button_disabled') else SubmitStatus.READY_FOR_SUBMIT
                    assert result.status==expected, (result.error, result.confirmation_url)
                    if expected!=SubmitStatus.SUBMITTED:assert result.submission_certainty=='unknown'
            finally:
                if not task.done():task.cancel();await asyncio.gather(task,return_exceptions=True)
        finally:await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('provider',['greenhouse','lever','ashby','workday'])
async def test_hosted_ats_anonymous_session_real_local_browser_without_db(monkeypatch,provider):
    from hunt.submit import playwright_session as sessions
    def forbidden(*args):raise AssertionError('hosted ATS must not load portal cookies')
    monkeypatch.setattr(sessions,'assert_cookies_fresh',forbidden)
    async with sessions.PlaywrightSession('owner',provider,headless=True) as page:
        assert await page.context.cookies()==[]
        await page.set_content('<form><input name="email"></form>')
        assert await page.locator('input').count()==1
    with pytest.raises(AssertionError):
        async with sessions.PlaywrightSession('owner','linkedin_easy_apply',headless=True):pass


@pytest.mark.parametrize('url,valid', [
    ('https://fixture.wd5.myworkdayjobs.com/Careers/job/Bengaluru/AI_JR12345', True),
    ('https://fixture.wd5.myworkdayjobs.com/en-US/Careers/job/Bengaluru/AI_JR12345/apply', True),
    ('https://fixture.wd5.myworkdayjobs.com.evil.test/Careers/job/AI_JR12345', False),
    ('https://user@fixture.wd5.myworkdayjobs.com/Careers/job/AI_JR12345', False),
    ('http://fixture.wd5.myworkdayjobs.com/Careers/job/AI_JR12345', False),
])
def test_workday_destination_contract_without_db(url, valid):
    from hunt.submit.platforms import WorkdaySubmitter
    identity = WorkdaySubmitter().posting_identity(url)
    assert bool(identity) is valid
    if valid:
        plain = WorkdaySubmitter().posting_identity('https://fixture.wd5.myworkdayjobs.com/Careers/job/Bengaluru/AI_JR12345')
        assert identity == plain  # localization/apply suffix cannot change posting identity


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', [
    'success', 'auth_timeout', 'missing_facts', 'stuck', 'tenant_drift',
    'site_drift', 'requisition_drift', 'synthetic_submit', 'stale_success',
    'extra_history', 'readonly_identity', 'validation_error', 'auth_failure',
    'native_success', 'wrong_owner', 'wrong_artifact', 'noncanonical_pdf',
    'optional_question', 'optional_disclosure',
    'native_context_once', 'native_context_other',
    'unknown_end_date',
])
async def test_workday_six_step_local_browser_without_db(monkeypatch, tmp_path, scenario):
    """Contract fixture, not evidence of live authenticated Workday selectors.

    Observed authentication automation IDs are retained. Post-auth controls are
    explicit synthetic assumptions; never relax safety assertions to fit a DOM.
    """
    import asyncio
    from types import SimpleNamespace
    from playwright.async_api import async_playwright
    from hunt.submit.platforms import WorkdaySubmitter
    from hunt.submit import platforms
    from hunt.auth.models import User
    from hunt.persona.repo import PersonaRepo
    from hunt.persona.models import PersonaIn, ExperienceIn, EducationIn
    from hunt.apply.pdf import resume_pdf_path
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    monkeypatch.chdir(tmp_path)
    pdf = resume_pdf_path('owner', 'job', 'packet')
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b'%PDF-1.4\nEXACT APPROVED WORKDAY PACKET\n%%EOF')
    artifact = SimpleNamespace(id='packet', user_id='owner', job_id='job', pdf_path=str(pdf))
    job = SimpleNamespace(id='job', user_id='owner', external_id='JR12345',
        url='https://fixture.wd5.myworkdayjobs.com/en-US/Careers/job/Bengaluru/AI_JR12345')
    persona = PersonaIn(full_name='Fixture Applicant', experiences=[
        ExperienceIn(title='Engineer', company='First Co', start_date='2020-01', end_date='2022-02'),
        ExperienceIn(title='Senior Engineer', company='Second Co', start_date='2022-03', end_date='2025-06')],
        educations=[EducationIn(degree='BSc', institution='Fixture University', start_year=2016, end_year=2020),
                    EducationIn(degree='MSc', institution='Second University', start_year=2021, end_year=2023)])
    if scenario=='wrong_owner': artifact.user_id='other'
    if scenario=='unknown_end_date': persona.experiences[1].end_date=None
    if scenario=='wrong_artifact': artifact.job_id='other-job'
    if scenario=='noncanonical_pdf':
        wrong=tmp_path/'shared-job.pdf';wrong.write_bytes(pdf.read_bytes());artifact.pdf_path=str(wrong)
    monkeypatch.setattr(User, 'get', AsyncMock(return_value=SimpleNamespace(id='owner', email='fixture@example.test')))
    monkeypatch.setattr(PersonaRepo, 'fetch', lambda self: persona)
    monkeypatch.setattr(get_settings(), 'submit_handoff_seconds', 5)
    monkeypatch.setattr(get_settings(), 'submit_mode', 'auto_submit')
    ready=asyncio.Event()
    async def observe_handoff(**kwargs):
        if 'Review your answers' in kwargs.get('summary',''): ready.set()
    monkeypatch.setattr(event_bus, 'emit', AsyncMock(side_effect=observe_handoff))
    monkeypatch.setattr(platforms, 'take_confirmation_screenshot', AsyncMock(return_value=tmp_path/'proof.png'))
    # Six steps: auth, information, history, questions, disclosures, review.
    html = """<button data-automation-id="applyButton" onclick="document.body.innerHTML='<button data-automation-id=applyManually onclick=auth()>Apply Manually</button>'">Apply</button>
    <script>
    window.audit=[];window.step=0;window.authInputs=[];
    function auth(){document.body.innerHTML='<div data-automation-id=progressBarActiveStep>Create Account / Sign In</div><div data-automation-id=signInContent><form data-automation-id=signInFormo><input data-automation-id=email type=email oninput="window.authInputs.push(event.isTrusted)"><input data-automation-id=password type=password><input data-automation-id=beecatcher name=website><button type=button data-automation-id=signInSubmitButton onclick="window.step=1;render()">Sign In</button></form></div>';}
    function field(id,label,type='text'){return '<label>'+label+'<input data-automation-id="'+id+'" name="'+id+'" type="'+type+'" required></label>';}
    function render(){let names=['Create Account / Sign In','My Information','My Experience','Application Questions','Voluntary Disclosures','Review'];let body='<div data-automation-id=progressBarActiveStep>'+names[window.step]+'</div>';
    if(step===1)body+=field('legalName','Full Name')+field('email','Email','email')+field('phone-number','Phone Number');
    if(step===2){body+='<input data-automation-id=file-upload-input-ref type=file name=resume required>';for(let i=0;i<(window.extraHistory?3:2);i++)body+='<div data-automation-id=workExperience data-index='+i+'>'+field('jobTitle','Job Title')+field('company','Company')+field('startDate','Start Date')+field('endDate','End Date')+'<label>Currently working here<input data-automation-id=currentlyWorking type=checkbox></label></div>';for(let i=0;i<2;i++)body+='<div data-automation-id=education data-index='+i+'>'+field('school','School')+field('degree','Degree')+field('startYear','Start Year')+field('endYear','End Year')+'</div>';}
    if(step===3)body+=field('unknownRequiredQuestion','Are you willing to relocate?').replace(window.optionalQuestion?' required':'__never__','');
    if(step===4)body+='<label>Voluntary gender disclosure<select data-automation-id=gender required><option value="">Choose</option><option value=decline>Decline to answer</option></select></label>'.replace(window.optionalDisclosure?' required':'__never__','');
    if(step<5)body+='<button data-automation-id=bottom-navigation-next-button onclick=next()>Save and Continue</button>';
    else body+='<button data-automation-id=bottom-navigation-next-button onclick=finish(event)>Submit</button>';
    document.body.innerHTML=body;}
    async function next(){let controls=[...document.querySelectorAll('input,select')];if(controls.some(e=>e.required&&!e.value))return;let file=controls.find(e=>e.type==='file');if(file?.files.length)window.uploadedBytes=[...new Uint8Array(await file.files[0].arrayBuffer())];window.audit.push({step,values:controls.map(e=>({id:e.dataset.automationId,value:e.value,files:e.files?.length||0}))});if(window.stuck&&step===2)return;step++;render();}
    function finish(e){window.finalTrusted=e.isTrusted;document.body.innerHTML='<div data-automation-id=applicationConfirmation>Application Submitted</div>';}
    </script>"""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            async def route(request):
                await request.fulfill(body=html, content_type='text/html')
            await page.route('**/*', route)  # every request intercepted; no real ATS traffic
            sub=WorkdaySubmitter()
            injected=[]
            if scenario.startswith('native_context'):
                original_locator=page.locator
                def locator_with_context_error(selector,*args,**kwargs):
                    locator=original_locator(selector,*args,**kwargs)
                    if selector==sub._success:
                        original_count=locator.count
                        async def count_with_context_error():
                            if page.url.endswith('/submitted') and not injected:
                                from playwright.async_api import Error
                                injected.append(True)
                                raise Error('Execution context was destroyed, most likely because of a navigation' if scenario=='native_context_once' else 'Unrelated browser failure')
                            return await original_count()
                        locator.count=count_with_context_error
                    return locator
                monkeypatch.setattr(page,'locator',locator_with_context_error)
            task = asyncio.create_task(sub.submit(user_id='owner', job=job, artifact=artifact, page=page))
            try:
                if scenario in ('wrong_owner','wrong_artifact','noncanonical_pdf'):
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED
                    assert await page.locator('input[type=file]').evaluate_all('els=>els.every(e=>e.files.length===0)')
                    return
                await page.wait_for_selector('[data-automation-id=signInContent]', timeout=3000)
                assert await page.locator('[data-automation-id=email]').input_value() == ''
                assert await page.locator('[data-automation-id=password]').input_value() == ''
                assert await page.locator('[data-automation-id=beecatcher]').input_value() == ''
                if scenario == 'auth_timeout':
                    result = await asyncio.wait_for(task, 8)
                    assert result.status == SubmitStatus.FAILED
                    assert await page.evaluate('window.authInputs') == []
                    return
                await page.locator('[data-automation-id=email]').fill('human-login@example.test')
                await page.locator('[data-automation-id=password]').fill('synthetic-human-password')
                if scenario=='auth_failure':
                    await page.evaluate('document.querySelector("[data-automation-id=signInSubmitButton]").onclick=()=>document.querySelector("[data-automation-id=signInContent]").insertAdjacentHTML("beforeend","<div role=alert>Incorrect credentials</div>")')
                    await page.locator('[data-automation-id=signInSubmitButton]').click()
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED
                    assert await page.locator('[data-automation-id=password]').input_value()=='synthetic-human-password'
                    return
                if scenario=='extra_history': await page.evaluate('window.extraHistory=true')
                if scenario=='optional_question': await page.evaluate('window.optionalQuestion=true')
                if scenario=='optional_disclosure': await page.evaluate('window.optionalDisclosure=true')
                await page.locator('[data-automation-id=signInSubmitButton]').click()
                await page.wait_for_selector('[data-automation-id=phone-number]', timeout=3000)
                if scenario=='readonly_identity':
                    await page.locator('[data-automation-id=legalName]').evaluate('el=>{el.value="Wrong Person";el.readOnly=true}')
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED
                    assert await page.locator('[data-automation-id=legalName]').input_value()=='Wrong Person'
                    return
                assert await page.locator('[data-automation-id=phone-number]').input_value() == ''
                assert not task.done()  # unavailable phone cannot be invented
                if scenario == 'missing_facts':
                    result = await asyncio.wait_for(task, 8)
                    assert result.status == SubmitStatus.FAILED
                    return
                await page.locator('[data-automation-id=phone-number]').fill('5550100')
                if scenario=='validation_error':
                    await page.evaluate('document.body.insertAdjacentHTML("beforeend","<div data-automation-id=errorMessage role=alert>Invalid phone number</div>");window.stepBeforeError=window.step')
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED
                    assert await page.evaluate('window.step')==1
                    return
                if scenario.endswith('_drift'):
                    replacement = job.url.replace('fixture.wd5', 'other.wd5') if scenario=='tenant_drift' else job.url.replace('/Careers/', '/OtherSite/') if scenario=='site_drift' else job.url.replace('JR12345', 'JR99999')
                    if scenario=='tenant_drift':
                        await page.goto(replacement)
                    else:
                        await page.evaluate('(url)=>history.replaceState({},"",url)', replacement)
                    result = await asyncio.wait_for(task, 8)
                    assert result.status == SubmitStatus.FAILED
                    assert await page.locator('input[type=file]').evaluate_all('els=>els.every(e=>e.files.length===0)')
                    return
                if scenario == 'stuck': await page.evaluate('window.stuck=true')
                if scenario == 'stuck':
                    result = await asyncio.wait_for(task, 8)
                    assert result.status == SubmitStatus.FAILED
                    return
                if scenario=='extra_history':
                    await page.wait_for_selector('[data-automation-id=workExperience][data-index="2"]',timeout=3000)
                    extra=page.locator('[data-automation-id=workExperience]').nth(2)
                    await asyncio.sleep(.1)
                    assert await extra.locator('input[type=text]').evaluate_all('els=>els.every(e=>e.value==="")')
                    assert await page.locator('[data-automation-id=currentlyWorking]').evaluate_all('els=>els.every(e=>!e.checked)')
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED
                    return
                if scenario=='unknown_end_date':
                    await page.wait_for_selector('[data-automation-id=workExperience]',timeout=3000)
                    await asyncio.sleep(.2)
                    second=page.locator('[data-automation-id=workExperience]').nth(1)
                    assert await second.locator('[data-automation-id=endDate]').input_value()==''
                    assert not await second.locator('[data-automation-id=currentlyWorking]').is_checked()
                    result=await asyncio.wait_for(task,8)
                    assert result.status==SubmitStatus.FAILED and result.submission_certainty=='unknown'
                    return
                await page.wait_for_selector('[data-automation-id=unknownRequiredQuestion]', timeout=3000)
                assert await page.locator('[data-automation-id=unknownRequiredQuestion]').input_value() == ''
                if scenario=='optional_question':
                    await asyncio.sleep(.3)
                    assert await page.evaluate('window.step')==3 and not task.done()
                    await page.locator('[data-automation-id=bottom-navigation-next-button]').click()
                else:
                    await page.locator('[data-automation-id=unknownRequiredQuestion]').fill('Human supplied answer')
                await page.wait_for_selector('[data-automation-id=gender]', timeout=3000)
                assert await page.locator('[data-automation-id=gender]').input_value() == ''
                if scenario=='optional_disclosure':
                    await asyncio.sleep(.3)
                    assert await page.evaluate('window.step')==4 and not task.done()
                    await page.locator('[data-automation-id=bottom-navigation-next-button]').click()
                else:
                    await page.locator('[data-automation-id=gender]').focus()
                    await page.keyboard.press('ArrowDown')
                    await page.keyboard.press('Enter')
                    assert await page.locator('[data-automation-id=gender]').input_value()=='decline'
                await page.wait_for_function('window.step===5', timeout=3000)
                assert not task.done()  # auto mode must not click Workday final Submit
                audit = await page.evaluate('window.audit')
                histories = next(row['values'] for row in audit if row['step']==2)
                assert [v['value'] for v in histories if v['id']=='company'] == ['First Co','Second Co']
                assert [v['value'] for v in histories if v['id']=='jobTitle'] == ['Engineer','Senior Engineer']
                assert [v['value'] for v in histories if v['id']=='startDate'] == ['2020-01','2022-03']
                assert [v['value'] for v in histories if v['id']=='endDate'] == ['2022-02','2025-06']
                assert [v['value'] for v in histories if v['id']=='school'] == ['Fixture University','Second University']
                assert [v['value'] for v in histories if v['id']=='degree'] == ['BSc','MSc']
                assert [v['value'] for v in histories if v['id']=='startYear'] == ['2016','2021']
                assert [v['value'] for v in histories if v['id']=='endYear'] == ['2020','2023']
                assert next(v['files'] for v in histories if v['id']=='file-upload-input-ref') == 1
                assert bytes(await page.evaluate('window.uploadedBytes')) == pdf.read_bytes()
                if scenario=='native_success' or scenario.startswith('native_context'):
                    await page.locator('[data-automation-id=bottom-navigation-next-button]').evaluate('el=>el.onclick=e=>{window.finalTrusted=e.isTrusted;location.href=location.href+"/submitted"}')
                    await page.route('**/submitted',lambda route:route.fulfill(body='<div data-automation-id=applicationConfirmation>Application Submitted</div>',content_type='text/html'))
                    await page.locator('[data-automation-id=bottom-navigation-next-button]').click()
                elif scenario in ('success','optional_question','optional_disclosure'): await page.locator('[data-automation-id=bottom-navigation-next-button]').click()
                elif scenario=='synthetic_submit':
                    await asyncio.wait_for(ready.wait(),3)
                    await page.evaluate('document.querySelector("button").click()')
                else:
                    await asyncio.wait_for(ready.wait(),3)
                    await page.evaluate('document.body.innerHTML="<div data-automation-id=applicationConfirmation>Application Submitted</div>"')
                result = await asyncio.wait_for(task, 8)
                if scenario=='native_context_other':
                    assert injected and result.status==SubmitStatus.FAILED
                    assert result.submission_certainty=='unknown'
                    return
                if scenario=='native_context_once': assert injected
                assert result.status == (SubmitStatus.SUBMITTED if scenario in ('success','native_success','native_context_once','optional_question','optional_disclosure') else SubmitStatus.READY_FOR_SUBMIT), result.error
                assert result.submission_certainty == ('submitted' if scenario in ('success','native_success','native_context_once','optional_question','optional_disclosure') else 'unknown')
                if scenario=='success': assert await page.evaluate('window.finalTrusted') is True
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        finally:
            await browser.close()



@pytest.mark.asyncio
@pytest.mark.parametrize('scenario',['auto_success','auto_question','auto_fixed_quote','auto_phone','auto_unanswerable','flag_off'])
async def test_hosted_ats_auto_submit_real_local_browser_without_db(monkeypatch,tmp_path,scenario):
    """ATS_AUTO_SUBMIT + auto_submit: HUNT presses Submit and answers required free text; unknown facts park."""
    import asyncio
    from types import SimpleNamespace
    from playwright.async_api import async_playwright
    from hunt.submit import platforms, screening_qa
    from hunt.auth.models import User
    from hunt.persona.repo import PersonaRepo
    from hunt.apply import pdf as pdf_module
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    job=_job();job.user_id='owner';job.id='job';job.source='greenhouse';job.url='https://job-boards.greenhouse.io/acme/jobs/42'
    artifact=_artifact();artifact.user_id='owner';artifact.job_id='job';artifact.id='artifact'
    pdf=tmp_path/'artifact.pdf';pdf.write_bytes(b'fixture exact PDF');artifact.pdf_path=str(pdf)
    monkeypatch.setattr(pdf_module,'resume_pdf_path',lambda *args:pdf)
    async def owner_get(identity):return SimpleNamespace(email='fixture@test.co')
    monkeypatch.setattr(User,'get',owner_get)
    monkeypatch.setattr(PersonaRepo,'fetch',lambda self:SimpleNamespace(full_name='Fixture Applicant'))
    settings=get_settings();monkeypatch.setattr(settings,'submit_mode','auto_submit');monkeypatch.setattr(settings,'submit_handoff_seconds',0)
    monkeypatch.setattr(settings,'ats_auto_submit',scenario!='flag_off')
    monkeypatch.setattr(settings,'applicant_phone','')   # no phone configured: a phone question parks
    asked=[]
    async def answer(*,questions,**kwargs):
        asked.extend(questions)
        return {q:('I am not sure' if scenario=='auto_unanswerable' else 'Your eval tooling matches my agent work.') for q in questions}
    monkeypatch.setattr(screening_qa,'answer_questions',answer)
    async def emit(**kwargs):pass
    monkeypatch.setattr(event_bus,'emit',emit)
    monkeypatch.setattr(platforms,'take_confirmation_screenshot',AsyncMock(return_value=tmp_path/'proof.png'))
    extra={'auto_question':'<label>Why Acme? *<textarea name="why" required></textarea></label>',
           'auto_unanswerable':'<label>Why Acme? *<textarea name="why" required></textarea></label>',
           'auto_fixed_quote':'<label>Notice period *<input name="q1" required></label>',
           'auto_phone':'<label>Phone *<input name="phone" required></label>'}.get(scenario,'')
    success='<div id="application_confirmation">Application received</div>'
    html=('<form method="post"><label>Name<input name="name" required></label><label>Email<input name="email" type="email" required></label>'
          '<input type="file" name="resume" required>'+extra+'<button type="submit">Submit</button></form>'
          '<script>document.querySelector("form").onsubmit=e=>{e.preventDefault();const d=new FormData(e.target);window.posted=d.get("why")||d.get("q1");'
          'document.querySelector("form").remove();document.body.insertAdjacentHTML("beforeend",'+repr(success)+');};</script>')
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        try:
            page=await browser.new_page()
            async def respond(route):await route.fulfill(body=html,content_type='text/html')
            await page.route('**/*',respond)
            result=await asyncio.wait_for(platforms.GreenhouseSubmitter().submit(user_id='owner',job=job,artifact=artifact,page=page),15)
            if scenario in ('auto_success','auto_question','auto_fixed_quote'):
                assert result.status==SubmitStatus.SUBMITTED,(result.error,)
                if scenario=='auto_question':assert await page.evaluate('window.posted')=='Your eval tooling matches my agent work.'
                if scenario=='auto_fixed_quote':assert await page.evaluate('window.posted')=='30 days' and asked==[]
            elif scenario=='flag_off':
                assert result.status==SubmitStatus.READY_FOR_SUBMIT and result.error=='ats_handoff_timeout'
                assert await page.locator('form').count()==1          # nobody pressed Submit
            else:
                assert result.status==SubmitStatus.FAILED and result.error=='ats_required_fields_need_review'
                assert await page.locator('form').count()==1          # parked, never submitted
                if scenario=='auto_phone':assert asked==[]            # a phone number is never generated
        finally:await browser.close()



_ASHBY_REQ = 'class="_heading_1 _required_9 ashby-application-form-question-title"'


def _ashby_text(fid, label, kind='text', tag='input'):
    control = (f'<textarea id="{fid}" name="{fid}" required></textarea>' if tag == 'textarea'
               else f'<input id="{fid}" name="{fid}" type="{kind}" required>')
    return f'<div class="ashby-application-form-field-entry"><label {_ASHBY_REQ} for="{fid}">{label}</label>{control}</div>'


def _ashby_radio(fid, label, options):
    radios = ''.join(f'<div><span class="circle"><input type="radio" id="{fid}-{i}" name="{fid}"></span>'
                     f'<label for="{fid}-{i}">{text}</label></div>' for i, text in enumerate(options))
    return f'<fieldset><label {_ASHBY_REQ} for="{fid}">{label}</label>{radios}</fieldset>'


def _ashby_yesno(fid, label):
    return (f'<div class="ashby-application-form-field-entry"><label {_ASHBY_REQ} for="{fid}">{label}</label><div>'
            f'<button aria-pressed="false" data-option="yes">Yes</button><button aria-pressed="false" data-option="no">No</button>'
            f'<input type="checkbox" tabindex="-1" name="{fid}" style="position:absolute;opacity:0"></div></div>')


_ASHBY_SCRIPT = """
document.querySelectorAll('button[data-option]').forEach(b => b.onclick = () => {
  b.parentElement.querySelectorAll('button[data-option]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
  b.parentElement.querySelector('input').checked = b.dataset.option === 'yes';
});
const pressed = id => document.querySelector('input[name="' + id + '"]').parentElement
  .querySelector('button[aria-pressed="true"]')?.dataset.option;
const chosen = name => { const r = document.querySelector('input[name="' + name + '"]:checked');
  return r ? document.querySelector('label[for="' + r.id + '"]').textContent : null; };
[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {
  window.posted = {phone: document.querySelector('#phone').value, li: document.querySelector('#li').value,
    py: chosen('py'), adult: pressed('adult'), auth: pressed('auth'), visa: pressed('visa'),
    office: pressed('office'), why: document.querySelector('#why').value};
  document.querySelector('#form').innerHTML = '<div class="ashby-application-form-success">Thanks for applying</div>';
};
"""


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['india_job', 'foreign_job', 'llm_unknown', 'no_phone', 'link_question',
                                      'consent_box', 'llm_limit'])
async def test_ashby_auto_submit_answers_phone_choices_and_yes_no(monkeypatch, tmp_path, scenario):
    """Ashby forms: phone and LinkedIn come from settings, age/authorisation/sponsorship are fixed facts,
    other choices come from the LLM; anything unknown parks the whole form untouched."""
    import asyncio
    from types import SimpleNamespace
    from playwright.async_api import async_playwright
    from hunt.submit import platforms, screening_qa
    from hunt.auth.models import User
    from hunt.persona.repo import PersonaRepo
    from hunt.apply import pdf as pdf_module
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    job = _job(); job.user_id = 'owner'; job.id = 'job'; job.source = 'ashby'
    job.url = 'https://jobs.ashbyhq.com/acme/0d6b5c1e-1111-2222-3333-444455556666'
    job.location = 'San Francisco, CA' if scenario == 'foreign_job' else 'Bengaluru, India'
    artifact = _artifact(); artifact.user_id = 'owner'; artifact.job_id = 'job'; artifact.id = 'artifact'
    pdf = tmp_path / 'artifact.pdf'; pdf.write_bytes(b'fixture exact PDF'); artifact.pdf_path = str(pdf)
    monkeypatch.setattr(pdf_module, 'resume_pdf_path', lambda *args: pdf)
    async def owner_get(identity): return SimpleNamespace(email='fixture@test.co')
    monkeypatch.setattr(User, 'get', owner_get)
    monkeypatch.setattr(PersonaRepo, 'fetch', lambda self: SimpleNamespace(full_name='Fixture Applicant', location='Delhi, India'))
    settings = get_settings()
    monkeypatch.setattr(settings, 'submit_mode', 'auto_submit'); monkeypatch.setattr(settings, 'submit_handoff_seconds', 0)
    monkeypatch.setattr(settings, 'ats_auto_submit', True)
    monkeypatch.setattr(settings, 'applicant_phone', '' if scenario == 'no_phone' else '+91 9000000000')
    monkeypatch.setattr(settings, 'applicant_linkedin_url', 'https://www.linkedin.com/in/fixture')
    asked_text, asked_choice, facts_seen = [], [], []
    async def answer(*, questions, **kwargs):
        asked_text.extend(questions)
        return {q: 'Your agent platform matches my production RAG work.' for q in questions}
    async def choose(*, questions, candidate_facts, **kwargs):
        if scenario == 'llm_limit':
            from hunt.llm import LLMBridgeTimeout
            raise LLMBridgeTimeout('no session answered')
        asked_choice.extend(q for q, _ in questions); facts_seen.append(candidate_facts)
        return {q: (None if scenario == 'llm_unknown' else opts[1]) for q, opts in questions}
    monkeypatch.setattr(screening_qa, 'answer_questions', answer)
    monkeypatch.setattr(screening_qa, 'choose_options', choose)
    async def emit(**kwargs): pass
    monkeypatch.setattr(event_bus, 'emit', emit)
    monkeypatch.setattr(platforms, 'take_confirmation_screenshot', AsyncMock(return_value=tmp_path / 'proof.png'))
    blocks = [_ashby_text('_systemfield_name', 'Full Name'), _ashby_text('_systemfield_email', 'Email', 'email'),
              '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
              '<input type="file" id="_systemfield_resume" required></div>',
              _ashby_text('phone', 'Phone Number', 'tel'), _ashby_text('li', 'Linkedin Profile&nbsp;'),
              _ashby_radio('py', 'How many years of Python experience do you have?', ['0 - 3 years', '3 - 5 years', '5+ years']),
              _ashby_yesno('adult', 'Are you at least 18 years of age?'),
              _ashby_yesno('auth', 'Are you legally authorized to work in the country in which the job you are applying for is located?'),
              _ashby_yesno('visa', 'Will you now or in the future require employment visa sponsorship?'),
              _ashby_yesno('office', 'Are you able to join us in office 3 days / week?'),
              _ashby_text('why', 'Why are you interested in joining Acme?', tag='textarea')]
    if scenario == 'link_question':
        blocks.append(_ashby_text('blog', 'Share a technical blog you wrote. Include a link.', tag='textarea'))
    if scenario == 'consent_box':
        blocks.append('<div class="ashby-application-form-field-entry"><label><input type="checkbox" name="consent" required>'
                      'I acknowledge the privacy notice</label></div>')
    html = ('<div id="form" role="tabpanel">' + ''.join(blocks) + '<button>Submit Application</button></div>'
            '<script>' + _ASHBY_SCRIPT + '</script>')
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            async def respond(route): await route.fulfill(body=html, content_type='text/html')
            await page.route('**/*', respond)
            if scenario == 'llm_limit':  # a quota/outage must reach the orchestrator, not become FAILED
                from hunt.llm import LLMBridgeTimeout
                with pytest.raises(LLMBridgeTimeout):
                    await asyncio.wait_for(platforms.AshbySubmitter().submit(user_id='owner', job=job, artifact=artifact, page=page), 20)
                return
            result = await asyncio.wait_for(platforms.AshbySubmitter().submit(user_id='owner', job=job, artifact=artifact, page=page), 20)
            if scenario in ('india_job', 'foreign_job', 'consent_box'):
                assert result.status == SubmitStatus.SUBMITTED, (result.error,)
                posted = await page.evaluate('window.posted')
                assert posted['phone'] == '+91 9000000000' and posted['li'] == 'https://www.linkedin.com/in/fixture'
                assert posted['py'] == '3 - 5 years' and posted['office'] == 'no'   # LLM picked option index 1
                assert posted['adult'] == 'yes'
                india = scenario != 'foreign_job'
                assert (posted['auth'], posted['visa']) == (('yes', 'no') if india else ('no', 'yes'))
                assert posted['why'] == 'Your agent platform matches my production RAG work.'
                # Fixed facts never reach the LLM; only the genuinely open choices do.
                assert sorted(asked_choice) == ['Are you able to join us in office 3 days / week?',
                                                'How many years of Python experience do you have?']
                assert 'Indian citizen' in facts_seen[0] and job.location in facts_seen[0]
            else:
                assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
                assert await page.evaluate('window.posted ?? null') is None        # never submitted
                if scenario == 'no_phone':
                    assert await page.locator('#phone').input_value() == ''        # a phone is never generated
                else:  # the phone comes from settings even when another question parks the form
                    assert await page.locator('#phone').input_value() == '+91 9000000000'
                if scenario in ('no_phone', 'link_question'):
                    # an unanswerable phone/link already parks the form: the LLM is not spent on the open question beside it
                    assert asked_text == [] and asked_choice == []
                    assert await page.locator('#why').input_value() == ''
        finally:
            await browser.close()



@pytest.mark.parametrize('location,expected', [
    ('Bengaluru, India', 'india'), ('Remote - India', 'india'), ('Noida', 'india'),
    ('San Francisco, CA', 'abroad'), ('Remote - US', 'abroad'), ('London, UK', 'abroad'), ('Palo Alto, California', None),
    ('Remote', None), ('', None), (None, None), ('Worldwide', None), ('Remote (US or India)', None),
    ('San Francisco; Bengaluru', None), ('Remote - APAC', None)])
def test_job_country_only_when_the_location_is_plain(location, expected):
    from hunt.submit.platforms import _job_country
    assert _job_country(location) == expected


@pytest.mark.parametrize('question,country,expected', [
    ('Are you legally authorized to work in the country in which the job is located?', 'india', 'yes'),
    ('Are you legally authorized to work in the country in which the job is located?', 'abroad', 'no'),
    ('Are you legally authorized to work in the country in which the job is located?', None, 'park'),
    ('Will you now or in the future require visa sponsorship?', 'india', 'no'),
    ('Will you now or in the future require visa sponsorship?', 'abroad', 'yes'),
    # The country the question names wins over the job location.
    ('Are you legally authorized to work in the United States?', 'india', 'no'),
    ('Do you require visa sponsorship to work in the US?', 'india', 'yes'),
    ('Are you authorized to work in India?', 'abroad', 'yes'),
    ('Are you authorized to work in the US without sponsorship?', 'india', 'park'),     # not a template: parks
    ('Are you authorized to work here, and will you require sponsorship?', 'india', 'park'),
    ('Are you a U.S. person under export control regulations?', 'india', 'park'),
    ('What is your citizenship?', 'india', 'park'),
    ('Are you at least 18 years of age?', None, 'yes'),
    ('Are you 18 years of age or older?', None, 'yes'),
    ('Are you under 18 years of age?', None, None),
    ('Do you have 18 years of experience?', None, None),
    ('How many years of Python experience do you have?', 'india', None),
])
def test_yes_no_fact(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question,input_type,expected', [
    ('Phone Number', 'tel', 'PHONE'), ('Phone', 'text', 'PHONE'), ('Mobile number (with country code)', 'text', 'PHONE'),
    ('What is your WhatsApp number?', 'text', ''),
    ('Describe your experience with mobile app development', 'textarea', None),
    ('Do you have experience building iPhone apps?', 'text', None),
    ('Linkedin Profile', 'text', 'LI'), ('LinkedIn URL', 'url', 'LI'), ('Please share your LinkedIn profile link', 'text', 'LI'),
    ('How did you hear about this role? (LinkedIn, referral, other)', 'text', None),
    ('GitHub', 'text', ''), ('Portfolio', 'url', ''), ('Share a blog you wrote. Include a link.', 'textarea', ''),
    ('Why do you want to join us?', 'textarea', None),
])
def test_contact_answer_only_for_contact_fields(question, input_type, expected):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    settings = SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI')
    assert _contact_answer(question, input_type, settings) == expected


@pytest.mark.parametrize('label,ticks', [
    ('I acknowledge the privacy notice', True), ('I agree to the terms of use', True),
    ('I agree that I am legally authorized to work in the United States', False),
    ('I acknowledge that I do not require visa sponsorship', False),
    ('I confirm I have 5+ years of experience and agree to the terms', False),
    ('I am a U.S. citizen', False)])
def test_consent_checkbox_never_ticks_a_factual_claim(label, ticks):
    from hunt.submit.platforms import _CONSENT_QUESTION, _FACT_CLAIM
    assert (bool(_CONSENT_QUESTION.search(label)) and not _FACT_CLAIM.search(label)) is ticks


@pytest.mark.asyncio
async def test_lever_radio_question_title_is_read_from_application_label():
    from playwright.async_api import async_playwright
    from hunt.submit.platforms import _REQUIRED_QUESTIONS_JS
    html = ('<form><ul><li class="application-question"><label><div class="application-label">Are you open to hybrid work?</div>'
            '<ul><li><label><input type="radio" name="cards[0]" value="Yes" required><span>Yes</span></label></li>'
            '<li><label><input type="radio" name="cards[0]" value="No" required><span>No</span></label></li></ul></label></li></ul></form>')
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(html)
            questions = await page.locator('form').evaluate(_REQUIRED_QUESTIONS_JS)
        finally:
            await browser.close()
    assert [(q['kind'], q['question'], q['options']) for q in questions] == [('radio', 'Are you open to hybrid work?', ['Yes', 'No'])]


# Second review (2026-11-08): every work-status answer must fail closed.
@pytest.mark.parametrize('location,expected', [
    ('Jaipur', 'india'), ('Kochi, Kerala', 'india'), ('Thane', 'india'), ('BLR', 'india'),
    # ", IN" / "IN" is Indiana unless an Indian place is named too (third review BLOCK).
    ('Remote, IN', None), ('Indianapolis, IN', None), ('Fishers, IN', None), ('IN', None), ('Lafayette, IN, United States', 'abroad'),
    ('Bengaluru, IN', 'india'), ('Delhi, NY', None),
    ('Multiple locations', None), ('Work from home', None), ('Distributed', None), ('Remote-first', None),
    ('Palo Alto, CA', 'abroad'), ('Zurich, Switzerland', 'abroad'), ('Somewhere Unknown', None)])
def test_job_country_unknown_places_park(location, expected):
    from hunt.submit.platforms import _job_country
    assert _job_country(location) == expected


@pytest.mark.parametrize('question', [
    'Will you require sponsorship?', 'Would you need visa sponsorship?',
    'Are you authorized to work in the country where this role is located?', 'Are you a foreign national?'])
@pytest.mark.parametrize('location', ['Indianapolis, IN', 'Fishers, IN', 'Remote, IN'])
def test_indiana_job_location_never_answers_work_status_as_india(question, location):
    from hunt.submit.platforms import _fixed_option, _job_country, _yes_no_fact
    country = _job_country(location)
    assert country is None
    assert _yes_no_fact(question, country) in ('park', None)
    assert _fixed_option(question, ['Yes', 'No'], country) in ('park', None)


@pytest.mark.parametrize('question', [
    'Can you legally work in the United States?', 'Are you legally allowed to be employed in the United States?',
    'Are you eligible for employment in the US without restriction?', 'Immigration status',
    'Are you subject to export control restrictions?', 'Do you hold an H-1B?', 'What are your work rights?'])
def test_work_status_detector_gaps_park(question):
    from hunt.submit.platforms import _fixed_option, _yes_no_fact
    assert _yes_no_fact(question, 'india') == 'park'
    assert _fixed_option(question, ['Yes', 'No'], 'india') == 'park'


@pytest.mark.parametrize('question', [
    'Citizenship of Iran or Syria', 'Nationality other than Indian', 'Do you hold any other citizenship?',
    'Are you not a citizen of India?'])
def test_nationality_dropdown_parks_for_sanction_negated_or_other_wordings(question):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, ['India', 'Iran', 'Syria'], None) == 'park'
    assert _fixed_option('Nationality', ['India', 'Iran'], None) == 'India'
    assert _fixed_option('Country of citizenship', ['India', 'Iran'], None) == 'India'


@pytest.mark.parametrize('question,country,expected', [
    ('Are you authorized to work in the U.S.?', 'india', 'no'),
    ('Are you authorized to work in the U.S. without sponsorship?', 'india', 'park'),
    ('Are you authorized to work in the U.S.A.?', 'india', 'no'),
    ('Are you authorized to work in Italy?', 'india', 'no'),
    ('Do you have the right to work in Brazil?', 'india', 'no'),
    ('Do you have the right to work in Narnia?', 'india', 'park'),
    ('Will you require sponsorship to work in Mexico?', 'india', 'yes'),
    ('Will you require sponsorship to work in Atlantis?', 'india', 'park'),
    ('Are you authorized to work in the country in which you currently reside?', 'abroad', 'park'),   # not an enumerated place
    ('Do you not require sponsorship?', 'india', 'park'),
    # a lead-in question beside it (round 2): the one answer cannot settle both, so it parks
    ('DO YOU WANT TO JOIN US? Are you authorized to work in the country where this role is located?', 'india', 'park'),
])
def test_yes_no_fact_fails_closed(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question,expected', [
    ('Telephone number', 'PHONE'), ('Primary phone', 'PHONE'), ('Mobile / WhatsApp', 'PHONE'),
    ('Telephone (we may call you)', 'PHONE'), ('Best number to reach you on WhatsApp', ''),
    ('Reference LinkedIn profile', ''), ("Hiring manager's LinkedIn URL", ''), ('Do you have a LinkedIn profile?', ''),
    ('LinkedIn profile of your referrer', '')])
def test_contact_answer_second_review(question, expected):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    assert _contact_answer(question, 'text', SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI')) == expected


@pytest.mark.parametrize('label', [
    'I agree to the terms and I reside in the EU', 'I agree and confirm that I have not been terminated for cause',
    'I agree to terms and I am not a government official', 'I consent and I am not currently employed by a competitor',
    'I acknowledge that I am physically able to perform the essential functions'])
def test_consent_checkbox_with_a_second_claim_parks(label):
    from hunt.submit.platforms import _CONSENT_QUESTION, _FACT_CLAIM
    assert _CONSENT_QUESTION.search(label) and _FACT_CLAIM.search(label)


# ---- Live-run defects of 2026-11-08 (Greenhouse hydration/react-select, Ashby legal names/location, Lever glyphs/captcha) ----

async def _run_hosted(monkeypatch, tmp_path, *, provider, url, html, location='Bengaluru, India', persona_location=None,
                      phone='', linkedin='', answers=None, choices=None, route=None, after=None, timeout=40, shot=None):
    """Run the real submitter in AUTO mode against a local HTML page that mimics a hosted ATS form."""
    import asyncio
    from types import SimpleNamespace
    from playwright.async_api import async_playwright
    from hunt.submit import platforms, screening_qa
    from hunt.auth.models import User
    from hunt.persona.repo import PersonaRepo
    from hunt.apply import pdf as pdf_module
    from hunt.config import get_settings
    from hunt.cockpit.bus import event_bus
    classes = {'greenhouse': platforms.GreenhouseSubmitter, 'lever': platforms.LeverSubmitter, 'ashby': platforms.AshbySubmitter}
    job = _job(); job.user_id = 'owner'; job.id = 'job'; job.source = provider; job.url = url; job.location = location
    artifact = _artifact(); artifact.user_id = 'owner'; artifact.job_id = 'job'; artifact.id = 'artifact'
    pdf = tmp_path / 'artifact.pdf'; pdf.write_bytes(b'fixture exact PDF'); artifact.pdf_path = str(pdf)
    monkeypatch.setattr(pdf_module, 'resume_pdf_path', lambda *args: pdf)
    async def owner_get(identity): return SimpleNamespace(email='fixture@test.co')
    monkeypatch.setattr(User, 'get', owner_get)
    persona = SimpleNamespace(full_name='Fixture Applicant', location=persona_location)
    monkeypatch.setattr(PersonaRepo, 'fetch', lambda self: persona)
    settings = get_settings()
    monkeypatch.setattr(settings, 'submit_mode', 'auto_submit'); monkeypatch.setattr(settings, 'submit_handoff_seconds', 0)
    monkeypatch.setattr(settings, 'ats_auto_submit', True)
    monkeypatch.setattr(settings, 'applicant_phone', phone); monkeypatch.setattr(settings, 'applicant_linkedin_url', linkedin)
    asked = {'text': [], 'choice': [], 'events': []}
    async def answer(*, questions, **kwargs):
        asked['text'].extend(questions)
        return {q: (answers or {}).get(q, 'I would bring my agent platform experience.') for q in questions}
    async def choose(*, questions, **kwargs):
        asked['choice'].extend(q for q, _ in questions)
        return {q: (choices or {}).get(q) for q, _ in questions}
    monkeypatch.setattr(screening_qa, 'answer_questions', answer)
    monkeypatch.setattr(screening_qa, 'choose_options', choose)
    async def emit(**kwargs): asked['events'].append(kwargs)
    monkeypatch.setattr(event_bus, 'emit', emit)
    monkeypatch.setattr(platforms, 'take_confirmation_screenshot', shot or AsyncMock(return_value=tmp_path / 'proof.png'))
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            async def respond(route_):
                if route:
                    handled = await route(route_)
                    if handled: return
                await route_.fulfill(body=html, content_type='text/html; charset=utf-8')
            await page.route('**/*', respond)
            result = await asyncio.wait_for(classes[provider]().submit(user_id='owner', job=job, artifact=artifact, page=page), timeout)
            seen = await after(page) if after else None
            return result, seen, asked
        finally:
            await browser.close()


_GH_URL = 'https://job-boards.greenhouse.io/acme/jobs/42'
_GH_OK = ("form.remove();document.body.insertAdjacentHTML('beforeend','<div id=\"application_confirmation\">Thanks</div>');")


def _gh_page(*, extra='', badge=True, hydrate_ms=1200, script='', badge_query='&size=invisible', resume=None, tail_script=''):
    """job-boards.greenhouse.io markup: Remix app, aria-required (no native required), controlled inputs that a late
    hydration resets to empty, and the invisible reCAPTCHA Enterprise badge iframe."""
    iframe = (f'<iframe src="https://www.recaptcha.net/recaptcha/enterprise/anchor?ar=1&k=abc{badge_query}" title="reCAPTCHA" '
              'style="width:256px;height:60px;border:0"></iframe>') if badge else ''
    return ('<script>window.__remixContext={};</script><form id="application-form" method="post" novalidate>'
            '<label for="first_name">First Name<input id="first_name" type="text" aria-required="true"></label>'
            '<label for="last_name">Last Name<input id="last_name" type="text" aria-required="true"></label>'
            '<label for="email">Email<input id="email" type="text" aria-required="true"></label>'
            + extra + (resume or '<label for="resume">Attach<input id="resume" type="file"></label>') +
            '<button type="submit" class="btn--pill">Submit application</button></form>' + iframe +
            '<script>const form=document.querySelector("form");window.posted=null;'
            f'setTimeout(()=>{{form.querySelectorAll("input").forEach(i=>{{i.value="";i["__reactProps$x"]={{}};}});window.hydrated=true;}},{hydrate_ms});'
            'form.addEventListener("submit",e=>{e.preventDefault();if(!window.hydrated)return;'
            'const miss=["first_name","last_name","email"].filter(id=>!document.getElementById(id).value);'
            'if(miss.length||!(window.resumeAttached||document.getElementById("resume")?.files.length)){'
            'form.insertAdjacentHTML("beforeend","<div role=\\"alert\\" class=\\"field-error\\">First Name is required</div>");return;}'
            + script + _GH_OK + '});' + tail_script + '</script>')


@pytest.mark.asyncio
async def test_greenhouse_fills_only_after_react_hydration_and_ignores_recaptcha_badge(monkeypatch, tmp_path):
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page())
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)


@pytest.mark.asyncio
@pytest.mark.parametrize('badge_query', ['&size=normal', ''])
async def test_greenhouse_visible_recaptcha_checkbox_is_a_captcha(monkeypatch, tmp_path, badge_query):
    # Only the invisible badge (size=invisible) is ignorable: an enterprise anchor showing a checkbox needs a person.
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(badge_query=badge_query))
    assert result.status == SubmitStatus.CAPTCHA and result.error == 'ats_captcha_or_otp_requires_human'


@pytest.mark.asyncio
async def test_greenhouse_form_that_never_hydrates_is_not_submitted(monkeypatch, tmp_path):
    html = _gh_page(hydrate_ms=10 ** 9)  # server HTML only: nothing a click could submit
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_HYDRATION_TIMEOUT_MS', 1500)
    result, alerts, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html,
                                          after=lambda page: page.locator('[role=alert]').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_form_not_hydrated'
    assert alerts == 0


@pytest.mark.asyncio
async def test_greenhouse_validation_errors_after_click_are_reported_distinctly(monkeypatch, tmp_path):
    # An app whose submit handler rejects the state: errors shown, no confirmation.
    html = ('<script>window.__remixContext={};</script><form id="application-form" novalidate><label for="first_name">First Name'
            '<input id="first_name" aria-required="true"></label><label for="last_name">Last Name'
            '<input id="last_name" aria-required="true"></label><label for="email">Email<input id="email" aria-required="true"></label>'
            '<input type="file" id="resume"><button type="submit">Submit application</button></form>'
            '<script>document.querySelector("form").addEventListener("submit",e=>{e.preventDefault();'
            'document.querySelector("form").insertAdjacentHTML("beforeend","<p class=\\"helper-text--error\\">Email is required</p>");});'
            'document.querySelectorAll("input").forEach(i=>i["__reactProps$x"]={});</script>')
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html)
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_submit_validation_failed'


def _react_select(fid, question, options):
    opts = ''.join(f'<div role="option" tabindex="-1">{o}</div>' for o in options)
    return (f'<div class="select-shell"><label id="{fid}-label" for="{fid}">{question}</label>'
            '<div class="remix-css-ctl"><div class="remix-css-vc"><div class="remix-css-singleValue" style="display:none"></div>'
            f'<input id="{fid}" role="combobox" aria-required="true" aria-labelledby="{fid}-label" aria-autocomplete="list" '
            'aria-expanded="false" type="text" style="width:2px"></div></div>'
            f'<div class="menu" style="display:none">{opts}</div>'
            '<input required tabindex="-1" aria-hidden="true" class="remix-css-requiredInput" value="" '
            'style="opacity:0;position:absolute;width:300px;height:20px"></div>')


_RS_SCRIPT = """
document.querySelectorAll('.select-shell').forEach(shell => {
  const input = shell.querySelector('[role=combobox]'), menu = shell.querySelector('.menu'),
        single = shell.querySelector('[class*=singleValue]'), companion = shell.querySelector('.remix-css-requiredInput');
  input.addEventListener('click', () => { document.querySelectorAll('.menu').forEach(m => m.style.display = 'none'); menu.style.display = 'block'; });
  input.addEventListener('keydown', e => { if (e.key === 'Escape') menu.style.display = 'none'; });
  menu.querySelectorAll('[role=option]').forEach(o => o.addEventListener('click', () => {
    single.textContent = o.textContent; single.style.display = 'block'; companion.value = o.textContent;
    menu.style.display = 'none'; (window.picked = window.picked || {})[input.id] = o.textContent; }));
});
"""


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['facts', 'academic_parks', 'unsure_parks'])
async def test_greenhouse_react_select_comboboxes_use_fixed_facts_or_park(monkeypatch, tmp_path, scenario):
    extra = (_react_select('q_auth', 'Are you legally authorized to work in India?', ['Yes', 'No'])
             + _react_select('q_country', 'Country currently working in', ['Germany', 'India', 'Japan'])
             + _react_select('q_nat', 'Nationality', ['American', 'Indian', 'Irish'])
             + _react_select('q_gender', 'Gender', ['Female', 'Male', 'Prefer not to say'])
             + _react_select('q_privacy', 'Please acknowledge the privacy notice', ['Acknowledge/Confirm']))
    if scenario == 'academic_parks':
        extra += _react_select('q_math', 'How did you perform in maths at high school?', ['A', 'B', 'C'])
    if scenario == 'unsure_parks':
        extra += _react_select('q_tools', 'Which cloud do you prefer?', ['AWS', 'GCP'])
    html = _gh_page(extra=extra, hydrate_ms=300) + '<script>' + _RS_SCRIPT + '</script>'
    result, seen, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html,
                                            after=lambda page: page.evaluate('window.picked || {}'))
    if scenario == 'facts':
        assert result.status == SubmitStatus.SUBMITTED, (result.error,)
        assert seen == {'q_auth': 'Yes', 'q_country': 'India', 'q_nat': 'Indian', 'q_gender': 'Prefer not to say',
                        'q_privacy': 'Acknowledge/Confirm'}
        assert asked['choice'] == []                      # every one of these is a fixed fact: no LLM
    else:
        assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
        if scenario == 'academic_parks': assert 'q_math' not in seen and asked['choice'] == []


def _loopback_board(delay=0.0):
    """A local stand-in for the board the redirect lands on. Playwright does not route the hop that follows a
    fulfilled 302, so a redirect to a real host would reach the live network; the Location must be a loopback."""
    import threading, time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if delay: time.sleep(delay)
            try:
                body = b'<h1>careers</h1>'
                self.send_response(200); self.send_header('Content-Type', 'text/html'); self.send_header('Content-Length', str(len(body)))
                self.end_headers(); self.wfile.write(body)
            except Exception:
                pass
        def log_message(self, *args): pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.asyncio
async def test_greenhouse_closed_posting_redirect_is_reported_as_closed(monkeypatch, tmp_path):
    calls = []
    board = _loopback_board()
    async def route(route_):
        calls.append(route_.request.url)
        if 'job-boards.greenhouse.io/acme/jobs/42' in route_.request.url:  # the 302 chain ends on a local board: no live network
            await route_.fulfill(status=302, headers={'Location': f'http://127.0.0.1:{board.server_port}/acme?error=true'}); return True
        return False
    try:
        result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html='<h1>careers</h1>', route=route)
    finally:
        board.shutdown(); board.server_close()
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_job_closed', (result.error, calls)
    assert not any('greenhouse.io/acme?error=true' in c for c in calls)   # nothing was left for the real greenhouse.io


# Ashby (REMAX / Level AI markup): _systemfield_* names, UUID custom fields, "legal name" labels, a Location autocomplete.
_ASHBY_URL = 'https://jobs.ashbyhq.com/acme/0d6b5c1e-1111-2222-3333-444455556666/application'


def _ashby_location():
    return (f'<div class="ashby-application-form-field-entry"><label {_ASHBY_REQ} for="_systemfield_location">Location</label>'
            '<input class="ashby-application-form-input-autocomplete" role="combobox" aria-autocomplete="list" '
            'aria-haspopup="listbox" placeholder="Start typing..." autocomplete="off"><div class="opts"></div></div>')


_ASHBY_REMAX_SCRIPT = """
const loc = document.querySelector('[role=combobox]');
if (loc) loc.addEventListener('input', () => {
  const box = loc.parentElement.querySelector('.opts');
  const us = document.querySelector('#us_first, #us_only') ? '<div role="option">' + loc.value + ', Illinois, United States</div>' : '';
  const india = document.querySelector('#us_only') ? '' : '<div role="option">' + loc.value + ', Karnataka, India</div>';
  box.innerHTML = loc.value.length > 2 ? us + india : '';
  box.querySelectorAll('[role=option]').forEach(o => o.onclick = () => { loc.value = o.textContent; box.innerHTML = ''; window.locChosen = o.textContent; });
});
const wipe = document.querySelector('#wipe') ? 100 : document.querySelector('#wipe_late') ? 1500 : 0;
if (wipe) document.querySelector('#_systemfield_resume').addEventListener('change', () =>
  setTimeout(() => { document.querySelectorAll('#_systemfield_name,#_systemfield_email').forEach(i => i.value = ''); }, wipe));
[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {
  window.posted = {name: document.querySelector('#_systemfield_name').value, email: document.querySelector('#_systemfield_email').value,
    first: document.querySelector('#legal_first').value, last: document.querySelector('#legal_last').value,
    loc: window.locChosen || null};
  document.querySelector('#form').innerHTML = '<div class="ashby-application-form-success">Thanks</div>';
};
"""


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['legal_names_and_location', 'wiped_after_upload', 'wiped_late_after_upload', 'address_parks', 'zip_parks',
                                      'no_persona_location_parks', 'location_prefers_persona_country', 'location_without_persona_country_parks'])
async def test_ashby_remax_like_form(monkeypatch, tmp_path, scenario):
    blocks = [
        '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_name">Preferred Name</label>'
        '<div class="desc">What name do you go by? Please include your full legal name.</div><input id="_systemfield_name" name="_systemfield_name" type="text" required></div>',
        _ashby_text('_systemfield_email', 'Email', 'email'),
        _ashby_text('legal_first', 'Legal First Name (as per Aadhaar Card)').replace('name="legal_first"', 'name="9f1c2e7a-0000-4000-8000-000000000001"'),
        _ashby_text('legal_last', 'Legal Last Name (as per Aadhaar Card)').replace('name="legal_last"', 'name="9f1c2e7a-0000-4000-8000-000000000002"'),
        '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
        '<input type="file" id="_systemfield_resume" required></div>',
        _ashby_location(),
    ]
    if scenario == 'address_parks': blocks.append(_ashby_text('addr', 'Address', tag='textarea'))
    if scenario == 'zip_parks': blocks.append(_ashby_text('zip', 'Zip / Postal Code'))
    marker = {'wiped_after_upload': '<i id="wipe"></i>', 'wiped_late_after_upload': '<i id="wipe_late"></i>',
              'location_prefers_persona_country': '<i id="us_first"></i>',
              'location_without_persona_country_parks': '<i id="us_only"></i>'}.get(scenario, '')
    html = ('<div id="form" role="tabpanel">' + ''.join(blocks) + marker + '<button>Submit Application</button></div><script>' + _ASHBY_REMAX_SCRIPT + '</script>')
    result, posted, asked = await _run_hosted(
        monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html,
        persona_location=None if scenario == 'no_persona_location_parks' else 'Bengaluru, Karnataka, India',
        after=lambda page: page.evaluate('window.posted'))
    if scenario in ('legal_names_and_location', 'wiped_after_upload', 'wiped_late_after_upload', 'location_prefers_persona_country'):
        assert result.status == SubmitStatus.SUBMITTED, (result.error,)
        assert posted == {'name': 'Fixture Applicant', 'email': 'fixture@test.co', 'first': 'Fixture', 'last': 'Applicant',
                          'loc': 'Bengaluru, Karnataka, India'}
    else:
        assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
        assert posted is None and asked['text'] == []     # an address / postal code / foreign place is never picked


@pytest.mark.parametrize('label,expected', [
    ('Address', True), ('Current address', True), ('Zip / Postal Code', True), ('PIN code', True),
    ('Current residential address', True), ('Address (Line 1)', True), ('Full mailing address', True),
    ('Email address', False), ('E-mail Address', False), ('Please share your email address', False),
    ('IP address', False), ('Website address', False), ('Why do you want to join?', False)])
def test_postal_address_questions_park_but_email_address_does_not(label, expected):
    from hunt.submit.platforms import _PARK_QUESTION
    assert bool(_PARK_QUESTION.search(label)) is expected


@pytest.mark.parametrize('question,expected', [
    ('How soon would you be able to join us if offered?', '30 days'), ('What is your notice period?', '30 days'),
    ('When can you start?', '30 days'), ('When are you available to start?', '30 days'),
    ('What is your earliest possible start date?', '30 days'), ('What is your availability to join?', '30 days'),
    ('When did you start at your current company?', None), ('Start date of your last role', None),
    ('When can you join?', '30 days'), ('Earliest start date', '30 days'),
    ('When would you be able to join?', '30 days'),
    ('When would you like to start receiving updates?', None),
    ('When is the best time to start a call with you?', None), ('When can you start an interview?', None),
    ('When can you start the assessment?', None), ('When will you start your degree?', None),
    ('When are you available for a call to start the process?', None),
    ('Which days are you available to start the interview process?', None),
    ('Are you available to join a call this week?', None), ('Are you available to join 5 days WFO?', None),
    ('When have you started in your current role?', None), ('When had you joined your previous employer?', None),
    ('Are you available to work weekends?', None), ('Which date are you available for an interview?', None)])
def test_joining_time_questions_use_the_notice_quote(question, expected):
    from hunt.submit.platforms import _FIXED_ANSWERS
    assert next((v for p, v in _FIXED_ANSWERS if p.search(question)), None) == expected


# Lever: the required marker is U+2731, custom text questions are titled by .application-label, hCaptcha guards Submit.
_LEVER_URL = 'https://jobs.lever.co/acme/6e0239b1-9fa6-4967-89a3-f90889dde23b/apply'


def _lever_page(*, challenge=False):
    click = ("document.body.insertAdjacentHTML('beforeend','<iframe title=\"hCaptcha challenge\" "
             "src=\"https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha-challenge.html\" style=\"width:400px;height:500px\"></iframe>');"
             if challenge else
             "window.posted={phone:document.querySelector('[name=phone]').value,years:document.querySelector('[name=\"cards[1][field0]\"]').value};"
             "document.querySelector('form').remove();document.body.insertAdjacentHTML('beforeend','<div class=\"application-confirmation\">Thanks</div>');")
    return ('<form id="application-form"><ul>'
            '<li class="application-question"><label><div class="application-label">Full name<span class="required">✱</span></div>'
            '<input name="name" type="text" required></label></li>'
            '<li class="application-question"><label><div class="application-label">Email<span class="required">✱</span></div>'
            '<input name="email" type="email" required></label></li>'
            '<li class="application-question"><label><div class="application-label">Phone <span class="required">✱</span></div>'
            '<input name="phone" type="text" required></label></li>'
            '<li class="application-question custom-question"><div class="application-label"><div class="text">'
            '# of years of end-to-end experience building agents<span class="required">✱</span></div></div>'
            '<input class="card-field-input" name="cards[1][field0]" type="text" required placeholder="Type your response"></li>'
            '<li class="application-question resume"><input type="file" name="resume" id="resume-upload-input"></li></ul>'
            '<div id="h-captcha" class="h-captcha" data-sitekey="x"></div>'
            '<button id="btn-submit" type="button">Submit application</button></form>'
            f'<script>document.getElementById("btn-submit").onclick=()=>{{{click}}};</script>')


@pytest.mark.asyncio
async def test_lever_star_glyph_phone_comes_from_settings_and_custom_question_uses_its_title(monkeypatch, tmp_path):
    result, posted, asked = await _run_hosted(
        monkeypatch, tmp_path, provider='lever', url=_LEVER_URL, html=_lever_page(), phone='+91 9000000000',
        answers={'# of years of end-to-end experience building agents': '4'}, after=lambda page: page.evaluate('window.posted'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert posted == {'phone': '+91 9000000000', 'years': '4'}
    assert asked['text'] == ['# of years of end-to-end experience building agents']   # the title, not the placeholder


@pytest.mark.asyncio
async def test_lever_star_glyph_phone_unset_parks_and_is_never_generated(monkeypatch, tmp_path):
    result, posted, asked = await _run_hosted(monkeypatch, tmp_path, provider='lever', url=_LEVER_URL, html=_lever_page(), phone='',
                                              after=lambda page: page.locator('[name=phone]').input_value())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
    assert posted == ''                                                    # the phone is never generated
    assert asked['text'] == []                                             # the parked phone already blocks the form: no LLM quota spent


@pytest.mark.asyncio
async def test_lever_hcaptcha_challenge_after_click_is_reported_as_captcha(monkeypatch, tmp_path):
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='lever', url=_LEVER_URL, html=_lever_page(challenge=True),
                                     phone='+91 9000000000', answers={'# of years of end-to-end experience building agents': '4'})
    assert result.status == SubmitStatus.CAPTCHA and result.error == 'ats_captcha_or_otp_requires_human'


@pytest.mark.parametrize('question,expected', [('Phone ✱', 'PHONE'), ('Phone✱', 'PHONE'), ('LinkedIn URL✱', 'LI'), ('Phone *', 'PHONE')])
def test_contact_answer_ignores_lever_required_glyph(question, expected):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    assert _contact_answer(question, 'text', SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI')) == expected


@pytest.mark.parametrize('answer', ['My contact phone number is available upon request.', 'Will provide on request'])
def test_evasive_answers_include_upon_request(answer):
    from hunt.submit.platforms import _EVASIVE_ANSWER
    assert _EVASIVE_ANSWER.search(answer)


# ---- Review findings of 2026-11-08 ----

@pytest.mark.parametrize('question,options,expected', [
    ('Gender', ['Male', 'Female', 'Other'], 'park'),
    ('Are you a veteran?', ['Yes', 'No'], 'park'),
    ('Race / ethnicity', ['Asian', 'White', 'Black'], 'park'),
    ('Do you have a disability?', ['Yes', 'No'], 'park'),
    ('Gender', ['Male', 'Female', 'Prefer not to say'], 'Prefer not to say'),
    ('Veteran status', ['Yes', 'No', 'I do not wish to answer'], 'I do not wish to answer')])
def test_eeo_question_without_a_decline_option_parks_instead_of_reaching_the_llm(question, options, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, options, 'india') == expected


@pytest.mark.parametrize('question,options,expected', [
    ('In which country is this role based?', ['Germany', 'India', 'Japan'], None),
    ('In which country is this position currently based?', ['Germany', 'India', 'Japan'], None),
    ('Country you currently reside in', ['Germany', 'India', 'Japan'], 'India'),
    ('Which country do you live in?', ['Germany', 'India', 'Japan'], 'India'),
    ('Country currently working in', ['Germany', 'India', 'Japan'], 'India')])
def test_country_question_needs_a_residence_term_about_him_not_the_role(question, options, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, options, 'abroad') == expected


@pytest.mark.parametrize('hops,platform,expected', [
    (['https://job-boards.greenhouse.io/acme/jobs/42', 'https://job-boards.greenhouse.io/acme?error=true'], 'greenhouse', True),
    (['https://job-boards.greenhouse.io/acme/jobs/42'], 'greenhouse', False),
    (['https://jobs.lever.co/acme?error=true'], 'lever', False)])
def test_closed_job_redirect_classification(hops, platform, expected):
    from hunt.submit.platforms import _closed_job_redirect
    assert _closed_job_redirect(platform, hops) is expected


@pytest.mark.asyncio
async def test_greenhouse_closed_posting_that_then_hangs_is_still_reported_as_closed(monkeypatch, tmp_path):
    # Point72: the board answers with a redirect chain through ?error=true, then the final hop never loads.
    import asyncio
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_GOTO_TIMEOUT_MS', 1500)
    board = _loopback_board(delay=8)   # the final hop accepts the connection and never answers within the goto timeout
    async def route(route_):
        if 'job-boards.greenhouse.io/acme/jobs/42' in route_.request.url:
            await route_.fulfill(status=302, headers={'Location': f'http://127.0.0.1:{board.server_port}/acme?error=true'}); return True
        return False
    try:
        result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html='<h1>x</h1>', route=route)
    finally:
        board.shutdown(); board.server_close()
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_job_closed', (result.error,)


@pytest.mark.asyncio
async def test_greenhouse_free_text_demographic_question_parks_and_is_never_generated(monkeypatch, tmp_path):
    extra = '<label for="g">Gender<input id="g" type="text" aria-required="true"></label>'
    result, _, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL,
                                         html=_gh_page(extra=extra, hydrate_ms=300))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
    assert asked['text'] == [] and asked['choice'] == []


@pytest.mark.asyncio
async def test_required_question_input_removed_after_fill_parks_fast_without_a_click(monkeypatch, tmp_path):
    # The page drops the question's input the moment it is typed into: every post-upload locator call must use a
    # short timeout, so the run parks well under 15 s instead of hanging 30 s on the default wait.
    import time
    extra = '<label for="why">Why do you want to work here?<input id="why" type="text" aria-required="true"></label>'
    tail = 'document.getElementById("why").addEventListener("input",e=>e.target.remove());'
    started = time.monotonic()
    result, confirmed, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL,
        html=_gh_page(extra=extra, hydrate_ms=300, tail_script=tail),
        after=lambda page: page.locator('#application_confirmation').count())
    assert time.monotonic() - started < 15
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    assert confirmed == 0                                  # Submit was never pressed


@pytest.mark.asyncio
async def test_greenhouse_auto_click_is_blocked_when_the_resume_input_holds_another_file(monkeypatch, tmp_path):
    from hunt.submit import platforms
    original = platforms.HostedATSSubmitter._fill_identity
    async def swap_file_before_strict(self, page, form, identity, **kwargs):
        if kwargs.get('mode') == 'strict':
            await page.evaluate("() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'other.pdf'));"
                                " document.getElementById('resume').files = dt.files; }")
        return await original(self, page, form, identity, **kwargs)
    monkeypatch.setattr(platforms.HostedATSSubmitter, '_fill_identity', swap_file_before_strict)
    result, confirmed, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(hydrate_ms=300),
                                             after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_resume_cleared_after_fill', (result.error,)
    assert confirmed == 0                                  # the Submit button was never pressed


@pytest.mark.asyncio
async def test_ashby_email_is_recognised_by_its_systemfield_name_whatever_its_label(monkeypatch, tmp_path):
    blocks = [_ashby_text('_systemfield_name', 'Full Name'),
              _ashby_text('em1', 'Where can we reach you?', 'email').replace('name="em1"', 'name="_systemfield_email"'),
              '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
              '<input type="file" id="_systemfield_resume" required></div>']
    html = ('<div id="form" role="tabpanel">' + ''.join(blocks) + '<button>Submit Application</button></div><script>'
            "[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {"
            "window.posted = {name: document.querySelector('#_systemfield_name').value,"
            " email: document.querySelector('[name=_systemfield_email]').value};"
            "document.querySelector('#form').innerHTML = '<div class=ashby-application-form-success>Thanks</div>'; };</script>")
    result, posted, asked = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html,
                                              after=lambda page: page.evaluate('window.posted'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert posted == {'name': 'Fixture Applicant', 'email': 'fixture@test.co'} and asked['text'] == []


# ---- Greenhouse job-boards swaps the resume <input> for a filename chip ~1s after a successful upload ----
_GH_RESUME_GROUP = ('<div id="resume-group"><label id="upload-label-resume" class="upload-label">Resume/CV</label>'
                    '<div class="file-upload"><input id="resume" type="file"></div></div>')
_GH_COVER_CHIP_GROUP = ('<div id="cover-group"><label id="upload-label-cover_letter" class="upload-label">Cover Letter</label>'
                        '<div class="file-upload"><div class="file-upload__filename"><p>artifact.pdf</p></div></div></div>')
_GH_CHIP_SWAP = ("const inp=document.getElementById('resume');inp.addEventListener('change',()=>{const n=inp.files[0].name;"
                 "setTimeout(()=>{window.resumeAttached=true;document.querySelector('#upload-label-resume').parentElement"
                 ".querySelector('.file-upload').innerHTML='<div class=\"file-upload__filename\"><p>'+n+'</p></div>"
                 "<button type=\"button\">Remove file</button>';},700);});")
_GH_UPLOAD_ERROR = ("window.changes=0;const inp=document.getElementById('resume');inp.addEventListener('change',()=>{if(inp.files.length)window.changes++;"
                    "setTimeout(()=>{const l=document.getElementById('upload-label-resume');l.classList.add('upload-label--error');"
                    "l.insertAdjacentHTML('afterend','<span>Cannot read properties of undefined (reading uploadFile)</span>');},200);});")


@pytest.mark.asyncio
async def test_greenhouse_resume_input_replaced_by_filename_chip_is_a_successful_upload(monkeypatch, tmp_path):
    import time
    started = time.monotonic()
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, timeout=25,
                                     html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP + _GH_COVER_CHIP_GROUP, tail_script=_GH_CHIP_SWAP))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert time.monotonic() - started < 20          # no 30s locator.evaluate timeout on the vanished input


@pytest.mark.asyncio
async def test_greenhouse_uploader_error_keeps_the_input_but_is_never_accepted_and_is_retried(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_RETRY_PAUSE', .3)
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP, tail_script=_GH_UPLOAD_ERROR),
        after=lambda page: page.evaluate('({changes: window.changes, confirmed: !!document.querySelector("#application_confirmation")})'))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_resume_readback_failed', (result.error,)
    assert seen == {'changes': 3, 'confirmed': False}   # first upload + 2 retries, never clicked


# First upload errors; the retry succeeds ~1s after it is made. The error class and text stay until that success.
_GH_ERROR_THEN_SLOW_SUCCESS = (
    "window.changes=0;const inp=document.getElementById('resume');const lab=document.getElementById('upload-label-resume');"
    "inp.addEventListener('change',()=>{if(!inp.files.length)return;window.changes++;const n=inp.files[0].name;"
    "if(window.changes===1){setTimeout(()=>{lab.classList.add('upload-label--error');"
    "lab.insertAdjacentHTML('afterend','<span id=\"up-err\">Cannot read properties of undefined (reading uploadFile)</span>');},200);return;}"
    "setTimeout(()=>{lab.classList.remove('upload-label--error');document.getElementById('up-err')?.remove();window.resumeAttached=true;"
    "lab.parentElement.querySelector('.file-upload').innerHTML='<div class=\"file-upload__filename\"><p>'+n+'</p></div>';},1000);});")
# First upload errors, then the uploader swaps the input for the chip while the retry is paused; the stale error stays.
_GH_ERROR_THEN_CHIP_DURING_PAUSE = (
    "window.changes=0;const inp=document.getElementById('resume');const lab=document.getElementById('upload-label-resume');"
    "inp.addEventListener('change',()=>{if(!inp.files.length)return;window.changes++;const n=inp.files[0].name;"
    "setTimeout(()=>{lab.classList.add('upload-label--error');},200);"
    "setTimeout(()=>{window.resumeAttached=true;lab.parentElement.querySelector('.file-upload').innerHTML="
    "'<div class=\"file-upload__filename\"><p>'+n+'</p></div>';},900);});")


@pytest.mark.asyncio
async def test_greenhouse_stale_error_after_a_reupload_does_not_spend_the_retry_on_a_good_upload(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_RETRY_PAUSE', .3)
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, timeout=25,
        html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP, tail_script=_GH_ERROR_THEN_SLOW_SUCCESS),
        after=lambda page: page.evaluate('({changes: window.changes, confirmed: !!document.querySelector("#application_confirmation")})'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == {'changes': 2, 'confirmed': True}      # first upload + exactly one re-upload


@pytest.mark.asyncio
async def test_greenhouse_input_vanishing_during_the_retry_pause_is_not_reuploaded_and_does_not_stall(monkeypatch, tmp_path):
    import time
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_RETRY_PAUSE', 1.5)
    started = time.monotonic()
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, timeout=25,
        html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP, tail_script=_GH_ERROR_THEN_CHIP_DURING_PAUSE),
        after=lambda page: page.evaluate('window.changes'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == 1                                      # the vanished input was never re-uploaded
    assert time.monotonic() - started < 12                # includes browser launch (~8s); two 3s set_input_files stalls would exceed it


# Upload errors (class stays), the input is removed, and the chip only shows up ~5s in.
_GH_ERROR_INPUT_GONE_LATE_CHIP = (
    "window.changes=0;const inp=document.getElementById('resume');const lab=document.getElementById('upload-label-resume');"
    "inp.addEventListener('change',()=>{if(!inp.files.length)return;window.changes++;const n=inp.files[0].name;"
    "setTimeout(()=>{lab.classList.add('upload-label--error');},200);"
    "setTimeout(()=>{lab.parentElement.querySelector('.file-upload').innerHTML='';},400);"
    "setTimeout(()=>{window.resumeAttached=true;lab.parentElement.querySelector('.file-upload').innerHTML="
    "'<div class=\"file-upload__filename\"><p>'+n+'</p></div>';},5000);});")


@pytest.mark.asyncio
async def test_greenhouse_gone_input_with_stale_error_polls_until_the_late_chip_without_reupload(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_RETRY_PAUSE', .3)
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, timeout=25,
        html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP, tail_script=_GH_ERROR_INPUT_GONE_LATE_CHIP),
        after=lambda page: page.evaluate('({changes: window.changes, confirmed: !!document.querySelector("#application_confirmation")})'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == {'changes': 1, 'confirmed': True}      # the vanished input spent no retry and was never re-uploaded


@pytest.mark.asyncio
async def test_greenhouse_chip_in_the_cover_letter_group_does_not_count_as_the_resume(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_READBACK_SECONDS', 1.5)
    result, confirmed, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP + _GH_COVER_CHIP_GROUP),
        after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_resume_readback_failed', (result.error,)
    assert confirmed == 0


@pytest.mark.asyncio
async def test_greenhouse_chip_removed_before_the_click_blocks_the_submit(monkeypatch, tmp_path):
    from hunt.submit import platforms
    original = platforms.HostedATSSubmitter._fill_identity
    async def drop_chip_before_strict(self, page, form, identity, **kwargs):
        if kwargs.get('mode') == 'strict':
            await page.evaluate('() => { document.querySelector("#resume-group .file-upload__filename").remove(); window.resumeAttached = false; }')
        return await original(self, page, form, identity, **kwargs)
    monkeypatch.setattr(platforms.HostedATSSubmitter, '_fill_identity', drop_chip_before_strict)
    result, confirmed, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP, tail_script=_GH_CHIP_SWAP),
        after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_resume_cleared_after_fill', (result.error,)
    assert confirmed == 0


@pytest.mark.asyncio
async def test_lever_persistent_resume_input_still_verified_by_name(monkeypatch, tmp_path):
    from hunt.submit import platforms
    ok, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='lever', url=_LEVER_URL, html=_lever_page(), phone='+91 9000000000',
                                 answers={'# of years of end-to-end experience building agents': '4'})
    assert ok.status == SubmitStatus.SUBMITTED, (ok.error,)
    original = platforms.HostedATSSubmitter._fill_identity
    async def swap_file_before_strict(self, page, form, identity, **kwargs):
        if kwargs.get('mode') == 'strict':
            await page.evaluate("() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'other.pdf'));"
                                " document.getElementById('resume-upload-input').files = dt.files; }")
        return await original(self, page, form, identity, **kwargs)
    monkeypatch.setattr(platforms.HostedATSSubmitter, '_fill_identity', swap_file_before_strict)
    bad, posted, _ = await _run_hosted(monkeypatch, tmp_path, provider='lever', url=_LEVER_URL, html=_lever_page(), phone='+91 9000000000',
                                       answers={'# of years of end-to-end experience building agents': '4'}, after=lambda page: page.evaluate('window.posted'))
    assert bad.status == SubmitStatus.FAILED and bad.error == 'ats_resume_cleared_after_fill' and posted is None


# ---- Phone, partial fill, sponsorship wording, Ashby confirmation, 404 and Workday requisitions (2026-11-08) ----

@pytest.mark.parametrize('actual,expected,match', [
    ('+91 90000 00000', '+91 9000000000', True),      # reformatted
    ('9000000000', '+91 9000000000', True),           # the dial code lives in a separate country select
    ('+919000000000', '9000000000', True),            # the widget added the dial code
    ('90000-00000', '+91 9000000000', True),
    ('9000000001', '+91 9000000000', False),          # a different number
    ('', '+91 9000000000', False), ('+91', '+91 9000000000', False), ('123456', '+91 9000000000', False),
    ('9000000000', '', False),
    ('000000000', '9000000000', False),               # lost its leading digit: not a country-code difference
    ('000000000', '+91 9000000000', False),
    ('9000000000', '919000000000', True),             # only a genuine country-code prefix is tolerated
    ('919000000000', '9000000000', True),
    ('09000000000', '9000000000', False),             # a 0 is a trunk prefix, never a country code
    ('449000000000', '+91 9000000000', False)])       # same tail, different country code: not the stored number
def test_phone_readback_compares_digits_only(actual, expected, match):
    from hunt.submit.platforms import _phone_matches
    assert _phone_matches(actual, expected) is match


@pytest.mark.parametrize('question,country,expected', [
    ('Do you need a work visa?', 'india', 'park'),      # round 3: only the sponsorship templates answer; "work visa" wording parks
    ('Do you need a work visa?', 'abroad', 'park'),
    ('Will you require a visa / work permit to work in Germany?', 'india', 'park'),
    ('Will you require a visa or work permit to work in India?', 'abroad', 'park'),
    ('Will you require a visa / work permit to work in the country where this role is located?', 'india', 'park'),
    ('Will you require visa sponsorship to work in Germany?', 'india', 'yes'),
    ('Would you need sponsorship to work in India?', 'abroad', 'no'),
    ('Do you need a work visa?', None, 'park'),
    ("I don't need a work visa", 'india', 'park'),
    ('I don’t need a work visa', 'india', 'park'),      # curly apostrophe is the same negation
    ('I don’t require sponsorship', 'abroad', 'park'),
    ('Do you need a work visa to work in Kenya?', 'india', 'park')])    # a country we cannot vouch for
def test_work_visa_wording_is_the_sponsorship_question(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


_GH_PHONE_REFORMAT = ('const ph=document.getElementById("phone");ph.addEventListener("blur",()=>{const d=ph.value.replace(/\\D/g,"");'
                      'ph.value=d.replace(/^91/,"+91 ").replace(/(\\d{5})(\\d+)$/,"$1 $2");});')
_GH_PHONE_DIAL_SELECT = ('const ph=document.getElementById("phone");'
                         'ph.addEventListener("input",()=>{ph.value=ph.value.replace(/^\\+?91\\s*/,"");});')
_GH_PHONE_SCRAMBLE = 'const ph=document.getElementById("phone");ph.addEventListener("input",()=>{ph.value="123456";});'
_GH_PHONE_POST = 'window.postedPhone=document.getElementById("phone").value;'


@pytest.mark.asyncio
@pytest.mark.parametrize('widget', ['plain_tel', 'reformats', 'dial_code_select', 'text_mobile_label', 'phone_unset'])
async def test_greenhouse_optional_phone_is_typed_and_read_back_by_digits(monkeypatch, tmp_path, widget):
    field = {'text_mobile_label': '<label for="phone">Mobile number<input id="phone" type="text"></label>'}.get(
        widget, '<label for="phone">Phone<input id="phone" type="tel"></label>')
    tail = {'reformats': _GH_PHONE_REFORMAT, 'dial_code_select': _GH_PHONE_DIAL_SELECT}.get(widget, '')
    result, phone, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='' if widget == 'phone_unset' else '+91 9000000000',
        html=_gh_page(extra=field, hydrate_ms=300, script=_GH_PHONE_POST, tail_script=tail),
        after=lambda page: page.evaluate('window.postedPhone'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    if widget == 'phone_unset':
        assert phone == ''                                  # nothing configured: nothing typed, nothing invented
    else:
        import re
        assert re.sub(r'\D', '', phone) in ('919000000000', '9000000000'), phone


_GH_PHONE_OPT = '<label for="phone">Phone<input id="phone" type="tel"></label>'
_GH_PHONE_REQ = '<label for="phone">Phone<input id="phone" type="tel" aria-required="true"></label>'
_GH_PHONE_REJECT = 'const ph=document.getElementById("phone");ph.addEventListener("blur",()=>{ph.value="";});'   # the widget drops what was typed


@pytest.mark.asyncio
async def test_greenhouse_required_phone_that_cannot_be_read_back_fails_instead_of_sending_a_wrong_number(monkeypatch, tmp_path):
    result, posted, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=_GH_PHONE_REQ, hydrate_ms=300, tail_script=_GH_PHONE_REJECT),
        after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_field_readback_failed', (result.error,)
    assert posted == 0


@pytest.mark.asyncio
async def test_greenhouse_optional_phone_that_cannot_be_read_back_is_cleared_and_skipped(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    with capture_logs() as logs:
        result, seen, _ = await _run_hosted(
            monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
            html=_gh_page(extra=_GH_PHONE_OPT, hydrate_ms=300, script=_GH_PHONE_POST, tail_script=_GH_PHONE_REJECT),
            after=lambda page: page.evaluate('window.postedPhone'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)    # an optional field never fails the application
    assert seen == ''                                                   # and no half-typed number is sent
    skipped = [e for e in logs if e['event'] == 'ats_optional_phone_skipped']
    assert skipped and all('9000000000' not in str(e) for e in skipped)   # the number itself is never logged


@pytest.mark.asyncio
async def test_greenhouse_optional_phone_that_will_not_clear_still_fails_rather_than_send_a_wrong_number(monkeypatch, tmp_path):
    result, posted, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=_GH_PHONE_OPT, hydrate_ms=300, tail_script=_GH_PHONE_SCRAMBLE),
        after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_field_readback_failed', (result.error,)
    assert posted == 0


def _change_phone_before_strict(monkeypatch):
    from hunt.submit import platforms
    original = platforms.HostedATSSubmitter._fill_identity
    async def change_phone_before_strict(self, page, form, identity, **kwargs):
        if kwargs.get('mode') == 'strict':
            await page.evaluate('() => { document.getElementById("phone").value = "+1 555"; }')
        return await original(self, page, form, identity, **kwargs)
    monkeypatch.setattr(platforms.HostedATSSubmitter, '_fill_identity', change_phone_before_strict)


@pytest.mark.asyncio
async def test_greenhouse_required_phone_changed_after_fill_is_caught_by_the_strict_last_look(monkeypatch, tmp_path):
    _change_phone_before_strict(monkeypatch)
    result, posted, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=_GH_PHONE_REQ, hydrate_ms=300),
        after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_values_reverted_after_fill', (result.error,)
    assert posted == 0


@pytest.mark.asyncio
async def test_greenhouse_optional_phone_changed_after_fill_is_cleared_at_the_strict_last_look(monkeypatch, tmp_path):
    _change_phone_before_strict(monkeypatch)
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=_GH_PHONE_OPT, hydrate_ms=300, script=_GH_PHONE_POST), after=lambda page: page.evaluate('window.postedPhone'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == ''                                                   # the wrong value ("+1 555") is not what was sent


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['Preferred phone', 'Preferred phone number', 'Apparent phone', 'Preference: mobile'])
async def test_greenhouse_labels_that_merely_contain_a_non_applicant_word_are_his_own_phone(monkeypatch, tmp_path, label):
    field = f'<label for="phone">{label}<input id="phone" type="tel"></label>'
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=field, hydrate_ms=300, script=_GH_PHONE_POST), after=lambda page: page.evaluate('window.postedPhone'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == '+91 9000000000'


@pytest.mark.parametrize('text,expected', [
    ('Emergency contact phone', True), ('Reference phone number', True), ('Referee phone', True), ('Manager phone', True),
    ('Guardian mobile', True), ('referee_phone', True), ('emergency_contact_phone', True), ('Alternate phone', True),
    ('Employer phone number', True), ('Previous employer phone', True), ('Recruiter phone', True), ('Next of kin phone', True),
    ('Friend phone', True), ('Colleague mobile', True), ('Phone number of your employer', True), ('Contact number for your friend', True),
    ('Father phone', True), ('Spouse phone', True), ('HR phone', True), ('Relative phone number', True),
    ('Preferred phone', False), ('Preferred phone number', False), ('Apparent phone', False), ('Preference mobile', False),
    ('Phone', False), ('Mobile number', False), ('Skinner phone', False), ('Hrithik phone', False), ('Kindly enter phone', False),
    ('Phone number for your application', False), ('Phone number for your interview', False), ('Your own phone', False)])
def test_non_applicant_phone_words_need_a_word_start(text, expected):
    from hunt.submit.platforms import _NOT_APPLICANT_PHONE
    assert bool(_NOT_APPLICANT_PHONE.search(text)) is expected


@pytest.mark.parametrize('question,input_type', [
    ('Emergency contact phone', 'tel'), ('Emergency contact phone', 'text'), ('Reference phone number', 'text'),
    ('Referee mobile', 'text'), ("Manager's mobile number", 'tel'), ('Guardian phone *', 'text'),
    ('Employer phone number', 'tel'), ('Previous employer phone', 'tel'), ('Recruiter phone', 'tel'), ('Next of kin phone', 'tel'),
    ('Friend phone', 'tel'), ('Employer phone number', 'text'), ('Phone number of your employer', 'text'), ('Friend phone', 'text')])
def test_contact_answer_never_returns_his_phone_for_somebody_elses_number(question, input_type):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    assert _contact_answer(question, input_type, SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI')) == ''


@pytest.mark.parametrize('question,input_type,expected', [
    ('Preferred phone', 'tel', 'PHONE'), ('Preferred phone number', 'tel', 'PHONE'), ('Apparent phone', 'tel', 'PHONE'),
    ('Would your manager contact you by phone?', 'text', None)])    # a question that merely mentions the words is not a phone field
def test_contact_answer_keeps_his_phone_for_his_own_fields(question, input_type, expected):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    assert _contact_answer(question, input_type, SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI')) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('field_type', ['tel', 'text'])
async def test_greenhouse_required_emergency_phone_is_a_blocker_and_never_typed_with_his_number(monkeypatch, tmp_path, field_type):
    from structlog.testing import capture_logs
    extra = (f'<label for="other">Emergency contact phone<input id="other" type="{field_type}" aria-required="true"></label>'
             + _GH_PHONE_OPT)
    with capture_logs() as logs:
        result, seen, asked = await _run_hosted(
            monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000', html=_gh_page(extra=extra, hydrate_ms=300),
            after=lambda page: page.evaluate('({other: document.getElementById("other").value, phone: document.getElementById("phone").value,'
                                             ' confirmed: !!document.getElementById("application_confirmation")})'))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    assert seen['other'] == '' and seen['confirmed'] is False
    assert asked['text'] == []                                          # somebody else's number is never invented by the LLM either
    review = [e for e in asked['events'] if e['kind'] == 'submit_manual_review']
    assert [b['question'] for b in review[0]['payload']['blockers']] == ['Emergency contact phone']


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['Emergency contact phone', 'Reference phone number', 'Referee phone', 'Manager phone', 'Guardian mobile',
                                   'Employer phone number', 'Previous employer phone', 'Recruiter phone', 'Next of kin phone', 'Friend phone'])
async def test_greenhouse_non_applicant_phone_is_never_typed_with_his_number(monkeypatch, tmp_path, label):
    extra = (f'<label for="other">{label}<input id="other" type="tel"></label><label for="phone">Phone<input id="phone" type="tel"></label>')
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000', html=_gh_page(extra=extra, hydrate_ms=300, script=
            'window.seen={other:document.getElementById("other").value,phone:document.getElementById("phone").value};'),
        after=lambda page: page.evaluate('window.seen'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == {'other': '', 'phone': '+91 9000000000'}


@pytest.mark.asyncio
async def test_ashby_systemfield_phone_is_typed_even_when_optional_and_labelled_oddly(monkeypatch, tmp_path):
    blocks = [_ashby_text('_systemfield_name', 'Full Name'), _ashby_text('_systemfield_email', 'Email', 'email'),
              '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
              '<input type="file" id="_systemfield_resume" required></div>',
              '<div class="ashby-application-form-field-entry"><label for="_systemfield_phone">How can we call you?</label>'
              '<input id="_systemfield_phone" name="_systemfield_phone" type="text"></div>']
    html = ('<div id="form" role="tabpanel">' + ''.join(blocks) + '<button>Submit Application</button></div><script>'
            "[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {"
            "window.posted = document.querySelector('#_systemfield_phone').value;"
            "document.querySelector('#form').innerHTML = '<div class=ashby-application-form-success>Thanks</div>'; };</script>")
    result, posted, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html, phone='+91 9000000000',
                                          after=lambda page: page.evaluate('window.posted'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert posted == '+91 9000000000'


@pytest.mark.asyncio
async def test_a_hard_park_skips_the_llm_but_still_fills_every_fixed_answer(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    extra = ('<label for="notice">Notice period<input id="notice" type="text" aria-required="true"></label>'
             '<label for="why">Why do you want to work here?<input id="why" type="text" aria-required="true"></label>'
             '<label for="addr">Current address<input id="addr" type="text" aria-required="true"></label>'
             '<label for="blog">Link to your blog<input id="blog" type="text" aria-required="true"></label>')
    values = ('({notice: document.getElementById("notice").value, why: document.getElementById("why").value,'
              ' addr: document.getElementById("addr").value, blog: document.getElementById("blog").value,'
              ' confirmed: !!document.getElementById("application_confirmation")})')
    with capture_logs() as logs:
        result, seen, asked = await _run_hosted(
            monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(extra=extra, hydrate_ms=300),
            answers={'Why do you want to work here?': 'Because of the agent platform.'}, after=lambda page: page.evaluate(values))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    # The form parks anyway (an address and a link are never generated), so the LLM is not spent on "why": the fixed
    # notice answer is still typed for the reviewer.
    assert seen == {'notice': '30 days', 'why': '', 'addr': '', 'blog': '', 'confirmed': False}
    assert asked['text'] == [] and asked['choice'] == []
    parks = {e['question']: e for e in logs if e['event'] == 'ats_park'}
    assert set(parks) == {'Current address', 'Link to your blog', 'Why do you want to work here?'}
    assert all(e['kind'] == 'text' and e['reason'] and e['log_level'] == 'warning' for e in parks.values())
    assert 'not asked' in parks['Why do you want to work here?']['reason']
    review = [e for e in asked['events'] if e['kind'] == 'submit_manual_review']
    assert len(review) == 1
    assert sorted(b['question'] for b in review[0]['payload']['blockers']) == [
        'Current address', 'Link to your blog', 'Why do you want to work here?']
    assert any(e['event'] == 'ats_manual_review' for e in logs)


@pytest.mark.asyncio
async def test_a_hard_park_also_skips_the_choice_llm(monkeypatch, tmp_path):
    extra = ('<label for="addr">Current address<input id="addr" type="text" aria-required="true"></label>'
             + _react_select('q_auth', 'Are you legally authorized to work in India?', ['Yes', 'No'])
             + _react_select('q_tools', 'Which cloud do you prefer?', ['AWS', 'GCP']))
    html = _gh_page(extra=extra, hydrate_ms=300) + '<script>' + _RS_SCRIPT + '</script>'
    result, seen, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html,
                                            choices={'Which cloud do you prefer?': 'AWS'}, after=lambda page: page.evaluate('window.picked || {}'))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    assert asked['choice'] == [] and 'q_tools' not in seen        # the address can never be answered: no quota spent on the cloud question
    assert seen == {'q_auth': 'Yes'}                              # the fixed fact is still filled for the reviewer


@pytest.mark.asyncio
async def test_a_react_select_that_will_not_open_blocks_only_that_control(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    from hunt.submit import platforms
    original = platforms.HostedATSSubmitter._combobox_options
    calls = []
    async def flaky(self, form, node):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError('overlay in the way')
        return await original(self, form, node)
    monkeypatch.setattr(platforms.HostedATSSubmitter, '_combobox_options', flaky)
    extra = (_react_select('q_auth', 'Are you legally authorized to work in India?', ['Yes', 'No'])
             + _react_select('q_gender', 'Gender', ['Female', 'Male', 'Prefer not to say']))
    html = _gh_page(extra=extra, hydrate_ms=300) + '<script>' + _RS_SCRIPT + '</script>'
    with capture_logs() as logs:
        result, seen, _ = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html,
                                            after=lambda page: page.evaluate('window.picked || {}'))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    assert seen == {'q_gender': 'Prefer not to say'}                # the other control was still filled
    park = next(e for e in logs if e['event'] == 'ats_park')
    assert park['question'] == 'Are you legally authorized to work in India?' and 'RuntimeError' in park['reason']


@pytest.mark.asyncio
async def test_a_control_that_will_not_take_its_answer_blocks_only_that_control(monkeypatch, tmp_path):
    # "Why" is removed from the DOM the moment it is typed into; "notice" next to it is still filled.
    extra = ('<label for="why">Why do you want to work here?<input id="why" type="text" aria-required="true"></label>'
             '<label for="notice">Notice period<input id="notice" type="text" aria-required="true"></label>')
    tail = 'document.getElementById("why").addEventListener("input",e=>e.target.remove());'
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(extra=extra, hydrate_ms=300, tail_script=tail),
        after=lambda page: page.evaluate('({notice: document.getElementById("notice").value, confirmed: !!document.getElementById("application_confirmation")})'))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    assert seen == {'notice': '30 days', 'confirmed': False}


def _ashby_minimal_page(on_submit):
    blocks = [_ashby_text('_systemfield_name', 'Full Name'), _ashby_text('_systemfield_email', 'Email', 'email'),
              '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
              '<input type="file" id="_systemfield_resume" required></div>']
    return ('<div id="form" role="tabpanel">' + ''.join(blocks) + '<button>Submit Application</button></div><script>'
            "[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {" + on_submit + "};</script>")


@pytest.mark.asyncio
@pytest.mark.parametrize('confirmation', [
    '<div class="ashby-application-form-success-container">Done</div>',
    '<p>Your application was successfully submitted.</p>',
    '<h2>Thank you for applying to Acme</h2>',
    '<p>Application submitted</p>'])
async def test_ashby_real_confirmation_markup_counts_as_submitted(monkeypatch, tmp_path, confirmation):
    html = _ashby_minimal_page(f"document.querySelector('#form').innerHTML = {confirmation!r};")
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html)
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)


@pytest.mark.asyncio
async def test_ashby_confirmation_wording_on_a_page_that_still_has_the_form_is_not_a_submission(monkeypatch, tmp_path):
    # The submit button vanishes for a re-render and the description says "Thank you for applying", but the form is still
    # there and a failure banner follows: the wording alone must not be taken for a submission.
    on_submit = ("const b = [...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)); b.remove();"
                 "const d = document.createElement('div'); d.className = 'ashby-application-form-failure-container';"
                 "setTimeout(() => { d.textContent = 'Your application submission was flagged as possible spam.';"
                 "document.querySelector('#form').appendChild(d); }, 300);")
    html = _ashby_minimal_page(on_submit).replace('<div id="form"', '<p>Thank you for applying starts with the form below.</p><div id="form"', 1)
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html)
    assert result.status == SubmitStatus.FAILED, (result.error,)
    assert result.error.startswith('ats_submit_validation_failed') and 'flagged as possible spam' in result.error, (result.error,)


@pytest.mark.asyncio
@pytest.mark.parametrize('banner', [
    '<div class="ashby-application-form-failure-container">Your application submission was flagged as possible spam.</div>',
    '<div role="alert" aria-live="assertive" data-highlight="negative">Your application submission was flagged as possible spam.</div>'])
async def test_ashby_failure_banner_after_click_is_a_validation_failure_carrying_its_text(monkeypatch, tmp_path, banner):
    html = _ashby_minimal_page(f"document.querySelector('#form').insertAdjacentHTML('beforeend', {banner!r});")
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html)
    assert result.status == SubmitStatus.FAILED, (result.error,)
    assert result.error.startswith('ats_submit_validation_failed') and 'flagged as possible spam' in result.error, (result.error,)


@pytest.mark.parametrize('raw,expected', [
    ('flagged as spam', 'flagged as spam'),
    ('flagged\x07 as\x00 spam\x1b[31m\u0085', 'flagged as spam [31m'),
    ('line one\r\nline two\t\ttabbed', 'line one line two tabbed'),
    ('x' * 500, 'x' * 200), ('\x07\x01 ', ''), (None, '')])
def test_banner_text_is_control_free_and_capped(raw, expected):
    from hunt.submit.platforms import _banner_text
    assert _banner_text(raw) == expected


@pytest.mark.asyncio
async def test_ashby_failure_banner_with_control_characters_is_cleaned_before_it_reaches_the_error(monkeypatch, tmp_path):
    on_submit = ("const d = document.createElement('div'); d.className = 'ashby-application-form-failure-container';"
                 "d.textContent = 'Flagged\\u0007 as\\u0000 spam ' + 'z'.repeat(400); document.querySelector('#form').appendChild(d);")
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=_ashby_minimal_page(on_submit))
    assert result.status == SubmitStatus.FAILED, (result.error,)
    prefix = 'ats_submit_validation_failed: '
    assert result.error.startswith(prefix + 'Flagged as spam'), (result.error,)
    assert len(result.error) <= len(prefix) + 200
    assert not any(ord(c) < 32 or 127 <= ord(c) < 160 for c in result.error)


@pytest.mark.asyncio
async def test_ashby_hidden_failure_container_is_not_a_failure(monkeypatch, tmp_path):
    html = _ashby_minimal_page("document.querySelector('#form').innerHTML = '<div class=ashby-application-form-success-container>Done</div>';")
    html = html.replace('<button>Submit', '<div class="ashby-application-form-failure-container" style="display:none">old error</div><button>Submit', 1)
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html)
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [404, 410])
@pytest.mark.parametrize('provider,url', [('ashby', _ASHBY_URL), ('greenhouse', _GH_URL)])
async def test_unhosted_posting_status_is_reported_before_waiting_for_a_form(monkeypatch, tmp_path, provider, url, status):
    async def route(route_):
        await route_.fulfill(status=status, body='<html><body><div id="app"></div></body></html>', content_type='text/html'); return True
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider=provider, url=url, html='', route=route)
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_job_not_hosted', (result.error,)


@pytest.mark.asyncio
async def test_form_that_never_renders_is_unverified_not_a_browser_error(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_FORM_WAIT_MS', 1500)
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html='<div id="app">empty shell</div>')
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_application_form_unverified', (result.error,)


@pytest.mark.parametrize('url,expected', [
    ('https://mastercard.wd1.myworkdayjobs.com/en-US/CorporateCareers/job/Pune/Senior-AI-Engineer_R-294112',
     ('mastercard.wd1.myworkdayjobs.com', 'CorporateCareers', 'R294112')),
    ('https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/Pune-India/Senior-AI-Engineer_R-294103-1/apply',
     ('mastercard.wd1.myworkdayjobs.com', 'CorporateCareers', 'R294103')),
    ('https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/Pune/Senior-AI-Engineer_R294112',
     ('mastercard.wd1.myworkdayjobs.com', 'CorporateCareers', 'R294112')),
    ('https://x.wd5.myworkdayjobs.com/Site/job/Bengaluru/AI-Engineer_JR-12345-2', ('x.wd5.myworkdayjobs.com', 'Site', 'JR12345')),
    ('https://x.wd5.myworkdayjobs.com/Site/job/Bengaluru/AI_JR12345', ('x.wd5.myworkdayjobs.com', 'Site', 'JR12345')),
    ('https://x.wd5.myworkdayjobs.com/Site/job/Bengaluru/Senior-AI-Engineer', None),
    ('https://x.wd5.myworkdayjobs.com/Site/job/Bengaluru/Senior-AI-Engineer_R-12', None)])
def test_workday_requisition_ids_with_a_hyphen_bind_the_posting(url, expected):
    from hunt.submit.platforms import WorkdaySubmitter
    assert WorkdaySubmitter().posting_identity(url) == expected


# ---- Live-run defects of 2026-11-09: Greenhouse phone readback, OCI, certification box, location typeahead, notice period ----

_GH_COUNTRY_SHELL = ('<div class="select-shell"><input class="remix-css-requiredInput" tabindex="-1" aria-hidden="true" '
                     'style="opacity:0;position:absolute;width:300px;height:20px"></div>')
# Typing the number makes the widget pick the country, and the country select's invisible `required` companion input unmounts.
_GH_COUNTRY_UNMOUNTS = ('document.getElementById("phone").addEventListener("input",()=>'
                        'document.querySelectorAll(".remix-css-requiredInput").forEach(x=>x.remove()));')


@pytest.mark.asyncio
@pytest.mark.parametrize('phone_html', [_GH_PHONE_REQ, _GH_PHONE_OPT], ids=['required_phone', 'optional_phone'])
async def test_greenhouse_phone_fill_that_unmounts_an_earlier_input_is_read_back_from_the_phone_itself(monkeypatch, tmp_path, phone_html):
    result, seen, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
        html=_gh_page(extra=_GH_COUNTRY_SHELL + phone_html, hydrate_ms=300, script=_GH_PHONE_POST, tail_script=_GH_COUNTRY_UNMOUNTS),
        after=lambda page: page.evaluate('window.postedPhone'))
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)
    assert seen == '+91 9000000000'      # the number really sits in the phone box (not "cleared" off a neighbour)


@pytest.mark.asyncio
async def test_greenhouse_required_phone_rejected_after_an_input_unmounts_still_fails_and_logs_which_field(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    with capture_logs() as logs:
        result, posted, _ = await _run_hosted(
            monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, phone='+91 9000000000',
            html=_gh_page(extra=_GH_COUNTRY_SHELL + _GH_PHONE_REQ, hydrate_ms=300, tail_script=_GH_COUNTRY_UNMOUNTS + _GH_PHONE_REJECT),
            after=lambda page: page.locator('#application_confirmation').count())
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_field_readback_failed', (result.error,)
    assert posted == 0
    failed = [e for e in logs if e['event'] == 'ats_identity_failed']
    assert failed and failed[0]['reason'] == 'ats_field_readback_failed' and failed[0]['key'] == 'phone' and failed[0]['type'] == 'tel'
    assert 'phone' in failed[0]['label'].lower()
    assert all('9000000000' not in str(e) for e in logs)       # the value is never logged


@pytest.mark.parametrize('question,country,expected', [
    ('Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?', 'india', 'no'),
    ('Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?', 'abroad', 'no'),
    ('Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?', None, 'no'),
    ('Are you a PIO (Person of Indian Origin) cardholder?', None, 'no'),
    ('Do you hold a foreign passport?', 'abroad', 'no'),
    ('Are you a foreign national?', 'india', 'no'),
    ('Are you a foreign national?', 'abroad', 'park'),        # abroad he IS a foreign national
    ('Are you a foreign national?', None, 'park'),
    ('Are you not an OCI cardholder?', 'india', 'park'),     # a negated question is never answered blind
    ('Are you an Indian citizen or OCI holder?', 'india', 'park'),   # he IS an Indian citizen: a compound question is never a blind "No"
    ('Are you an Indian citizen / OCI / PIO?', 'india', 'park'),
    ('Are you a resident, citizen or OCI of India?', 'india', 'park'),
    ('Are you an OCI holder or a foreign national requiring a visa?', 'abroad', 'park'),
    ('Are you an OCI holder or a foreign national requiring a visa?', 'india', 'park'),
    ('Do you hold an Indian passport or OCI?', 'india', 'park'),
    ('Are you a person of Indian origin?', 'india', 'park'),   # descent, not the card: he is of Indian origin
    ('Are you an OCI cardholder?', 'india', 'no'),
    ('Foreign passport number', 'india', None),               # a data field, not a yes/no
    ('Do you hold a valid US passport?', 'abroad', None),
    ('Are you a PIO (Person of Indian Origin)?', 'india', 'park'),          # descent wording without a card: never a blind "No"
    ('Are you a PIO (Person of Indian Origin)?', None, 'park'),
    ('Are you a Person of Indian Origin (PIO) card holder?', None, 'no'),   # the card is named: "No"
    ('Have you ever held a foreign passport?', 'india', 'park'),            # a history fact that is not in his files
    ('Have you applied for OCI?', 'india', 'park'),
    ('Is your OCI card valid?', 'india', 'park'),
    ('Has your OCI card expired or do you plan to renew it?', None, 'park'),
    ('Which foreign passport do you hold?', 'india', None),                 # a data field, not a yes/no
    ('What foreign passport do you hold?', 'abroad', None),
    ('Please specify your foreign passport', None, None)])
def test_oci_pio_and_foreign_passport_questions_are_no(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


# OCI is also Oracle Cloud Infrastructure: a skill question is never answered by the status facts.
@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', [
    'Do you have hands-on experience with OCI (Oracle Cloud Infrastructure)?',
    'Years of experience with OCI',
    'Do you have OCI certification?',
    'Are you proficient in OCI?',
    'How did you hear about OCI?',
    'Describe your experience with Oracle OCI',
    'Have you worked on OCI Compute?',
    'Do you have OCI skills?',
    'Do you hold OCI Architect Associate?',                  # a certification / role with no excluded word
    'Do you hold OCI admin role?',
    'Do you hold OCI Developer Professional?',
    'Have you worked with OCI Kubernetes (OKE)?'])
def test_oci_as_oracle_cloud_infrastructure_is_not_a_status_question(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option, _foreign_holder
    assert not _foreign_holder(question)
    assert _yes_no_fact(question, country) is None
    assert _fixed_option(question, ['Yes', 'No'], country) is None      # the normal path (choice LLM) decides, never a fixed "No"


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', ['Do you hold an OCI?', 'Have you applied for OCI?', 'Are you applied to work with OCI teams?'])
def test_a_bare_hold_or_apply_oci_question_parks_never_a_blind_no(question, country):
    # card or Oracle Cloud Infrastructure credential: unknowable, so neither "No" nor the choice LLM
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'


def test_foreign_passport_beside_a_record_only_fact_still_parks():
    from hunt.submit.platforms import _PARK_QUESTION, _yes_no_fact
    q = 'Do you hold a foreign passport? Also enter your date of birth'
    assert _yes_no_fact(q, 'india') == 'no'
    # the caller excuses only the word "passport": the rest of the question is still tested
    import re
    assert _PARK_QUESTION.search(re.sub(r'passport', ' ', q, flags=re.I))
    assert not _PARK_QUESTION.search(re.sub(r'passport', ' ', 'Do you hold a foreign passport?', flags=re.I))


@pytest.mark.parametrize('question,options', [
    ('Which foreign passport do you hold?', ['USA', 'UK', 'Other']),
    ('Do you hold a foreign passport?', ['Held', 'Not held']),     # a "No" with no Yes/No option to carry it
    ('Are you an OCI cardholder?', ['Citizen', 'Resident'])])
def test_a_status_fact_with_no_matching_option_parks_instead_of_asking_the_llm(question, options):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, options, 'india') == 'park'


def test_oci_question_picks_the_no_option_but_a_record_only_fact_stays_parked():
    from hunt.submit.platforms import _fixed_option, _PARK_QUESTION
    q = 'Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?'
    assert _fixed_option(q, ['Yes', 'No'], 'abroad') == 'No'
    assert _fixed_option(q, ['Yes', 'No'], None) == 'No'
    assert _PARK_QUESTION.search('Passport number')


@pytest.mark.parametrize('label,expected', [
    ('I certify that the facts contained in this application, including my resume and any attachments, are true and complete to the best of my knowledge.', True),
    ('I certify that the facts contained in this application are true and complete to the best of my knowledge, and I understand that any false or misleading statement may result in disqualification or termination of employment.', True),
    ('I hereby declare that the information provided is accurate.', True),
    ('Certification: I confirm the information I have provided is true and correct.', True),
    ('I confirm I have 5 years of Python experience and that the above is true.', False),
    ('I am a US citizen and certify that the facts are true.', False),
    ('I certify that I am authorized to work in the United States and the facts are true.', False),
    ('I certify that I have a degree in Computer Science.', False),
    ('I certify that I am over 18 and the facts are true.', False),
    ('I agree to the privacy policy.', False),                # not a truthfulness certification (the consent path owns it)
    ('I confirm the information is not true.', False),        # a denial is not a certification
    ('I certify that no information provided is accurate.', False),
    ('I certify.', False)])
def test_truthfulness_certification_checkbox_is_recognised_only_when_it_claims_no_other_fact(label, expected):
    from hunt.submit.platforms import _truth_certification
    assert _truth_certification(label) is expected


@pytest.mark.parametrize('location,cities,country', [
    ('Noida, India / NCR / Remote', ['Noida'], 'india'),
    ('Bengaluru, Karnataka, India', ['Bengaluru'], 'india'),
    ('Noida / Gurugram, India', ['Noida', 'Gurugram'], 'india'),
    ('Delhi NCR, India', ['Delhi'], 'india'),
    ('Pune', ['Pune'], 'india'),
    ('NCR / Remote', [], None),
    ('Remote, India', [], 'india'),
    ('', [], None), (None, [], None)])
def test_persona_places_gives_city_like_tokens_only(location, cities, country):
    from hunt.submit.platforms import _persona_places
    assert _persona_places(location) == (cities, country)


@pytest.mark.parametrize('options,expected', [
    (['Immediate', '15 days', '30 days', '60 days', '90 days'], '30 days'),
    (['Immediate', '15-30 days', '30-60 days', '60-90 days'], '15-30 days'),
    (['Immediate', '<= 1 month', '1-2 months', '3 months'], '<= 1 month'),
    (['Immediate', 'Less than 15 days', '15-45 days', '45+ days'], '15-45 days'),
    (['1 month', '2 months', '3 months'], '1 month'),
    (['Less than 30 days', '30 days', 'More than 30 days'], '30 days'),
    (['Up to 30 days', '30-60 days'], 'Up to 30 days'),
    (['Immediate', '2 weeks', '1 month', '2 months'], '1 month'),
    (['Immediate', '0-15 days', '60 days'], None),
    (['Immediate', 'Serving notice', 'More than 30 days'], None),
    (['Immediate', '30 days to 60 days', '60 days to 90 days'], '30 days to 60 days'),   # the second pair is the upper bound
    (['Immediate', '15 days to 30 days', '60 days'], '15 days to 30 days'),
    (['15 days to 20 days', '45 days to 60 days'], None),
    (['Yes', 'No'], None)])
def test_notice_period_options_pick_the_one_that_means_thirty_days(options, expected):
    from hunt.submit.platforms import _notice_option
    assert _notice_option(options) == expected


def test_notice_period_only_applies_to_a_notice_question():
    from hunt.submit.platforms import _fixed_option
    options = ['Immediate', '15-30 days', '30-60 days']
    assert _fixed_option('Notice Period', options, 'india') == '15-30 days'
    assert _fixed_option('What is your notice period?', options, 'abroad') == '15-30 days'
    assert _fixed_option('Please acknowledge the privacy notice', ['Acknowledge/Confirm'], 'india') == 'Acknowledge/Confirm'
    assert _fixed_option('How soon can you start?', options, 'india') is None


_NEW_ASHBY_SCRIPT = """
const loc = document.querySelector('[role=combobox]');
loc.addEventListener('input', () => {
  const box = loc.parentElement.querySelector('.opts'), v = loc.value;
  const none = document.querySelector('#no_' + v.toLowerCase());
  const indiana = document.querySelector('#only_indiana');
  box.innerHTML = v.length > 2 && !none ? '<div role="option">' + v + ', Illinois, United States</div><div role="option">' + v + (indiana ? ', Indiana, United States' : ', Uttar Pradesh, India') + '</div>' : '';
  box.querySelectorAll('[role=option]').forEach(o => o.onclick = () => { loc.value = o.textContent; box.innerHTML = ''; window.locChosen = o.textContent; });
});
const chosen = name => { const r = document.querySelector('input[name="' + name + '"]:checked');
  return r ? document.querySelector('label[for="' + r.id + '"]').textContent : null; };
[...document.querySelectorAll('button')].find(b => /Submit Application/.test(b.textContent)).onclick = () => {
  window.posted = {oci: chosen('oci'), np: chosen('np'), cert: document.querySelector('#cert').checked, loc: window.locChosen || null};
  document.querySelector('#form').innerHTML = '<div class="ashby-application-form-success">Thanks</div>';
};
"""
_CERT = 'I certify that the facts contained in this application, including my resume and any attachments, are true and complete to the best of my knowledge.'


def _ashby_cert(text=_CERT, style='position:absolute;opacity:0', label='<label for="cert">Yes</label>'):
    return (f'<div class="ashby-application-form-field-entry"><label {_ASHBY_REQ}>{text}</label><div>'
            f'<input type="checkbox" id="cert" name="cert" style="{style}">{label}</div></div>')


# A styled label whose middle is a link: the fallback click must land on the label's edge, not follow the link.
_LINKED_LABEL = ('<label for="cert" style="display:block;position:relative;width:300px;height:24px">Yes '
                 '<a id="termslink" href="#terms" onclick="window.linkClicked=true" '
                 'style="position:absolute;left:30px;top:0;width:250px;height:24px;display:block"></a></label>')


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['answers_all', 'second_city', 'fact_checkbox_parks', 'no_city_in_persona_parks', 'no_indian_suggestion_parks',
                                      'zero_size_checkbox', 'label_with_link', 'indiana_is_not_india_parks'])
async def test_ashby_oci_certification_notice_and_current_location(monkeypatch, tmp_path, scenario):
    blocks = [_ashby_text('_systemfield_name', 'Full Name'), _ashby_text('_systemfield_email', 'Email', 'email'),
              '<div class="ashby-application-form-field-entry"><label ' + _ASHBY_REQ + ' for="_systemfield_resume">Resume</label>'
              '<input type="file" id="_systemfield_resume" required></div>',
              _ashby_location().replace('>Location<', '>Current Location<'),
              _ashby_radio('oci', 'Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?', ['Yes', 'No']),
              _ashby_radio('np', 'Notice Period', ['Immediate', '15-30 days', '30-60 days', '60+ days']),
              _ashby_cert('I confirm I have 5 years of Python experience.' if scenario == 'fact_checkbox_parks' else _CERT,
                          'position:absolute;width:0;height:0;opacity:0;pointer-events:none' if scenario in ('zero_size_checkbox', 'label_with_link')
                          else 'position:absolute;opacity:0',
                          _LINKED_LABEL if scenario == 'label_with_link' else '<label for="cert">Yes</label>')]
    marker = {'second_city': '<i id="no_noida"></i>', 'no_indian_suggestion_parks': '<i id="no_noida"></i>',
              'indiana_is_not_india_parks': '<i id="only_indiana"></i>'}.get(scenario, '')
    html = ('<div id="form" role="tabpanel">' + ''.join(blocks) + marker + '<button>Submit Application</button></div><script>' + _NEW_ASHBY_SCRIPT + '</script>')
    persona = {'second_city': 'Noida / Gurugram, India', 'no_indian_suggestion_parks': 'Noida, India / NCR / Remote',
               'no_city_in_persona_parks': 'NCR / Remote'}.get(scenario, 'Noida, India / NCR / Remote')
    result, posted, asked = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html=html, location='Berlin, Germany',
                                              persona_location=persona, after=lambda page: page.evaluate('window.posted ?? null'))
    if scenario in ('answers_all', 'second_city', 'zero_size_checkbox', 'label_with_link'):
        assert result.status == SubmitStatus.SUBMITTED, (result.error,)
        assert posted == {'oci': 'No', 'np': '15-30 days', 'cert': True,
                          'loc': 'Gurugram, Uttar Pradesh, India' if scenario == 'second_city' else 'Noida, Uttar Pradesh, India'}
        assert asked['choice'] == [] and asked['text'] == []        # all fixed facts: the LLM is never asked
    else:
        assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
        assert posted is None and asked['text'] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('suggestions,expected', [
    (['Greater Noida, Uttar Pradesh, India', 'Noida, Uttar Pradesh, India'], 'Noida, Uttar Pradesh, India'),
    (['Greater Noida, Uttar Pradesh, India', 'New Noida, Uttar Pradesh, India'], None),    # a longer name that merely contains the city
    (['Goat Island, Illinois, United States', 'Goan Colony, Karnataka, India'], None),     # "Goa" inside another word
    (['Goa, India'], 'Goa, India')])
async def test_pick_place_needs_the_suggestion_to_start_with_the_city(suggestions, expected):
    from hunt.submit.platforms import HostedATSSubmitter
    city = 'Goa' if 'Goa, India' in suggestions or 'Goat Island, Illinois, United States' in suggestions else 'Noida'

    class Options:
        first = MagicMock(wait_for=AsyncMock())
        async def all_text_contents(self): return suggestions
        def nth(self, n): return MagicMock(click=AsyncMock())
    options = Options()
    node = MagicMock(click=AsyncMock(), fill=AsyncMock(), press_sequentially=AsyncMock())
    form = MagicMock()
    form.page.locator.return_value = options
    form.page.keyboard.press = AsyncMock()
    got = await HostedATSSubmitter()._pick_place(form, node, [city], 'India')
    assert got == expected


_GH_LOCATION_SCRIPT = """
(() => {
  const input = document.getElementById('loc'), shell = input.closest('.select-shell'), menu = shell.querySelector('.menu'),
        single = shell.querySelector('[class*=singleValue]'), companion = shell.querySelector('.remix-css-requiredInput');
  input.addEventListener('input', () => {
    const v = input.value;
    menu.innerHTML = v.length > 2 && !document.querySelector('#no_' + v.toLowerCase()) ?
      '<div role="option" tabindex="-1">' + v + ', Illinois, United States</div><div role="option" tabindex="-1">' + v + ', Uttar Pradesh, India</div>' : '';
    menu.style.display = 'block';
    menu.querySelectorAll('[role=option]').forEach(o => o.addEventListener('click', () => {
      single.textContent = o.textContent; single.style.display = 'block'; companion.value = o.textContent; input.value = '';
      menu.style.display = 'none'; (window.picked = window.picked || {}).loc = o.textContent; }));
  });
})();
"""


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['answers_all', 'second_city', 'no_indian_suggestion_parks'])
async def test_greenhouse_location_city_typeahead_oci_notice_and_certification(monkeypatch, tmp_path, scenario):
    extra = (f'<label><input type="checkbox" id="cert" required>{_CERT}</label>'      # first: a select's invisible companion input overlays what follows it
             + _react_select('loc', 'Location (City)', [])
             + _react_select('q_oci', 'Are you an Overseas Citizen of India (OCI) cardholder holding a foreign passport?', ['Yes', 'No'])
             + _react_select('q_np', 'Notice Period', ['Immediate', '15 days', '30 days', '60 days']))
    marker = '<i id="no_noida"></i>' if scenario != 'answers_all' else ''
    html = _gh_page(extra=extra + marker, hydrate_ms=300) + '<script>' + _RS_SCRIPT + _GH_LOCATION_SCRIPT + '</script>'
    persona = 'Noida / Gurugram, India' if scenario == 'second_city' else 'Noida, India / NCR / Remote'
    result, seen, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html, persona_location=persona,
                                            location='Berlin, Germany', after=lambda page: page.evaluate('window.picked || {}'))
    if scenario == 'no_indian_suggestion_parks':
        assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
        assert 'loc' not in seen
    else:
        assert result.status == SubmitStatus.SUBMITTED, (result.error,)
        assert seen == {'loc': 'Noida, Uttar Pradesh, India' if scenario == 'answers_all' else 'Gurugram, Uttar Pradesh, India',
                        'q_oci': 'No', 'q_np': '30 days'}
        assert asked['choice'] == [] and asked['text'] == []


# ---- Live-run defects of 2026-11-09 (second batch): work-authorization wording, sanctioned countries, silent parks, diagnostics, navigation ----

_BASETEN_AUTH = 'Do you currently have unrestricted work authorization in the United States?'


@pytest.mark.parametrize('question,country,expected', [
    (_BASETEN_AUTH, 'india', 'no'),
    (_BASETEN_AUTH, 'abroad', 'no'),                       # the question names the US: it is about the US whatever the job is
    (_BASETEN_AUTH, None, 'no'),
    ('Are you currently authorized to work in the U.S.?', 'india', 'no'),
    ('Are you currently legally authorised to work in the United Kingdom?', 'india', 'no'),
    ('Do you have valid work authorization for Canada?', 'india', 'no'),
    ('Do you currently have full employment authorisation in Germany?', None, 'no'),
    ('Do you have legal work authorization in the US?', 'india', 'no'),
    ('Do you currently have unrestricted work authorization in India?', 'abroad', 'yes'),
    ('Do you have work authorization in India?', None, 'yes'),
    ('Do you have work authorization in the country where this role is located?', 'india', 'yes'),
    ('Do you have work authorization in the country where this role is located?', None, 'park'),
    # compound, negated, or about a place we cannot vouch for: still parks
    ('Do you have unrestricted work authorization in the US and require sponsorship?', 'india', 'park'),
    ('Do you have work authorization in the US that does not require sponsorship?', 'india', 'park'),
    ('Do you have work authorization in India or the US?', 'india', 'park'),
    ('Do you have work authorization in Atlantis?', 'india', 'park'),
    ('Are you not authorized to work in the U.S.?', 'india', 'park'),
    ("Aren't you authorized to work in the United States?", 'india', 'park'),
    ('Do you have a work authorization document?', 'india', 'park'),
])
def test_yes_no_fact_work_authorization_wording(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


def test_baseten_work_authorization_yesno_picks_no():
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(_BASETEN_AUTH, ['Yes', 'No'], 'india') == 'No'
    assert _fixed_option('Are you currently authorized to work in the U.S.?', ['Yes', 'No'], 'india') == 'No'


_SANCTIONED = ('Please indicate whether you are either a citizen or resident of any of the following countries: '
               'Cuba, Iran, North Korea, Syria or Crimea Region of Ukraine.')


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', [
    _SANCTIONED,
    'Are you a national or resident of Iran, Syria, Cuba or North Korea?',
    'Are you a citizen or resident of Russia, Belarus or Venezuela?',
    'Are you a citizen or national of Cuba/Iran/Syria?',
    'Are you a resident of Cuba and Iran?'])
def test_sanctioned_country_question_is_no(question, country):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == 'no'


@pytest.mark.parametrize('question', [
    'Are you a citizen or resident of India, Cuba or Iran?',                 # India is in the list: he IS a citizen
    'Which country are you a citizen or resident of: Cuba, Iran, Syria?',    # asks WHICH
    'What is your country of citizenship? Cuba, Iran, Syria or Other',
    'Are you NOT a citizen or resident of Cuba, Iran, Syria or North Korea?',  # negated
    'Have you ever been a citizen or resident of Cuba or Iran?',             # a history fact
    'Are you a citizen of Russia?',                                           # one country only: the narrow rule does not apply
    'Are you a U.S. person, or a citizen of Cuba or Iran?',                  # export-control status beside it
    'Are you authorized to work in Cuba or Iran?',
    'Are you or any member of your family a citizen or resident of Cuba, Iran, North Korea or Syria?',   # about other people
    'Do you have any relatives who are residents of Iran or Syria?',
    'Is your employer a resident of Cuba or Iran?',
    'Does your spouse or a parent hold citizenship of Cuba or Iran?',
    'Is any household member a national of Iran or Syria?',
    'Have you resided in Iran or Syria in the last 5 years?',                # a history / time-window fact
    'Did you live in Iran or Syria during the past 3 years?',
    'Have you lived in Cuba or Iran?',
    'Do you plan to relocate to Cuba or Iran, where you would be a resident?'])
def test_sanctioned_country_rule_stays_narrow(question):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, 'india') == 'park'


@pytest.mark.parametrize('options,expected', [
    (['Yes', 'No'], 'No'),
    (['I am a citizen or resident of one of these countries', 'I am not a citizen or resident of any of these countries'],
     'I am not a citizen or resident of any of these countries'),
    (['None of the above', 'Cuba', 'Iran'], 'None of the above'),
    (['Not applicable', 'Yes'], 'Not applicable'),
    (['I am a citizen or resident of one of these countries', 'Prefer not to answer'], 'park'),   # no option that means No
    (['Yes', 'Maybe'], 'park'),
    (['I am not sure', 'Yes', 'No'], 'No'),                       # "not sure" is never the No answer
    (['I am not sure', 'Yes'], 'park'),
    (['I do not know', "Don't know", 'Prefer not to say'], 'park'),
    (['Cuba', 'Iran', 'Syria'], 'park')])
def test_sanctioned_country_option_choice(options, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(_SANCTIONED, options, 'india') == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('options,picked', [
    (['Yes', 'No'], 'No'),
    (['I am a citizen or resident of one of these countries', 'I am not a citizen or resident of any of these countries'],
     'I am not a citizen or resident of any of these countries'),
    (['I am a citizen or resident of one of these countries', 'Prefer not to answer'], None)])
async def test_greenhouse_sanctioned_country_combobox(monkeypatch, tmp_path, options, picked):
    extra = _react_select('q_sanction', _SANCTIONED, options)
    html = _gh_page(extra=extra, hydrate_ms=300) + '<script>' + _RS_SCRIPT + '</script>'
    result, seen, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=html,
                                            after=lambda page: page.evaluate('window.picked || {}'))
    assert asked['choice'] == []                                     # a fixed fact: the choice LLM is never asked
    if picked:
        assert result.status == SubmitStatus.SUBMITTED, (result.error,)
        assert seen == {'q_sanction': picked}
    else:
        assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review'
        assert seen == {}


@pytest.mark.asyncio
async def test_not_ready_form_with_no_blockers_logs_the_required_fields_the_filler_cannot_see(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    # Every control the filler collects gets answered; a required date input is one it never collects.
    extra = ('<label for="why">Why us?<input id="why" aria-required="true"></label>'
             '<label for="start">Earliest start date<input id="start" type="date" required></label>')
    with capture_logs() as logs:
        result, _, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL,
                                             html=_gh_page(extra=extra, hydrate_ms=300))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    review = [e for e in logs if e['event'] == 'ats_manual_review']
    assert review and review[0]['blockers'] == ['Earliest start date [unseen]: required field the filler cannot see'], review
    events = [e for e in asked['events'] if e.get('kind') == 'submit_manual_review']
    assert events and events[0]['payload']['blockers'] == [
        {'question': 'Earliest start date', 'kind': 'unseen', 'reason': 'required field the filler cannot see'}]


@pytest.mark.asyncio
async def test_not_ready_form_with_nothing_to_name_still_logs_a_fallback_blocker(monkeypatch, tmp_path):
    from structlog.testing import capture_logs
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_UNANSWERED_REQUIRED_JS', 'el => []')       # nothing nameable, yet the form is not ready
    extra = ('<label for="why">Why us?<input id="why" aria-required="true"></label>'
             '<label for="start">Earliest start date<input id="start" type="date" required></label>')
    with capture_logs() as logs:
        result, _, asked = await _run_hosted(monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL,
                                             html=_gh_page(extra=extra, hydrate_ms=300))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_required_fields_need_review', (result.error,)
    review = [e for e in logs if e['event'] == 'ats_manual_review']
    assert review and len(review[0]['blockers']) == 1 and 'no empty required field found' in review[0]['blockers'][0], review
    events = [e for e in asked['events'] if e.get('kind') == 'submit_manual_review']
    assert events and events[0]['payload']['blockers'][0]['kind'] == 'unseen'


@pytest.mark.asyncio
async def test_unanswered_required_labels_are_capped_at_ten_labels_of_120_chars():
    from playwright.async_api import async_playwright
    from hunt.submit.platforms import _UNANSWERED_REQUIRED_JS
    fields = ''.join(f'<label for="d{i}">{i}-{"x" * 300}<input id="d{i}" type="date" required></label>' for i in range(14))
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(f'<form>{fields}</form>')
            labels = await page.locator('form').evaluate(_UNANSWERED_REQUIRED_JS)
        finally:
            await browser.close()
    assert len(labels) == 10 and all(0 < len(label) <= 120 for label in labels)


@pytest.mark.asyncio
async def test_greenhouse_resume_readback_failure_keeps_a_screenshot(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_RESUME_READBACK_SECONDS', 1.5)
    result, _, _ = await _run_hosted(
        monkeypatch, tmp_path, provider='greenhouse', url=_GH_URL, html=_gh_page(hydrate_ms=300, resume=_GH_RESUME_GROUP + _GH_COVER_CHIP_GROUP))
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_resume_readback_failed', (result.error,)
    assert result.confirmation_screenshot_path == str(tmp_path / 'proof.png')


@pytest.mark.asyncio
async def test_unverified_application_form_keeps_a_screenshot(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_FORM_WAIT_MS', 1500)
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html='<div id="app">empty shell</div>')
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_application_form_unverified', (result.error,)
    assert result.confirmation_screenshot_path == str(tmp_path / 'proof.png')


@pytest.mark.asyncio
async def test_a_failing_screenshot_never_hides_the_failure_reason(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_FORM_WAIT_MS', 1500)

    async def boom(*args, **kwargs):
        raise OSError('disk full')
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html='<div id="app">empty shell</div>',
                                     shot=boom)
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_application_form_unverified', (result.error,)
    assert result.confirmation_screenshot_path is None


def test_navigation_retry_pause_is_long_enough_for_a_slow_machine():
    from hunt.submit import platforms
    assert platforms._GOTO_RETRY_SECONDS >= 3


@pytest.mark.asyncio
@pytest.mark.parametrize('abort', ['namenotresolved', 'connectionreset', 'timedout'])
async def test_navigation_error_is_retried_once_before_failing(monkeypatch, tmp_path, abort):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_GOTO_RETRY_SECONDS', 1)
    calls = []

    async def route(route_):
        calls.append(route_.request.url)
        if len(calls) == 1:
            await route_.abort(abort); return True               # the first hop: a transient network error
        return False
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL,
                                     html=_ashby_minimal_page("document.querySelector('#form').innerHTML = "
                                                              "'<div class=\"ashby-application-form-success-container\">Done</div>';"),
                                     route=route)
    assert len(calls) >= 2
    assert result.status == SubmitStatus.SUBMITTED, (result.error,)


@pytest.mark.asyncio
async def test_navigation_error_that_persists_fails_after_exactly_one_retry(monkeypatch, tmp_path):
    from hunt.submit import platforms
    monkeypatch.setattr(platforms, '_GOTO_RETRY_SECONDS', 1)
    calls = []

    async def route(route_):
        calls.append(route_.request.url)
        await route_.abort('namenotresolved'); return True
    result, _, _ = await _run_hosted(monkeypatch, tmp_path, provider='ashby', url=_ASHBY_URL, html='', route=route)
    assert result.status == SubmitStatus.FAILED and result.error == 'ats_browser_error:Error', (result.error,)
    assert len(calls) == 2


# ---- Allow-listed work-authorization and sanctioned-country answers (2026-11-09): anything that could be untrue parks ----

_PARK_NEVER_AUTO = [
    'Are you not eligible to work in India?',
    'Are you ineligible to work in India?',
    'Do you not have the right to work in India?',
    'Do you lack the right to work in India?',
    'Are you not legally permitted to work in India?',
    "Don't you have the right to work in India?",
    'Please confirm that you do NOT have the right to work in India',
    'Is there anything that prevents you from being legally authorized to work in India?',
    'Is there any reason you cannot be authorized to work in India?',
    'Are you un-authorized to work in India?',
    'Are you authorised to work in India? If not, explain.',
    'Are you authorized to work in India only on a student visa?',
    'Are you eligible to work in India on an H-1B?',
    'Within the last five years, were you a resident of Iran or Syria?',
    'Were you a citizen or resident of Iran or Syria at any time since 2020?',
    'Was your previous residence in Iran or Syria?',
    'Is your father a citizen of Cuba or Iran?',
    'Are your dependents citizens of Cuba or Iran?',
    'Do you have any business partners who are citizens or residents of Iran or Syria?',
    'Are you acting on behalf of a citizen or resident of Iran or Syria?',
    'Are you legally authorized to work in India, and are you a citizen or resident of Iran or Syria?',
    'Were you born in Iran or Syria?',
    'Are you located in Iran or Syria?',
]


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', _PARK_NEVER_AUTO)
def test_unsafe_authorization_and_sanction_wording_parks_never_auto(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'     # and never left to the choice LLM


@pytest.mark.parametrize('question,country,expected', [
    ('Are you legally authorized to work in India?', 'abroad', 'yes'),
    ('Are you currently authorized to work in the U.S.?', 'india', 'no'),
    ('Do you currently have unrestricted work authorization in the United States?', 'india', 'no'),
    ('Are you authorized to work in the United States without sponsorship?', 'india', 'park'),
    ('Are you authorized to work in the United States without the need for visa sponsorship?', 'india', 'park'),
    ('Please indicate whether you are authorized to work in India', 'abroad', 'yes'),
    ('Please confirm if you are eligible to work in the United Kingdom', 'india', 'no'),
    ('Do you have the right to work in India?', None, 'yes'),
    ('Are you legally permitted to work in Germany?', 'india', 'no'),
    ('Are you permitted to work in India?', 'india', 'yes'),
    # one named country, but an extra clause or a second country: parks
    ('Are you authorized to work in India or the United States?', 'india', 'park'),
    ('Are you authorized to work in the US and the UK?', 'india', 'park'),
    ('Are you authorized to work in India and also able to relocate?', 'india', 'park'),
    ('Are you authorized to work in India without a visa?', 'india', 'park'),
    ('Are you authorized to work in India on a temporary basis?', 'india', 'park'),
    ('Are you authorized to work in India (any status)?', 'india', 'park'),
    ('Are you authorized to work in India with sponsorship?', 'india', 'park'),
    ('I am authorized to work in India', 'india', 'park'),
    ('Are you permitted to work in the Cuba or Iran?', 'india', 'park'),
])
def test_plain_authorization_questions_still_answer(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question', [
    _SANCTIONED,
    'Please indicate whether you are a citizen or resident of Cuba, Iran, North Korea or Syria.',
    'Are you either a citizen or national of Iran or Syria?',
])
def test_plain_sanctioned_country_question_is_no(question):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, 'india') == 'no'


@pytest.mark.parametrize('question', [
    'Are you currently a citizen or resident of Iran or Syria and based remotely?',
    'Are you a citizen or resident of Iran or Syria from birth?',
    'Are you a former resident of Iran or Syria?',
    'Are you a citizen of Iran or Syria through descent?',
    'Are you a resident of Iran or Syria, or do you have ties to either?',
    'Are you or your spouse a citizen or resident of Iran or Syria?',
    'Are you an affiliate of a company in Iran or Syria?',
    'Are you a customer or client of an entity in Iran or Syria?',
    'Is anyone in your household a resident of Iran or Syria?',
    'Do you travel to Iran or Syria?',
    'Has your connection to Iran or Syria ended?',
    'Are you a resident of Iran or Syria since last year?',
    'Do you live in Iran or Syria and work remotely?',
    'Where are you a citizen or resident: Iran or Syria?',
])
def test_sanctioned_country_wording_with_extra_subject_or_time_parks(question):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, 'india') == 'park'


@pytest.mark.parametrize('question', ['Are you a citizen of Iran or Syria?', 'Where were you born: Iran or Syria?',
                                      'Any ties to Cuba, Iran or Syria?', 'Which of Iran or Syria have you visited?'])
def test_any_question_naming_two_sanctioned_countries_never_reaches_the_llm(question):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, 'india') in ('park', 'no')
    assert _yes_no_fact(question, 'india') is not None
    assert _fixed_option(question, ['Yes', 'No'], 'india') in ('park', 'No')


@pytest.mark.parametrize('options,expected', [
    (['No idea', 'No'], 'No'),
    (['no.', 'Yes'], 'no.'),
    (['No idea'], 'park'),
    (['No, but I have family there', 'Yes'], 'park'),
    (['I am not a citizen, but I am a resident of one of these', 'Yes'], 'park'),
    (['I am no longer a citizen or resident of any of these countries', 'Yes'], 'park'),
    (['None of the above', 'Yes'], 'None of the above'),
    (['Not applicable', 'Yes'], 'Not applicable'),
    (['I am not a citizen nor resident of the listed countries', 'Yes'], 'park'),     # only the exact sentence is taken
    (['I am not a citizen or resident of any of these countries.', 'Yes'], 'I am not a citizen or resident of any of these countries.'),
    (['I am not a citizen or resident of any of these countries, except Cuba', 'Yes'], 'park'),
    (['None of the above, I prefer not to say', 'Yes'], 'park'),
    (['Yes', 'Prefer not to say'], 'park'),
])
def test_sanctioned_option_picker_is_exact_or_parks(options, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(_SANCTIONED, options, 'india') == expected


# ---- Round 2 review: the work-authorization country slot is an allow-list, a lead-in question parks, options and sanction nouns are strict ----

_COUNTRY_SLOT_PARKS = [
    'Are you authorized to work in countries outside India?',
    'Are you authorized to work in locations outside India?',
    'Are you authorized to work in India as a foreign national?',
    'Are you authorized to work in India as a dependent?',
    'Are you authorized to work in India as an OCI holder?',
    'Are you authorized to work in India as a permanent resident?',
    'Are you authorized to work in India as a green card holder?',
    'Are you authorized to work in India with a green card?',
    'Are you authorized to work in India with a work permit?',
    'Are you authorized to work in India on an employment pass?',
    'Are you authorized to work in India under TN status?',
    'Are you authorized to work in India under a Blue Card?',
    'Are you authorized to work in India for a foreign employer?',
    'Are you authorized to work in the country where you were born?',
    'Are you authorized to work in the country of your birth?',
    'Are you authorized to work in the country where your family lives?',
    'Are you authorized to work in the country where you studied?',
    'Are you authorized to work in your home country?',
    'Are you authorized to work in the country of your citizenship?',
    'Are you authorized to work in the country of your nationality?',
    'Are you authorized to work in the above locations?',
    'Are you authorized to work in the locations listed?',
    'Are you authorized to work in these locations?',
    'Are you authorized to work in all of these locations?',
    'Are you authorized to work in another country?',
    'Are you authorized to work in a different country?',
    'Are you authorized to work in any other country?',
    'Are you authorized to work beyond India?',
    'Do you have work authorization in countries outside India?',
    'Do you have the right to work in your home country?',
    'Are you authorized to work in the us?',
]


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', _COUNTRY_SLOT_PARKS)
def test_authorization_country_slot_is_an_allow_list(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'


@pytest.mark.parametrize('lead', [
    'Have you been convicted of a felony?', 'Have you ever been terminated from a job?', 'Do you have a disability?',
    'Are you related to an employee of the company?', 'DO YOU WANT TO JOIN US?'])
@pytest.mark.parametrize('country', ['india', 'abroad', None])
def test_authorization_after_an_unrelated_lead_in_question_parks(lead, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    question = f'{lead} Are you authorized to work in India?'
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'


@pytest.mark.parametrize('question,country,expected', [
    ('Are you authorized to work in India?', 'abroad', 'yes'),
    ('Are you authorized to work in the U.S.?', 'india', 'no'),
    ('Are you authorized to work in the US?', 'india', 'no'),
    ('Are you authorized to work in the United Kingdom?', 'india', 'no'),
    ('Are you authorized to work in the country in which the job is located?', 'india', 'yes'),
    ('Are you authorized to work in the country where this role is located?', 'abroad', 'no'),
    ('Are you authorized to work in the country in which the job you are applying for is located?', 'india', 'yes'),
    ('Are you authorized to work in the country in which you currently reside?', 'abroad', 'park'),   # not an enumerated place
    ('Are you authorized to work in the country where you live?', 'abroad', 'park'),
    ('Please confirm whether you are authorized to work in India', 'abroad', 'yes'),
    ('Do you have the right to work in Bengaluru?', 'abroad', 'yes'),
])
def test_authorization_allow_list_still_answers_named_places(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


_AUTH_INDIA = 'Are you legally authorized to work in India?'


@pytest.mark.parametrize('options', [
    ['Yes, I need sponsorship', 'Yes, I am authorized'],
    ['Yes, with sponsorship', 'No'],
    ['Yes, but only on a visa', 'No'],
    ['Yep', 'Nope'],
])
def test_work_status_option_picker_never_guesses(options):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(_AUTH_INDIA, options, 'india') == 'park'


def test_work_status_us_question_with_no_matching_option_parks():
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option('Are you authorized to work in the United States?', ['Yes', 'Nope'], 'india') == 'park'


@pytest.mark.parametrize('question,options,expected', [
    (_AUTH_INDIA, ['Yes, I am authorized to work in India', 'No, I am not'], 'park'),     # round 3: only an option that IS "Yes" / "No"
    (_AUTH_INDIA, ['Yes', 'No'], 'Yes'),
    (_AUTH_INDIA, ['No', 'Yes.'], 'Yes.'),
    ('Will you require sponsorship to work in the US?', ['Yes, I will require sponsorship', 'No, I will not'], 'park'),
    ('Will you require sponsorship to work in the US?', ['Yes', 'No'], 'Yes'),
    ('Are you authorized to work in the United States without sponsorship?', ['Yes, without sponsorship', 'No, I do not'], 'park'),
])
def test_work_status_option_picker_takes_only_an_exact_yes_or_no(question, options, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, options, 'india') == expected


def test_work_status_option_with_a_qualifier_the_question_never_used_parks():
    from hunt.submit.platforms import _fixed_option
    # fact is "no" (not authorized in the US); the only "No..." option adds "I need sponsorship", which the question never asked
    assert _fixed_option('Are you authorized to work in the United States?', ['Yes', 'No, I need sponsorship'], 'india') == 'park'


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', [
    'Are you an Iranian or Syrian national?',
    'Are you a resident of Cuba?',
    'Are you a resident of Cuba and India?',
    'Do you reside in Cuba?',
    'Are you a Cuban citizen?',
    'Are you a North Korean national?',
])
def test_one_sanctioned_name_beside_a_status_word_parks(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'


def test_a_sanctioned_demonym_with_no_status_word_is_not_a_work_status_question():
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact('Do you have experience with Russian-language content?', 'india') is None


# ---- Round 3: strict allow-list, park by default (2026-11-09) ----

@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', [
    # the labels the reviewers listed, in authorization and sponsorship form
    'Are you authorized to work outside India?',
    'Will you require sponsorship to work in countries outside India?',
    'Are you a foreign national authorized to work in India?',
    'Do you require visa sponsorship as a foreign national?',
    'Do you require sponsorship for a dependent visa?',
    'Are you authorized to work in India as a dependent of a visa holder?',
    'Will you need sponsorship to work in India as an OCI?',
    'Do you hold OCI and are you authorized to work in India?',
    'Do you hold a green card?',
    'Are you authorized to work in India on a green card?',
    'Do you have a work permit for India?',
    'Are you authorized to work in your home country?',
    'Do you have the right to work in your country of birth?',
    'Are you authorized to work in the country of your citizenship?',
    'Are you authorized to work in the locations listed?',
    'Are you authorized to work in any of the listed locations?',
    'Have you been convicted of a felony? Are you authorized to work in India?',
    'Have you been convicted of a felony? Will you require visa sponsorship?',
    'Do you hold any citizenship of Iran, Syria?',
    'Will you require sponsorship if you are a citizen of Iran or Syria?',
    'Will you require sponsorship in order to work in India?',
    'Are you entitled to work in India?',
    'Are you able to work in India?',
    'Are you legally able to work in India?',
    'Are you authorized to work in IN?',                                   # Indiana, not India
    'Are you authorized to work in the us?',
    'Are you authorized to work in India and the United States?',
    'Do you require sponsorship to work in India or the US?',
    'Do you not require sponsorship?',
    'Do you need a work visa?',
])
def test_round3_everything_outside_the_templates_parks(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'     # never None: the choice LLM never decides a work-status fact


@pytest.mark.parametrize('country', ['india', 'abroad', None])
@pytest.mark.parametrize('question', [
    'Are you an Iranian or Syrian national?',
    'Are you a resident of Cuba?',
    'Are you Iranian?',
    'Do you hold any citizenship of Iran, Syria?',
    'Do you reside in Iran or Syria?',
    'Do you reside in, or hold citizenship of, Sudan or Syria?',
    'Do you live in Cuba or North Korea?',
    'Are you a citizen or resident of Cuba, Iran, Narnia?',          # a name that is not a sanctioned country
    'Are you a citizen or resident of Cuba, Iran, India?',
    'Are you a citizen or resident of Cuba?',                         # a list needs two names
    'Are you a citizen or resident of Cuba, Iran and also a US person?',
    'Have you been convicted of a felony? Are you a citizen or resident of Cuba, Iran?',
    'Are you a Crimean resident?',
])
def test_round3_sanction_labels_outside_the_template_park(question, country):
    from hunt.submit.platforms import _yes_no_fact, _fixed_option
    assert _yes_no_fact(question, country) == 'park'
    assert _fixed_option(question, ['Yes', 'No'], country) == 'park'
    assert _fixed_option(question, ['Yes', 'No', 'None of the above'], country) == 'park'


@pytest.mark.parametrize('question,options,country,expected', [
    ('Are you legally authorized to work in India?', ['Yes, as a U.S. citizen', 'No'], 'india', 'park'),
    ('Are you legally authorized to work in India?', ['Yes', 'Nope'], 'india', 'Yes'),
    ('Are you legally authorized to work in the United States?', ['Yes', 'Nope'], 'india', 'park'),
    ('Will you require visa sponsorship to work in the United States?', ['Yes (I will)', 'No'], 'india', 'park'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Yes', 'Nope'], 'india', 'park'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Yes', 'No'], 'india', 'No'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Cuba', 'Iran'], 'india', 'park'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Yes', 'None of the above'], 'india', 'None of the above'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Yes', 'Not applicable'], 'india', 'Not applicable'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?',
     ['Yes', 'I am not a citizen or resident of any of these countries'], 'india', 'I am not a citizen or resident of any of these countries'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', ['Yes', 'None of the above, thanks'], 'india', 'park'),
])
def test_round3_option_picker_takes_only_an_exact_option_else_parks(question, options, country, expected):
    from hunt.submit.platforms import _fixed_option
    assert _fixed_option(question, options, country) == expected


@pytest.mark.parametrize('question,country,expected', [
    ('Are you legally authorized to work in India?', 'india', 'yes'),
    ('Are you legally authorized to work in India?', 'abroad', 'yes'),
    ('Are you legally authorized to work in India? *', None, 'yes'),
    ('Please confirm whether you are legally authorized to work in India (required)', None, 'yes'),
    ('You are eligible to work in India', None, 'yes'),
    ('Do you have the legal right to work in India?', None, 'yes'),
    ('Do you have authorization to work in Bengaluru?', None, 'yes'),
    ('Are you legally authorized to work in the country where this role is located?', 'india', 'yes'),
    ('Are you legally authorized to work in the country where this role is located?', 'abroad', 'no'),
    ('Are you legally authorized to work in the country where this role is located?', None, 'park'),
    ('Will you require visa sponsorship to work in the United States?', 'india', 'yes'),
    ('Will you require visa sponsorship to work in the United States?', 'abroad', 'yes'),
    ('Will you require visa sponsorship to work in India?', 'abroad', 'no'),
    ('Do you now or in the future require sponsorship to work in the UK?', None, 'yes'),
    ('Do you require sponsorship to work in the U.S.?', None, 'yes'),
    ('Will you now or in the future require sponsorship?', 'india', 'no'),
    ('Will you now or in the future require sponsorship?', 'abroad', 'yes'),
    ('Will you now or in the future require sponsorship?', None, 'park'),
    ('Would you need visa sponsorship to work in Canada?', 'india', 'yes'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', 'india', 'no'),
    ('Are you a citizen or resident of Cuba, Iran, North Korea, Syria?', None, 'no'),
    ('Are you a national or resident of Iran / Syria?', None, 'no'),
    ('Please indicate if you are a citizen of Cuba, Iran, or Syria?', 'abroad', 'no'),
])
def test_round3_true_positives_of_the_allow_list(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('label', [
    'Is your spouse an OCI cardholder?',
    'Does your spouse hold a foreign passport?',
    'Do your parents hold OCI cards?',
    'Does your employer hold a foreign passport?',
    'Is your spouse a foreign national?',
    'Do you have an immediate family member who is a foreign national?',
])
@pytest.mark.parametrize('country', ['india', 'abroad', None])
def test_third_party_holder_questions_park(label, country):
    from hunt.submit.platforms import _fixed_option, _yes_no_fact
    assert _yes_no_fact(label, country) == 'park'
    assert _fixed_option(label, ['Yes', 'No'], country) == 'park'


def test_own_oci_question_still_answers_no():
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact('Are you an OCI cardholder?', 'india') == 'no'


@pytest.mark.parametrize('label,country,expected', [
    ('Will you now or at any point in the future require sponsorship for work authorization in the United States? (i.e. H1-B, TN, OPT)', 'abroad', 'yes'),
    ('Will you now or at any point in the future require sponsorship for work authorization in the United States? (i.e. H1-B, TN, OPT)', 'india', 'yes'),
    ('Will you now or in the future require sponsorship for employment visa status in the US?', None, 'yes'),
    ('Will you now or at any point in the future require sponsorship? (e.g. H-1B)', 'abroad', 'yes'),
    ('Will you now or at any point in the future require sponsorship? (e.g. H-1B)', None, 'park'),
    ('Will you now or at any point in the future require sponsorship for work authorization in the United States? (i.e. only for 6 months)', 'abroad', 'park'),
    ('Do you have the appropriate work authorization for this role?', 'abroad', 'no'),  # now a template (bare form, job country)
])
def test_standard_us_sponsorship_wording_answers(label, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(label, country) == expected


# --- Template variants for the frequent verbatim wordings (park-cluster mining, 2026-11-09) ---------------------------------------
# Each verbatim label (true positives) resolves by job country: India -> authorised / no sponsorship, abroad -> the reverse, unknown -> park.
_SPONSOR_VARIANTS = [
    'Will you now or will you in the future require employment visa sponsorship?',
    'Will you now, or in the future, require employment-based visa sponsorship?',
    'Will you now or in the future require work-based visa sponsorship?',
    'Do you, now or in the future, require a work permit, visa, or additional right to work support for the country where you are applying to work?',
    'Do you now or in the future require a work permit, visa or additional right to work support?',
    'Will you now or at any point in the future require employment visa sponsorship? *',
]
_AUTH_VARIANTS = [
    'Do you have the appropriate work authorization for this role?',
    'Do you have the appropriate work authorization?',
    'Are you legally authorized to work in the country where this role is located, for any employer?',
    'Are you legally authorized to work in the country where this role is located?',
]


@pytest.mark.parametrize('question', _SPONSOR_VARIANTS)
@pytest.mark.parametrize('country,expected', [('india', 'no'), ('abroad', 'yes'), (None, 'park')])
def test_sponsorship_wording_variants_resolve_by_job_country(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question,country,expected', [
    # An enumerated place wins over the job country; the unknown job country does not matter then.
    ('Will you now or will you in the future require employment visa sponsorship in the United States?', None, 'yes'),
    ('Will you now or will you in the future require employment visa sponsorship in the United States?', 'india', 'yes'),
    ('Will you now or will you in the future require employment visa sponsorship in India?', 'abroad', 'no'),
    ('Do you, now or in the future, require a work permit, visa, or additional right to work support for the United Kingdom?', None, 'yes'),
    ('Do you, now or in the future, require a work permit, visa, or additional right to work support in India?', 'abroad', 'no'),
])
def test_sponsorship_wording_variants_with_enumerated_place(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question', _AUTH_VARIANTS)
@pytest.mark.parametrize('country,expected', [('india', 'yes'), ('abroad', 'no'), (None, 'park')])
def test_authorization_wording_variants_resolve_by_job_country(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question,country,expected', [
    ('Are you legally authorized to work in India, for any employer?', 'abroad', 'yes'),
    ('Are you legally authorized to work in the United States for any employer?', 'india', 'no'),
    ('Are you legally authorized to work in the United States for any employer?', None, 'no'),
])
def test_for_any_employer_suffix_keeps_the_enumerated_place(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


# Near misses: anything past the template (another person, a second condition, a place that is not enumerated, a different
# subject) must park for every job country, never fall through to a guess.
@pytest.mark.parametrize('question', [
    'Will you now or will you in the future require employment visa sponsorship for your spouse?',
    'Will you now or will you in the future require employment visa sponsorship, and are you a US citizen?',
    'Will you now or will you in the future require employment visa sponsorship in the United States or Canada?',
    'Will you now or will you in the future require employment visa sponsorship to relocate your family?',
    'Will you now or will you in the future require employment visa sponsorship in the future?',
    'Will you now or will you in the future require sponsorship for a green card?',
    'Do you, now or in the future, require a work permit, visa, or additional right to work support for a family member?',
    'Do you, now or in the future, require a work permit, visa, or additional right to work support for the country where you are applying to work or study?',
    'Do you, now or in the future, require a work permit, visa, or additional right to work support for the country where your spouse works?',
    'Do you, now or in the future, require a work permit or a visa or a laptop?',
    'Do you have the appropriate work authorization for your spouse?',
    'Do you have the appropriate work authorization for this role in the UK and the US?',
    'Do you have the appropriate work authorization documents for this role?',
    'Do you have the appropriate work authorization for this role, and will you need sponsorship?',
    'Are you legally authorized to work in the country where this role is located, for any employer, without sponsorship?',
    'Are you legally authorized to work in the country where your spouse is located, for any employer?',
    'Are you legally authorized to work in the country where this role is located, for any employer and your family?',
    'Are you legally authorized to work in the country where this role is located or in the EU?',
    'Is your spouse legally authorized to work in the country where this role is located, for any employer?',
])
@pytest.mark.parametrize('country', ['india', 'abroad', None])
def test_work_status_template_near_misses_park(question, country):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == 'park'


@pytest.mark.parametrize('question,expected', [
    ('Link to your Github profile', 'GH'), ("GitHub (we'll need this for the SuperDay)", 'GH'), ('GitHub', 'GH'),
    ('Github Profile *', 'GH'), ('Your GitHub URL', 'GH'),
    ('Do you have a GitHub profile?', ''), ('GitHub link of your manager', ''), ('Link to your GitHub repo for this project', ''),
    ("Link to your Github profile's best repo", ''), ('Share a link to code or a demo', ''),
    ('GitHub (a repo you are proud of)', ''), ('GitHub (link to your best project)', ''), ('GitHub (organization)', ''),
    ('GitHub (optional)', 'GH'), ('GitHub (required)', 'GH'),
])
def test_github_field_is_his_configured_profile_only(question, expected):
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    settings = SimpleNamespace(applicant_phone='PHONE', applicant_linkedin_url='LI', applicant_github_url='GH')
    assert _contact_answer(question, 'text', settings) == expected


# Routing through the template-first path: label shapes around the templates, true positives for each new fragment, and negation near misses.
@pytest.mark.parametrize('question,country,expected', [
    ('Please confirm whether you will now or in the future require employment visa sponsorship?', 'abroad', 'park'),  # "you will" order is no template: parks
    ('Will you now or in the future require employment visa sponsorship? (required)', 'india', 'no'),
    ('Will you now or at any time in the future require sponsorship? *', 'abroad', 'yes'),
    ('Would you need visa sponsorship to work in the United States?', 'india', 'yes'),
    ('Will you need sponsorship?', 'india', 'no'),
    ('Will you need sponsorship?', None, 'park'),
    ('Do you have the required work authorization for this role?', 'india', 'yes'),
    ('Do you have the necessary work authorization?', 'abroad', 'no'),
    ('Do you have the proper employment authorization for this position?', 'india', 'yes'),
    ('Do you have the proper employment authorization for this position?', None, 'park'),
])
def test_template_first_routing_label_shapes(question, country, expected):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == expected


@pytest.mark.parametrize('question', [
    'Do you now or in the future not require sponsorship?',
    'Will you not now or in the future require employment visa sponsorship?',
    'Do you not require sponsorship now or in the future?',
    'Will you no longer require sponsorship?',
    'Will you now or at any point in the future require sponsorship, or not?',
    'Do you not have the appropriate work authorization for this role?',
])
@pytest.mark.parametrize('country', ['india', 'abroad', None])
def test_work_status_negation_near_misses_park(question, country):
    from hunt.submit.platforms import _yes_no_fact
    assert _yes_no_fact(question, country) == 'park'


def test_github_field_parks_when_no_github_url_is_configured():
    from types import SimpleNamespace
    from hunt.submit.platforms import _contact_answer
    unset = SimpleNamespace(applicant_phone='P', applicant_linkedin_url='L', applicant_github_url='')
    assert _contact_answer('Link to your Github profile', 'text', unset) == ''
    assert _contact_answer('Link to your Github profile', 'text', SimpleNamespace(applicant_phone='P', applicant_linkedin_url='L')) == ''
