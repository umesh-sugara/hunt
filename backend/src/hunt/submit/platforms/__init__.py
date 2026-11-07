"""Per-platform submitters, including anonymous hosted ATS forms."""
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
import asyncio
import re

from hunt.submit.platforms.base import PlatformSubmitter, SubmitResult, take_confirmation_screenshot
from hunt.submit.models import SubmitStatus


def hosted_ats_platform(url: str) -> str | None:
    """Exact hosted domains only; provenance cannot authorize another host."""
    if not isinstance(url, str) or any(ord(c) < 33 or ord(c) == 127 for c in url):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None or parsed.port is not None:
            return None
        if re.fullmatch(r'[a-z0-9][a-z0-9-]*\.wd[0-9]+\.myworkdayjobs\.com', parsed.hostname or ''):
            return 'workday'
        return {
            'boards.greenhouse.io': 'greenhouse', 'job-boards.greenhouse.io': 'greenhouse',
            'job-boards.eu.greenhouse.io': 'greenhouse',
            'jobs.lever.co': 'lever', 'jobs.eu.lever.co': 'lever',
            'jobs.ashbyhq.com': 'ashby',
        }.get(parsed.hostname)
    except ValueError:
        return None


# Every visible required control is valid/filled and no Ashby required question lacks a control.
_READY_JS = """el =>
[...el.querySelectorAll('input,select,textarea')].filter(field => field.getClientRects().length && !field.disabled)
.every(field => field.checkValidity()) &&
[...el.querySelectorAll('[aria-required="true"]')]
.filter(field => field.getClientRects().length && !field.disabled)
.every(field => field.type==='checkbox' || field.getAttribute('role')==='checkbox'
    ? field.checked || field.getAttribute('aria-checked')==='true'
    : !!String(field.value || field.querySelector('input')?.value || '').trim()) &&
![...el.querySelectorAll('.ashby-application-form-question-title[class*="_required_"]')]
    .some(label => !label.control)"""

# Free-text questions answered from fixed outward quotes (D:/hunt/CLAUDE.md), never by the LLM.
_FIXED_ANSWERS = (
    (re.compile(r'notice', re.I), '30 days'),
    (re.compile(r'expect\w*.*(ctc|salary|compensation|pay)|(ctc|salary|compensation|pay).*expect', re.I), '35 LPA'),
    (re.compile(r'current.*(ctc|salary|compensation|pay)', re.I), '22 LPA CTC'),
)
# Facts not in the persona or identity/secret fields: leave unanswered so the job is parked.
_PARK_QUESTION = re.compile(r'phone|mobile|whatsapp|password|passport|aadhaar|\bpan\b|ssn|social security|date of birth|\bdob\b', re.I)
_EVASIVE_ANSWER = re.compile(r"not available|don't have|do not have|cannot provide|\bn/a\b|not sure", re.I)


class HostedATSSubmitter(PlatformSubmitter):
    """Fill known identity fields and exact PDF; hand final submit to a human unless ATS auto-submit is on."""
    platform_name = 'hosted_ats'
    success_selector = ''

    def posting_identity(self, url):
        if hosted_ats_platform(url) != self.platform_name:
            return None
        parsed = urlsplit(url)
        parts = [x for x in parsed.path.split('/') if x]
        if self.platform_name == 'greenhouse':
            if len(parts) == 3 and parts[1] == 'jobs':
                return (parts[0],parts[2])
            query = parse_qs(parsed.query)
            if parsed.path == '/embed/job_app' and len(query.get('for',[])) == len(query.get('token',[])) == 1:
                return (query['for'][0],query['token'][0])
            return None
        if len(parts) >= 2 and (len(parts) == 2 or parts[2] in ('apply','application','thanks')):
            return tuple(parts[:2])
        return None

    async def _answer_required(self, form, *, job, artifact, persona) -> bool:
        """Fill required empty free-text questions; False (fill nothing) if any one can't be answered honestly."""
        questions = await form.evaluate(r"""el => [...el.querySelectorAll('input,textarea')]
            .filter(f => f.getClientRects().length && !f.disabled && !f.readOnly
                && ['text','textarea','url','number',''].includes(f.type)
                && (f.required || f.getAttribute('aria-required')==='true') && !String(f.value||'').trim())
            .map((f,i) => { f.setAttribute('data-hunt-q', String(i));
                const label = [...(f.labels||[])].map(x => x.textContent).join(' ') || f.getAttribute('aria-label')
                    || f.placeholder || '';
                return label.replace(/\*/g,'').replace(/\s+/g,' ').trim(); })""")
        if not questions or any(not q or _PARK_QUESTION.search(q) for q in questions):
            return False
        answers = {}
        open_questions = []
        for q in questions:
            fixed = next((value for pattern, value in _FIXED_ANSWERS if pattern.search(q)), None)
            if fixed: answers[q] = fixed
            else: open_questions.append(q)
        if open_questions:
            from hunt.submit.screening_qa import answer_questions, _CANNED_FALLBACK
            generated = await answer_questions(persona=persona, resume=artifact.resume, jd_title=job.title,
                jd_company=job.company, jd_description=job.description, questions=open_questions)
            for q in open_questions:
                value = (generated.get(q) or '').strip()
                if not value or value == _CANNED_FALLBACK or _EVASIVE_ANSWER.search(value):
                    return False
                answers[q] = value
        for index, q in enumerate(questions):
            field = form.locator(f'[data-hunt-q="{index}"]')
            await field.fill(answers[q])
            if (await field.input_value()).strip() != answers[q]:
                return False
        return True

    async def submit(self, *, user_id, job, artifact, page):
        from hunt.auth.models import User
        from hunt.persona.repo import PersonaRepo
        from hunt.config import get_settings
        from hunt.cockpit.bus import event_bus
        def failure(reason):
            return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error=reason)
        identity = self.posting_identity(job.url)
        if (job.user_id != user_id or artifact.user_id != user_id or artifact.job_id != str(job.id)
            or identity is None):
            return failure('ats_packet_or_destination_mismatch')
        owner = await User.get(user_id)
        if owner is None:
            return failure('ats_owner_missing')
        persona = PersonaRepo(user_id).fetch()
        name = (persona.full_name or '').strip()
        pdf = Path(artifact.pdf_path) if artifact.pdf_path else None
        from hunt.apply.pdf import resume_pdf_path
        exact_pdf = resume_pdf_path(user_id,str(job.id),str(artifact.id))
        if not name or artifact.id is None or pdf is None or pdf.resolve() != exact_pdf.resolve() or not pdf.is_file():
            return failure('ats_identity_or_exact_pdf_missing')
        url = job.url
        if self.platform_name in ('lever','ashby'):
            parsed = urlsplit(url)
            path = parsed.path.rstrip('/')
            suffix = '/apply' if self.platform_name == 'lever' else '/application'
            if not path.endswith(suffix):
                url = parsed._replace(path=path+suffix).geturl()
        try:
            await page.goto(url, wait_until='domcontentloaded', timeout=30000)
            if self.posting_identity(page.url) != identity:
                return failure('ats_redirect_unsupported')
            if await page.locator('input[autocomplete="one-time-code"], iframe[src*="captcha"]:visible, iframe[src*="challenge"]:visible').count():
                return SubmitResult(status=SubmitStatus.CAPTCHA, platform=self.platform_name, error='ats_captcha_or_otp_requires_human')
            root_selector = '#form[role="tabpanel"]:visible, form:visible' if self.platform_name == 'ashby' else 'form:visible'
            form = page.locator(root_selector)
            await form.first.wait_for(state='visible',timeout=15000)
            if await form.count() != 1:
                return failure('ats_application_form_unverified')
            form = form.first
            fields = await form.locator('input:visible').all()
            for field in fields:
                if self.posting_identity(page.url) != identity:
                    return failure('ats_redirect_unsupported')
                metadata = await field.evaluate("""el => ({type:el.type, name:el.name, id:el.id,
                    label:[...(el.labels||[])].map(x=>x.textContent).join(' '), aria:el.getAttribute('aria-label')||''})""")
                if metadata['type'] not in ('text', 'email'):
                    continue
                label = ' '.join((metadata['label'],metadata['aria'])).strip().lower().rstrip('*').strip()
                key = (metadata['name'] or metadata['id']).lower()
                value = None
                if label in ('email','email address') or key in ('email','email_address'):
                    value = str(owner.email)
                elif label in ('full name','name') or key in ('name','full_name','_systemfield_name'):
                    value = name
                elif label == 'first name' or key in ('first_name','firstname'):
                    value = name.split()[0]
                elif label == 'last name' or key in ('last_name','lastname'):
                    value = name.split(maxsplit=1)[1] if len(name.split()) > 1 else None
                if value:
                    if await field.is_disabled() or await field.get_attribute('readonly') is not None:
                        if await field.input_value() != value:
                            return failure('ats_prefilled_identity_mismatch')
                        continue
                    await field.fill(value)
                    await field.blur()
                    if await field.input_value() != value:
                        return failure('ats_field_readback_failed')
            # Do not select arbitrary cover-letter/attachment controls.
            if self.posting_identity(page.url) != identity:
                return failure('ats_redirect_unsupported')
            upload = form.locator('input[type="file"][name="resume"], input[type="file"]#resume, input[type="file"]#_systemfield_resume, input[type="file"][name="resumeFile"], input[type="file"][aria-label="Resume"]')
            try:  # Ashby renders the resume field after the form shell; give it time before judging
                await upload.first.wait_for(state='attached',timeout=10000)
            except Exception:
                pass
            if await upload.count() != 1:
                return failure('ats_resume_control_unverified')
            await upload.set_input_files(str(pdf))
            selected = await upload.evaluate('el => ({count:el.files.length,name:el.files[0]?.name})')
            if selected != {'count':1,'name':pdf.name}:
                return failure('ats_resume_readback_failed')
            terminal = form.locator('button[type="submit"]:visible, input[type="submit"]:visible')
            if self.platform_name == 'lever':
                preferred = form.locator('button#btn-submit:visible')
                if await preferred.count():
                    terminal = preferred
            elif self.platform_name == 'ashby' and not await terminal.count():
                # Ashby's form root is a div, so its submit button carries no type attribute
                terminal = form.locator('button:visible', has_text=re.compile(r'^\s*submit application\s*$', re.I))
            if await terminal.count() != 1:
                return failure('ats_submit_control_unverified')
            if self.posting_identity(page.url) != identity:
                return failure('ats_redirect_unsupported')
            human_submitted = False
            def remember_submit(source):
                nonlocal human_submitted
                human_submitted = True
            await page.expose_binding('__hunt_ats_human_submit',remember_submit)
            await form.evaluate("""el => {
                el.addEventListener('submit', event => {
                    if(event.isTrusted && el.checkValidity?.()) window.__hunt_ats_human_submit();
                }, true); }""")
            if self.platform_name in ('ashby', 'lever'):
                await terminal.evaluate("""chosen => chosen.addEventListener('click', event => {
                    if(event.isTrusted && !chosen.disabled && event.target.closest('button,input')===chosen &&
                       (!chosen.form || chosen.form.checkValidity()))
                        window.__hunt_ats_human_submit();
                }, true)""")
            ready = await form.evaluate(_READY_JS) and await terminal.is_enabled()
            from hunt.submit.models import SubmitMode
            from hunt.submit.platforms._shared import current_submit_mode
            auto = get_settings().ats_auto_submit and current_submit_mode() == SubmitMode.AUTO_SUBMIT
            if auto and not ready and await self._answer_required(form, job=job, artifact=artifact, persona=persona):
                ready = await form.evaluate(_READY_JS) and await terminal.is_enabled()
            seconds = get_settings().submit_handoff_seconds
            try:
                await asyncio.wait_for(event_bus.emit(user_id=user_id,
                    kind='submit_ready' if ready else 'submit_manual_review', agent='submitter',
                    summary=f'{job.company}: review application' if ready else f'{job.company}: required fields need your input',
                    payload={'job_id':str(job.id),'platform':self.platform_name,'form_url':page.url,'handoff_seconds':seconds}),timeout=2)
            except Exception:
                pass
            # Automated final click only with ATS_AUTO_SUBMIT and SUBMIT_MODE=auto_submit; otherwise a human clicks.
            outcome = 'timeout'
            if auto and ready:
                if self.posting_identity(page.url) != identity:
                    return failure('ats_redirect_unsupported')
                await terminal.click()
                human_submitted = True
                seconds = max(seconds, 60)
            if seconds > 0:
                try:
                    async with asyncio.timeout(seconds):
                        while True:
                            from playwright.async_api import Error as PlaywrightError
                            try:
                                success = await page.locator(self.success_selector).evaluate_all('els => els.some(el => el.getClientRects().length)')
                                if human_submitted and success and not await terminal.count():
                                    outcome = 'success' if self.posting_identity(page.url) == identity else 'unknown_redirect'
                                    break
                            except PlaywrightError as exc:
                                if 'Execution context was destroyed, most likely because of a navigation' not in str(exc):
                                    raise
                                # Navigation may replace the document between read-only checks.
                                # Retry within the same deadline; an exception never proves success.
                            await asyncio.sleep(.1)
                except TimeoutError:
                    pass
            screenshot = await take_confirmation_screenshot(page,user_id=user_id,job_id=str(job.id),platform=self.platform_name)
            return SubmitResult(status=SubmitStatus.SUBMITTED if outcome=='success' else
                SubmitStatus.READY_FOR_SUBMIT if ready and not auto else SubmitStatus.FAILED,
                platform=self.platform_name, confirmation_url=page.url,
                confirmation_screenshot_path=str(screenshot),
                error=None if outcome=='success' else 'ats_auto_submit_unconfirmed' if ready and auto
                    else 'ats_handoff_timeout' if ready else 'ats_required_fields_need_review')
        except Exception as exc:
            return failure(f'ats_browser_error:{type(exc).__name__}')


class GreenhouseSubmitter(HostedATSSubmitter):
    platform_name = 'greenhouse'
    success_selector = '#application_confirmation'


class LeverSubmitter(HostedATSSubmitter):
    platform_name = 'lever'
    success_selector = '.application-confirmation'


class AshbySubmitter(HostedATSSubmitter):
    platform_name = 'ashby'
    success_selector = '[data-testid="application-success"], .ashby-application-form-success'


class WorkdaySubmitter(PlatformSubmitter):
    """Tenant-bound manual-submit wizard; unsupported fields stay with the applicant.

    Workday automation attributes vary by tenant. These English six-step layouts
    are supported explicitly; an unrecognized layout never authorizes a click.
    """
    platform_name = 'workday'
    _steps = ('Create Account / Sign In', 'My Information', 'My Experience',
              'Application Questions', 'Voluntary Disclosures', 'Review')
    _terminal = '[data-automation-id="submitButton"]:visible, [data-automation-id="bottom-navigation-next-button"]:visible:text-is("Submit")'
    _success = '[data-automation-id="applicationConfirmation"]:visible, [data-automation-id="applicationSubmitted"]:visible'

    def posting_identity(self, url):
        if hosted_ats_platform(url) != 'workday':
            return None
        parsed = urlsplit(url)
        parts = [part for part in parsed.path.split('/') if part]
        if parts and re.fullmatch(r'[a-z]{2}-[A-Z]{2}', parts[0]):
            parts = parts[1:]
        if len(parts) < 4 or parts[1] != 'job':
            return None
        # Location/title slug may vary; requisition is bound by its explicit suffix.
        job_parts = parts[2:]
        if 'apply' in job_parts:
            job_parts = job_parts[:job_parts.index('apply')]
        elif job_parts[-1] == 'submitted':
            job_parts = job_parts[:-1]
        if len(job_parts) < 2:
            return None
        match = re.search(r'(?:^|_)([A-Za-z]{1,8}[0-9]{4,})(?:-[0-9]+)?$', job_parts[-1])
        if not match:
            return None
        return (parsed.hostname, parts[0], match.group(1).upper())

    async def _step(self, page):
        markers = page.locator('[data-automation-id="progressBarActiveStep"]:visible, '
                               '[data-automation-id="activeStep"]:visible')
        texts = [text.strip() for text in await markers.all_text_contents()]
        if not texts:
            texts = [text.strip() for text in await page.locator('h1:visible, h2:visible').all_text_contents()]
        normalized = [re.sub(r'\s*/\s*', '/', re.sub(r'^current step \d+ of \d+\s*', '', text, flags=re.I)) for text in texts]
        found = [step for step in self._steps if re.sub(r'\s*/\s*', '/', step) in normalized]
        if len(found) == 1:
            return found[0]
        if await page.locator('input[type="password"]:visible, [data-automation-id="signInForm"]:visible').count():
            return self._steps[0]
        return None

    async def _put(self, root, automation_id, value, guard=None):
        if guard:
            await guard()
        if value is None or not str(value).strip():
            return False
        selector = f'[data-automation-id="{automation_id}"]'
        field = root.locator(f'input{selector}:visible, textarea{selector}:visible, select{selector}:visible, '
                             f'{selector} input:visible, {selector} textarea:visible, {selector} select:visible')
        if await field.count() != 1:
            return False
        field = field.first
        value = str(value)
        if await field.is_disabled() or await field.get_attribute('readonly') is not None:
            if await field.input_value() != value:
                raise ValueError('workday_prefilled_fact_mismatch')
            return True
        previous = await field.input_value()
        if previous and previous != value:
            raise ValueError('workday_prefilled_fact_mismatch')
        if await field.evaluate('el => el.tagName') == 'SELECT':
            await field.select_option(label=value)
            if guard:
                await guard()
            return await field.evaluate('el => el.selectedOptions[0]?.textContent.trim()') == value
        await field.fill(value)
        await field.blur()
        if guard:
            await guard()
        return await field.input_value() == value

    async def _history(self, page, persona, guard=None):
        """Rows are explicitly scoped; missing/extra rows are never guessed/deleted."""
        complete = True
        for row_id, add_id, records, mappings in (
            ('workExperience', 'addWorkExperience', persona.experiences,
             (('jobTitle', 'title'), ('company', 'company'), ('startDate', 'start_date'),
              ('endDate', 'end_date'), ('roleDescription', 'description'))),
            ('education', 'addEducation', persona.educations,
             (('school', 'institution'), ('degree', 'degree'), ('fieldOfStudy', 'field'),
              ('startYear', 'start_year'), ('endYear', 'end_year'))),
        ):
            rows = page.locator(f'[data-automation-id="{row_id}"]:visible')
            for _ in range(min(len(records), 20)):
                if await rows.count() >= len(records):
                    break
                add = page.locator(f'[data-automation-id="{add_id}"]:visible')
                if await add.count() != 1 or not await add.is_enabled():
                    break
                before = await rows.count()
                if guard:
                    await guard()
                await add.click()
                await asyncio.sleep(.05)
                if guard:
                    await guard()
                if await rows.count() != before + 1:
                    break
            if await rows.count() != len(records):
                complete = False
                continue
            for index, record in enumerate(records):
                row = rows.nth(index)
                for control, attr in mappings:
                    value = getattr(record, attr, None)
                    if attr.endswith('_date') and value:
                        # Only pass dates with explicit month precision; no invented January.
                        if not re.fullmatch(r'\d{4}-\d{2}(?:-\d{2})?', str(value)):
                            complete = False
                            continue
                    if value is not None and not await self._put(row, control, value, guard):
                        complete = False
        return complete

    async def _valid(self, page):
        return await page.evaluate("""() => {
            if([...document.querySelectorAll('[data-automation-id="errorMessage"], [aria-invalid="true"]')]
               .some(el=>el.getClientRects().length)) return false;
            if([...document.querySelectorAll('input[autocomplete="one-time-code"], iframe[src*="captcha"], iframe[src*="challenge"]')]
               .some(el=>el.getClientRects().length)) return false;
            const fields=[...document.querySelectorAll('input,select,textarea,[aria-required="true"]')]
                .filter(el=>el.getClientRects().length&&!el.disabled);
            return fields.every(el=> typeof el.checkValidity!=='function'||el.checkValidity()) &&
                fields.filter(el=>el.getAttribute('aria-required')==='true').every(el=>
                    el.type==='checkbox'||el.getAttribute('role')==='checkbox'
                    ? el.checked||el.getAttribute('aria-checked')==='true'
                    : !!String(el.value||el.querySelector('input')?.value||'').trim());
        }""")

    async def submit(self, *, user_id, job, artifact, page):
        from hunt.auth.models import User
        from hunt.persona.repo import PersonaRepo
        from hunt.apply.pdf import resume_pdf_path
        from hunt.config import get_settings
        from hunt.cockpit.bus import event_bus
        identity = self.posting_identity(job.url)
        def failure(reason):
            return SubmitResult(status=SubmitStatus.FAILED, platform='workday', error=reason)
        if (identity is None or job.user_id != user_id or artifact.user_id != user_id
            or artifact.job_id != str(job.id) or artifact.id is None):
            return failure('workday_packet_or_destination_mismatch')
        owner = await User.get(user_id)
        persona = PersonaRepo(user_id).fetch()
        pdf = Path(artifact.pdf_path) if artifact.pdf_path else None
        if (owner is None or not persona.full_name or pdf is None or not pdf.is_file()
            or pdf.resolve() != resume_pdf_path(user_id, str(job.id), str(artifact.id)).resolve()):
            return failure('workday_identity_or_exact_pdf_missing')
        seconds = get_settings().submit_handoff_seconds
        # A stale control must not outlive the bounded human handoff while a
        # navigation removes it; explicit initial navigation retains its limit.
        page.set_default_timeout(1000)
        deadline = asyncio.get_running_loop().time() + max(seconds, 0)
        overall_deadline = asyncio.get_running_loop().time() + min(max(seconds, 0) * 6 + 30, 900)
        async def guard():
            if self.posting_identity(page.url) != identity:
                raise ValueError('workday_redirect_unsupported')
            if asyncio.get_running_loop().time() >= min(deadline, overall_deadline):
                raise TimeoutError('workday_handoff_timeout')
        async def notify(reason):
            try:
                await asyncio.wait_for(event_bus.emit(user_id=user_id, kind='submit_manual_review',
                    agent='submitter', summary=f'{getattr(job, "company", "Workday")}: {reason}',
                    payload={'job_id':str(job.id),'platform':'workday','form_url':page.url,
                             'handoff_seconds':seconds}), timeout=2)
            except Exception:
                pass
        async def human_progress(step, reason, allow_next=False):
            await notify(reason)
            while True:
                await guard()
                next_step = await self._step(page)
                if next_step != step and next_step in self._steps:
                    return
                if (next_step is None and human and uploaded
                    and await page.locator(self._success).count()
                    and not await page.locator(self._terminal).count()):
                    await guard()
                    return  # Main loop performs the same final identity/evidence checks.
                human_answers = (step == 'My Information' or await page.evaluate(
                    'step => (window.__hunt_workday_changed || []).includes(step)', step))
                if allow_next and human_answers and step != self._steps[0] and await self._valid(page):
                    button = page.locator('[data-automation-id="bottom-navigation-next-button"]:visible')
                    if await button.count() == 1 and await button.is_enabled() and (await button.inner_text()).strip() in ('Save and Continue', 'Next'):
                        await button.click()
                        await asyncio.sleep(.1)
                        if await self._step(page) == step:
                            raise ValueError('workday_wizard_stalled_or_backward')
                        return
                await asyncio.sleep(.1)
        human = False
        uploaded = False
        final_ready = False
        try:
            def remember(source):
                nonlocal human
                human = True
            await page.expose_binding('__hunt_workday_submit', remember)
            await page.add_init_script(r"""(() => {
                window.__hunt_workday_changed=[];
                for(const type of ['input','change']) document.addEventListener(type,event=>{
                    const marker=document.querySelector('[data-automation-id="progressBarActiveStep"], [data-automation-id="activeStep"]');
                    const label=(marker?.textContent||'').trim().replace(/^current step \d+ of \d+\s*/i,'');
                    if(event.isTrusted&&['Application Questions','Voluntary Disclosures'].includes(label))
                        window.__hunt_workday_changed.push(label);
                },true);
            })()""")
            # Capture dynamically rendered review controls before a fast applicant
            # can click them; body replacement must not drop the trusted witness.
            await page.add_init_script(r"""document.addEventListener('click',event=>{
                const chosen=event.target.closest('button,input');
                const step=document.querySelector('[data-automation-id="progressBarActiveStep"], [data-automation-id="activeStep"]');
                const label=(step?.textContent||'').trim().replace(/^current step \d+ of \d+\s*/i,'');
                const terminals=[...document.querySelectorAll('[data-automation-id="submitButton"], [data-automation-id="bottom-navigation-next-button"]')]
                    .filter(el=>el.getClientRects().length&&(el.dataset.automationId==='submitButton'||el.textContent.trim()==='Submit'));
                if(event.isTrusted&&chosen&&!chosen.disabled&&chosen.getClientRects().length&&label==='Review'&&
                   terminals.length===1&&terminals[0]===chosen&&
                   (chosen.dataset.automationId==='submitButton'||
                    chosen.dataset.automationId==='bottom-navigation-next-button'&&chosen.textContent.trim()==='Submit')&&
                   (!chosen.form||chosen.form.checkValidity())) window.__hunt_workday_submit();
            },true)""")
            await page.goto(job.url, wait_until='domcontentloaded', timeout=30000)
            await guard()
            # Entry-only navigation: never click any generic submit/authentication button.
            for control in ('applyButton', 'adventureButton', 'applyManually'):
                if await self._step(page):
                    break
                button = page.locator(f'[data-automation-id="{control}"]:visible')
                if await button.count() == 1 and await button.is_enabled():
                    await button.click()
                    await asyncio.sleep(.1)
                    await guard()
            previous = -1
            for _ in range(12):
                await guard()
                step = await self._step(page)
                if step is None:
                    if await page.locator(self._success).count():
                        if human and uploaded and not await page.locator(self._terminal).count():
                            await guard()
                            return SubmitResult(status=SubmitStatus.SUBMITTED, platform='workday',
                                confirmation_url=page.url, submission_certainty='submitted')
                        return SubmitResult(status=SubmitStatus.READY_FOR_SUBMIT if final_ready else SubmitStatus.FAILED,
                            platform='workday', error='workday_confirmation_without_human_action')
                    return failure('workday_step_unrecognized')
                index = self._steps.index(step)
                if index <= previous:
                    return failure('workday_wizard_stalled_or_backward')
                previous = index
                deadline = asyncio.get_running_loop().time() + max(seconds, 0)
                if step == self._steps[0]:
                    await human_progress(step, 'Sign in or create your own account; credentials and OTP require your action')
                    continue
                if step == 'Review':
                    if not uploaded:
                        return failure('workday_exact_resume_unverified')
                    terminal = page.locator(self._terminal)
                    if await terminal.count() != 1:
                        return failure('workday_submit_control_unverified')
                    final_ready = await terminal.is_enabled() and await self._valid(page)
                    await terminal.evaluate("""chosen => chosen.addEventListener('click',event=>{
                        if(event.isTrusted&&!chosen.disabled&&event.target.closest('button,input')===chosen&&
                           (!chosen.form||chosen.form.checkValidity())) window.__hunt_workday_submit();
                    },true)""")
                    await notify('Review your answers and complete final submission yourself')
                    while True:
                        await guard()
                        from playwright.async_api import Error as PlaywrightError
                        try:
                            if (human and await page.locator(self._success).count()
                                and not await page.locator(self._terminal).count()):
                                await guard()
                                return SubmitResult(status=SubmitStatus.SUBMITTED, platform='workday',
                                    confirmation_url=page.url, submission_certainty='submitted')
                        except PlaywrightError as exc:
                            if 'Execution context was destroyed, most likely because of a navigation' not in str(exc):
                                raise
                        await asyncio.sleep(.1)
                complete = True
                if step == 'My Information':
                    name = persona.full_name.split()
                    if await page.locator('input[data-automation-id="legalName"]:visible').count() == 1:
                        complete = await self._put(page, 'legalName', persona.full_name, guard)
                    elif len(name) == 2:
                        complete = await self._put(page, 'legalNameSection_firstName', name[0], guard)
                        complete = await self._put(page, 'legalNameSection_lastName', name[1], guard) and complete
                    else:
                        complete = False
                    complete = await self._put(page, 'email', str(owner.email), guard) and complete
                elif step == 'My Experience':
                    upload = page.locator('input[type="file"][data-automation-id="file-upload-input-ref"], '
                                          '[data-automation-id="resumeUpload"] input[type="file"]')
                    if await upload.count() != 1:
                        return failure('workday_resume_control_unverified')
                    await guard()
                    await upload.set_input_files(str(pdf))
                    uploaded = await upload.evaluate('el=>el.files.length===1&&el.files[0].name=== '+repr(pdf.name))
                    if not uploaded:
                        return failure('workday_resume_readback_failed')
                    complete = await self._history(page, persona, guard)
                else:
                    # Qualification and disclosure choices always belong to the applicant.
                    complete = False
                await guard()
                if complete and await self._valid(page):
                    next_button = page.locator('[data-automation-id="bottom-navigation-next-button"]:visible')
                    if (await next_button.count() == 1 and await next_button.is_enabled()
                        and (await next_button.inner_text()).strip() in ('Save and Continue', 'Next')):
                        await next_button.click()
                        for _ in range(20):
                            await guard()
                            if await self._step(page) != step:
                                break
                            await asyncio.sleep(.1)
                        continue
                await human_progress(step, 'Complete required fields and advance this step; no unknown answers are inferred',
                                     allow_next=step in ('My Information', 'Application Questions', 'Voluntary Disclosures'))
            return failure('workday_step_limit')
        except TimeoutError:
            return SubmitResult(status=SubmitStatus.READY_FOR_SUBMIT if final_ready else SubmitStatus.FAILED,
                platform='workday', error='workday_handoff_timeout' if final_ready else 'workday_manual_input_timeout')
        except Exception as exc:
            from playwright.async_api import Error as PlaywrightError
            if (human and uploaded and isinstance(exc, PlaywrightError)
                and 'Execution context was destroyed, most likely because of a navigation' in str(exc)):
                # A trusted final click can replace the document during review
                # setup too. Only read confirmation; never repeat any action.
                while asyncio.get_running_loop().time() < min(deadline, overall_deadline):
                    try:
                        await guard()
                        if await page.locator(self._success).count() and not await page.locator(self._terminal).count():
                            await guard()
                            return SubmitResult(status=SubmitStatus.SUBMITTED, platform='workday',
                                confirmation_url=page.url, submission_certainty='submitted')
                    except PlaywrightError as navigation:
                        if 'Execution context was destroyed, most likely because of a navigation' not in str(navigation):
                            return failure(f'workday_browser_error:{type(navigation).__name__}')
                    except ValueError as drift:
                        return failure(str(drift))
                    except TimeoutError:
                        break
                    await asyncio.sleep(.1)
                return SubmitResult(status=SubmitStatus.READY_FOR_SUBMIT if final_ready else SubmitStatus.FAILED,
                    platform='workday', error='workday_handoff_timeout' if final_ready else 'workday_manual_input_timeout')
            return failure(str(exc) if isinstance(exc, ValueError) else f'workday_browser_error:{type(exc).__name__}')
