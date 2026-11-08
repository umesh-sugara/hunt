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
    .some(label => {
        if (label.control) return false;
        const box = label.closest('fieldset, .ashby-application-form-field-entry');
        return !(box && box.querySelector('input[type="radio"]:checked, button[data-option][aria-pressed="true"]'));
    })"""

# Required questions still empty, each tagged data-hunt-q=<index> (radio options data-hunt-opt/-lbl=<q>-<n>).
# kind: text | radio | yesno | select | checkbox | unsupported (a control HUNT cannot fill, e.g. a combobox).
_REQUIRED_QUESTIONS_JS = r"""el => {
  const shown = n => !!n && n.getClientRects().length > 0;
  const clean = s => String(s || '').replace(/\*/g, '').replace(/\s+/g, ' ').trim();
  const labelOf = f => clean([...(f.labels || [])].map(x => x.textContent).join(' ') || f.getAttribute('aria-label') || f.placeholder);
  const required = f => f.required || f.getAttribute('aria-required') === 'true';
  const out = [], radioNames = new Set();
  const add = (node, item) => { node.setAttribute('data-hunt-q', String(out.length)); out.push(item); };
  const optionLabel = r => r.closest('label') || (r.labels && r.labels[0]) || null;  // innermost label first
  const addRadios = (box, question, radios) => {
    radios.forEach(r => radioNames.add(r.name));
    if (radios.some(r => r.checked)) return;
    const q = out.length;
    radios.forEach((r, n) => { r.setAttribute('data-hunt-opt', q + '-' + n);
      const lbl = optionLabel(r); if (lbl) lbl.setAttribute('data-hunt-lbl', q + '-' + n); });
    add(box, {kind: 'radio', type: 'radio', question, options: radios.map(r => clean(optionLabel(r) ? optionLabel(r).textContent : r.value))});
  };
  for (const f of el.querySelectorAll('input, textarea')) {
    if (!shown(f) || f.disabled || f.readOnly || !required(f) || String(f.value || '').trim()) continue;
    if (!['text', 'textarea', 'url', 'number', 'tel', ''].includes(f.type)) continue;
    add(f, {kind: f.getAttribute('role') === 'combobox' ? 'unsupported' : 'text', type: f.type, question: labelOf(f), options: []});
  }
  for (const label of el.querySelectorAll('.ashby-application-form-question-title[class*="_required_"]')) {
    if (label.control) continue;
    const box = label.closest('fieldset, .ashby-application-form-field-entry');
    if (!shown(box)) continue;
    const question = clean(label.textContent);
    const radios = [...box.querySelectorAll('input[type="radio"]')];
    if (radios.length) { addRadios(box, question, radios); continue; }
    if (box.querySelector('button[data-option="yes"]') && box.querySelector('button[data-option="no"]')) {
      if (!box.querySelector('button[data-option][aria-pressed="true"]'))
        add(box, {kind: 'yesno', type: 'yesno', question, options: ['Yes', 'No']});
      continue;
    }
    add(box, {kind: 'unsupported', type: '', question, options: []});
  }
  for (const r of el.querySelectorAll('input[type="radio"]')) {
    if (radioNames.has(r.name) || r.disabled || !(r.required || r.closest('[aria-required="true"]'))) continue;
    if (!shown(r) && !(r.labels && shown(r.labels[0]))) continue;
    const radios = [...el.querySelectorAll('input[type="radio"]')].filter(x => x.name === r.name);
    const box = r.closest('fieldset, [role="radiogroup"], .application-question') || r.parentElement;
    const named = box.getAttribute('aria-labelledby') && document.getElementById(box.getAttribute('aria-labelledby'));
    const title = box.querySelector('legend') || named || box.querySelector('.application-label');
    addRadios(box, clean((title && title.textContent) || box.getAttribute('aria-label')), radios);
  }
  for (const s of el.querySelectorAll('select')) {
    if (!shown(s) || s.disabled || !required(s) || s.value) continue;
    add(s, {kind: 'select', type: 'select', question: labelOf(s), options: [...s.options].filter(o => o.value).map(o => clean(o.textContent))});
  }
  for (const c of el.querySelectorAll('input[type="checkbox"]')) {
    if (c.checked || c.disabled || !required(c)) continue;
    if (!shown(c) && !(c.labels && shown(c.labels[0]))) continue;
    add(c, {kind: 'checkbox', type: 'checkbox', question: labelOf(c), options: []});
  }
  return out;
}"""

# Free-text questions answered from fixed outward quotes (D:/hunt/CLAUDE.md), never by the LLM.
_FIXED_ANSWERS = (
    (re.compile(r'notice', re.I), '30 days'),
    (re.compile(r'expect\w*.*(ctc|salary|compensation|pay)|(ctc|salary|compensation|pay).*expect', re.I), '35 LPA'),
    (re.compile(r'current.*(ctc|salary|compensation|pay)', re.I), '22 LPA CTC'),
)
# Facts not in the persona or identity/secret fields: leave unanswered so the job is parked.
_PARK_QUESTION = re.compile(r'password|passport|aadhaar|\bpan\b|ssn|social security|date of birth|\bdob\b', re.I)
_EVASIVE_ANSWER = re.compile(r"not available|don't have|do not have|cannot provide|\bn/a\b|not sure", re.I)
# Contact fields answered only from settings (APPLICANT_PHONE / APPLICANT_LINKEDIN_URL); unset = park.
# The label must BE the contact field ("Phone number", "LinkedIn profile"); a question that merely
# mentions the word ("mobile app experience", "heard about us on LinkedIn?") is a normal question.
_PHONE_WORD = r'(tele)?phone|mobile|cell|whatsapp'
_PHONE_FIELD = re.compile(rf'^(your\s+)?((primary|personal|home|work|mobile|cell|contact)\s+)?({_PHONE_WORD}|contact)'
                          rf'(\s*/\s*({_PHONE_WORD}))?(\s+(number|no\.?|#))?(\s*\(.*\))?\s*:?$', re.I)
_PHONE_ASK = re.compile(rf'\b({_PHONE_WORD}|contact)\s*(number|no\b|#)|whatsapp|\btelephone\b', re.I)
_LINKEDIN_FIELD = re.compile(r'^(your\s+)?linked\s?in(\s+(profile|url|profile url|link|profile link))?(\s*\(.*\))?\s*:?$', re.I)
_LINKEDIN_ASK = re.compile(r'linked\s?in.{0,30}\b(profile|url|link)\b|\b(profile|url|link)\b.{0,30}linked\s?in', re.I)
# Someone else's profile, or a yes/no about having one: never answered with his URL.
_LINKEDIN_NOT_HIS = re.compile(r'referen|referr|manager|recruiter|\w\'s\b|do you have|hiring', re.I)
# Any other link (GitHub, portfolio, "include a link") is never generated: an LLM would invent the URL.
_LINK_QUESTION = re.compile(r'github|portfolio|website|twitter|\burl\b|\blinks?\b|https?://', re.I)
# A required checkbox is ticked only when it is an acknowledgement that states no fact about him.
_CONSENT_QUESTION = re.compile(r'\b(agree|acknowledge?|consent|privacy|terms)\b', re.I)
_FACT_CLAIM = re.compile(r'authori[sz]|sponsor|citizen|resident|visa|eligib|years?\b|experience|convict|criminal|'
                         r'compet|background|\bage\b|\b18\b|degree|licen[cs]e|relocat|located|terminat|employ|official|'
                         r'\bI\s+(am|reside|live|have(?!\s+read)|do|did|was|will|hold|work)\b|\bI\'m\b|'
                         r'certify|confirm|attest|declare|represent|warrant', re.I)
# Work-status questions: answered only from fixed facts (Indian citizen in India, no other work rights).
_AGE_QUESTION = re.compile(r'\b(at least|over|older than)\s+(18|eighteen)\b|\b(18|eighteen)\b.{0,25}\b(or older|or over|or above)\b'
                           r'|^are you (18|eighteen) years (of age|old)\??$|\blegal (working )?age\b', re.I)
_AGE_NEGATED = re.compile(r'\b(under|below|younger|less than)\b', re.I)
_AUTHORIZED_QUESTION = re.compile(r'authori[sz]ed to work|right to work|eligible to work|legally (able|permitted) to work', re.I)
_NEEDS_SPONSOR_QUESTION = re.compile(r'\b(require|need)\w*\b.{0,60}\bsponsor', re.I)
_NEGATED_NEED = re.compile(r"\b(not|n't|never)\b.{0,15}\b(require|need)", re.I)
_WORK_STATUS = re.compile(r'authori[sz]|sponsor|visa|citizen|work permit|right to work|eligible to work|u\.?s\.? person', re.I)
_INDIA_LOCATION = re.compile(
    r'\bindia\b|\b(bengaluru|bangalore|blr|mumbai|delhi|new delhi|ncr|noida|gurgaon|gurugram|hyderabad|pune|chennai|'
    r'kolkata|ahmedabad|thane|navi mumbai|kochi|cochin|coimbatore|jaipur|chandigarh|mohali|indore|vadodara|'
    r'trivandrum|thiruvananthapuram|lucknow|bhubaneswar|nagpur|mysore|mysuru|visakhapatnam|surat|goa|'
    r'karnataka|maharashtra|telangana|tamil nadu|kerala|gujarat|haryana|uttar pradesh|west bengal|rajasthan)\b'
    r'|(?-i:,\s*IN\b|^IN$)', re.I)
_FOREIGN_PLACE = re.compile(
    r'\b(united states|united kingdom|america|canada|europe|eu|emea|germany|france|ireland|netherlands|spain|'
    r'poland|portugal|italy|switzerland|sweden|australia|new zealand|singapore|japan|china|israel|dubai|uae|'
    r'brazil|mexico|london|new york|san francisco|seattle|boston|austin|toronto|berlin|amsterdam|paris|tel aviv)\b'
    r'|(?<!\w)(?-i:U\.S\.(?:A\.)?|U\.K\.)(?!\w)|(?-i:\b(?:the|in|to|within|of)\s+(?:US|USA|UK)\b|^(?:US|USA|UK)\b|[,\-(/]\s*(?:US|USA|UK)\b)'
    r'|(?-i:,\s*(?:CA|NY|WA|TX|MA|IL|CO|GA|NJ|VA|NC|PA|FL|OR|UT|AZ|MN|OH|MI|MD)\b)', re.I)
# The question is about where he lives (India) rather than the job's country.
_RESIDENCE_REF = re.compile(r'\b(reside|residence|you live|currently (live|located|based)|where you are based)\b', re.I)
# Any other capitalised place after "in/to/within" ("work in Italy") is a country we cannot vouch for.
_OTHER_PLACE = re.compile(r'(?-i:\b(?:in|to|within|for)\s+(?:the\s+)?(?!(?:The|This|That|Which|Your|Our|Any|Order|Future|'
                          r'Country|Role|Job|Position|Company|Location|Office|Person|Company\'s)\b)[A-Z][a-zA-Z]+)')


def _job_country(location: str | None) -> str | None:
    """'india' / 'abroad' when the job's location says so plainly; None for unknown, remote-anywhere or
    mixed (the caller parks rather than guess)."""
    location = location or ''
    india, foreign = bool(_INDIA_LOCATION.search(location)), bool(_FOREIGN_PLACE.search(location))
    if india != foreign:
        return 'india' if india else 'abroad'
    return None


def _question_country(question: str, job_country: str | None) -> str | None:
    """Which country a work-status question is about: the one it names, his residence (India), the job's
    country for a generic reference; None (park) when it names a place we do not recognise."""
    india, foreign = bool(_INDIA_LOCATION.search(question)), bool(_FOREIGN_PLACE.search(question))
    if india or foreign:
        return None if india and foreign else 'india' if india else 'abroad'
    if _RESIDENCE_REF.search(question):
        return 'india'
    if _OTHER_PLACE.search(question):
        return None
    return job_country  # "the country where this role is located", or no place at all


def _yes_no_fact(question: str, job_country: str | None) -> str | None:
    """'yes' / 'no' for questions settled by fixed facts, 'park' for a work-status question that cannot
    be answered for sure, None for a question these facts do not cover."""
    authorized = bool(_AUTHORIZED_QUESTION.search(question))
    needs_sponsor = bool(_NEEDS_SPONSOR_QUESTION.search(question)) and not re.search(r'\bwithout\b', question, re.I)
    if authorized or needs_sponsor:
        if authorized and needs_sponsor or needs_sponsor and _NEGATED_NEED.search(question):
            return 'park'
        country = _question_country(question, job_country)
        if country is None:
            return 'park'
        return ('yes' if country == 'india' else 'no') if authorized else ('no' if country == 'india' else 'yes')
    if _WORK_STATUS.search(question):
        return 'park'  # citizenship, visa, export-control status: never left to a guess
    if _AGE_QUESTION.search(question) and not _AGE_NEGATED.search(question):
        return 'yes'
    return None


def _contact_answer(question: str, input_type: str, settings) -> str | None:
    """The configured phone/LinkedIn for a contact field, '' when that field is asked but not configured
    (or is any other link), None when the question is not a contact field."""
    q = question.strip()
    if input_type == 'tel' or _PHONE_FIELD.match(q):
        return settings.applicant_phone.strip()
    if _PHONE_ASK.search(q):
        return ''
    if _LINKEDIN_FIELD.match(q) or _LINKEDIN_ASK.search(q):
        return '' if _LINKEDIN_NOT_HIS.search(q) else settings.applicant_linkedin_url.strip()
    if input_type == 'url' or _LINK_QUESTION.search(q):
        return ''
    return None


def _candidate_facts(persona, job) -> str:
    """Facts the choice LLM may rely on, beyond the persona and resume."""
    location = getattr(persona, 'location', None)
    return '\n'.join(filter(None, [
        f'- Lives in {location}.' if location else None,
        '- Indian citizen; not a U.S. person, U.S. citizen or U.S. permanent resident.',
        '- Authorized to work in India without sponsorship; needs employer visa sponsorship for any other country.',
        # Umesh 2026-11-06: apply worldwide, including onsite roles, so relocation and office work are fine.
        '- Open to relocating and to in-office or hybrid work.',
        '- Notice period 30 days. Current CTC 22 LPA. Expected CTC 35 LPA.',
        f"- This job's location: {job.location or 'not stated'}.",
    ]))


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
        """Answer every required empty question, or fill nothing and return False (the job parks).

        Fixed facts first (contact fields from settings, outward quotes, age/authorisation/sponsorship);
        then the LLM for open text and for choosing among listed options. Links, secrets, comboboxes and
        anything the LLM is unsure about park the form."""
        from hunt.config import get_settings
        from hunt.submit import screening_qa
        questions = await form.evaluate(_REQUIRED_QUESTIONS_JS)
        if not questions:
            return False
        settings = get_settings()
        job_country = _job_country(job.location)
        answers: dict[int, str] = {}
        open_text, open_choice = [], []
        for i, q in enumerate(questions):
            text, kind = q['question'], q['kind']
            if not text or kind == 'unsupported' or _PARK_QUESTION.search(text):
                return False
            if kind == 'checkbox':
                if not _CONSENT_QUESTION.search(text) or _FACT_CLAIM.search(text):
                    return False
                answers[i] = 'checked'
            elif kind == 'text':
                value = _contact_answer(text, q['type'], settings)
                if value is None:
                    fact = _yes_no_fact(text, job_country)
                    if fact == 'park':
                        return False
                    value = fact.capitalize() if fact else next(
                        (v for pattern, v in _FIXED_ANSWERS if pattern.search(text)), None)
                    if value is None:
                        open_text.append(i)
                        continue
                if not value:
                    return False
                answers[i] = value
            else:  # radio / yesno / select
                if not q['options']:
                    return False
                fact = _yes_no_fact(text, job_country)
                if fact == 'park':
                    return False
                option = fact and next((o for o in q['options'] if re.match(rf'\s*{fact}\b', o, re.I)), None)
                if option:
                    answers[i] = option
                else:
                    open_choice.append(i)
        common = dict(persona=persona, resume=artifact.resume, jd_title=job.title, jd_company=job.company,
                      jd_description=job.description)
        if open_text:
            generated = await screening_qa.answer_questions(**common, questions=[questions[i]['question'] for i in open_text])
            for i in open_text:
                value = (generated.get(questions[i]['question']) or '').strip()
                if not value or value == screening_qa._CANNED_FALLBACK or _EVASIVE_ANSWER.search(value):
                    return False
                answers[i] = value
        if open_choice:
            picked = await screening_qa.choose_options(**common, candidate_facts=_candidate_facts(persona, job),
                questions=[(questions[i]['question'], questions[i]['options']) for i in open_choice])
            for i in open_choice:
                value = picked.get(questions[i]['question'])
                if not value or value not in questions[i]['options']:
                    return False
                answers[i] = value
        try:
            for i, q in enumerate(questions):
                node, value = form.locator(f'[data-hunt-q="{i}"]'), answers[i]
                if q['kind'] == 'text':
                    await node.fill(value, timeout=5000)
                    ok = (await node.input_value()).strip() == value
                elif q['kind'] == 'select':
                    await node.select_option(label=value, timeout=5000)
                    ok = await node.evaluate('s => s.selectedOptions[0]?.textContent.replace(/\\s+/g, " ").trim()') == value
                elif q['kind'] == 'checkbox':
                    await node.check(timeout=5000)
                    ok = await node.is_checked()
                elif q['kind'] == 'yesno':
                    button = node.locator(f'button[data-option="{value.lower()}"]')
                    await button.click(timeout=5000)
                    ok = await button.get_attribute('aria-pressed') == 'true'
                else:  # radio: click its label like a person would; fall back to the input itself
                    tag = f'{i}-{q["options"].index(value)}'
                    label = form.locator(f'[data-hunt-lbl="{tag}"]')
                    radio = form.locator(f'[data-hunt-opt="{tag}"]')
                    if await label.count():
                        await label.first.click(timeout=5000)
                    else:
                        await radio.check(timeout=5000)
                    ok = await radio.is_checked()
                if not ok:
                    return False
        except Exception:  # a control that would not take the answer parks the job, never crashes it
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
            from hunt.submit.orchestrator import _PROVIDER_LIMIT_ERRORS
            if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
                raise  # LLM quota/outage while answering: the orchestrator leaves the job queued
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
