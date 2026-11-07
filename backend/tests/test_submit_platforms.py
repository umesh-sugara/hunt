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
                    result=await asyncio.wait_for(task,3)
                    assert result.status==(SubmitStatus.CAPTCHA if scenario=='otp' else SubmitStatus.FAILED)
                    if scenario in ('wrong_posting','field_redirect'):assert result.error=='ats_redirect_unsupported'
                    if scenario == 'native_context_unrelated':
                        assert result.error == 'ats_browser_error:Error'
                        assert result.submission_certainty == 'unknown'
                    else:
                        assert not await page.locator('input[type="file"]').evaluate_all('els => els.some(el => el.files.length)')
                else:
                    await asyncio.wait_for(handoff.wait(),3)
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
