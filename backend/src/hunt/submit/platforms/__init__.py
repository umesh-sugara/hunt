"""Per-platform submitters, including anonymous hosted ATS forms."""
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
import asyncio
import re

import structlog

from hunt.submit.platforms.base import PlatformSubmitter, SubmitResult, take_confirmation_screenshot
from hunt.submit.models import SubmitStatus

log = structlog.get_logger(__name__)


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


# The text of the option picked in a react-select style combobox ('' while nothing is picked): the chosen value
# is rendered in a sibling *singleValue / *multiValue node, never in the combobox input itself.
_COMBO_SELECTED_JS = """const selectedText = f => {
  let a = f;
  for (let i = 0; i < 6 && a; i++) {
    a = a.parentElement;
    if (!a || a.querySelectorAll('input[role="combobox"]').length > 1) break;
    const s = a.querySelector('[class*="singleValue"],[class*="single-value"],[class*="multiValue"],[class*="multi-value"]');
    if (s) return String(s.textContent || '').trim();
  }
  return '';
};"""

# A "how did you hear" checkbox group HUNT answered: every box carries data-hunt-hear=<group>, and ticking ONE satisfies all of them
# (each box may be marked required on its own, but the question only needs one).
_HEAR_DONE_JS = """const hearDone = f => f.type === 'checkbox' && f.hasAttribute('data-hunt-hear') &&
  [...el.querySelectorAll('input[type="checkbox"][data-hunt-hear]')]
    .some(b => b.getAttribute('data-hunt-hear') === f.getAttribute('data-hunt-hear') && b.checked);
"""

# An upload widget (Greenhouse job-boards: a role=group with aria-required whose hidden <input type=file> is REMOVED after a good
# upload, leaving a filename chip) has no .value of its own: null = not an upload widget, else true only when the page shows a
# non-empty filename chip (or, outside Greenhouse's widget, a file held by its input). A bare Attach button is never "filled".
_FILE_GROUP_JS = """const fileGroup = f => {
  const chips = [...f.querySelectorAll('.file-upload__filename')], inputs = [...f.querySelectorAll('input[type="file"]')];
  if (!chips.length && !inputs.length) return null;
  if (chips.length || f.classList.contains('file-upload') || f.querySelector('.file-upload__wrapper'))
    return chips.some(c => (c.textContent || '').trim() !== '');
  return inputs.some(i => i.files && i.files.length > 0);
};
"""

# Every visible required control is valid/filled and no Ashby required question lacks a control.
_READY_JS = "el => {" + _COMBO_SELECTED_JS + _HEAR_DONE_JS + _FILE_GROUP_JS + """
  return [...el.querySelectorAll('input,select,textarea')].filter(field => field.getClientRects().length && !field.disabled)
    .every(field => field.checkValidity() || hearDone(field)) &&
  [...el.querySelectorAll('[aria-required="true"]')]
    .filter(field => field.getClientRects().length && !field.disabled)
    .every(field => fileGroup(field) !== null ? fileGroup(field) : field.type==='checkbox' || field.getAttribute('role')==='checkbox'
        ? field.checked || field.getAttribute('aria-checked')==='true' || hearDone(field)
        : field.getAttribute('role')==='combobox'
            ? !!selectedText(field)
            : !!String(field.value || field.querySelector('input')?.value || '').trim()) &&
  ![...el.querySelectorAll('.ashby-application-form-question-title[class*="_required_"]')]
    .some(label => {
        if (label.control) return false;
        const box = label.closest('fieldset, .ashby-application-form-field-entry');
        const combo = box && box.querySelector('input[role="combobox"]');
        if (combo) return !combo.value.trim();
        return !(box && box.querySelector('input[type="radio"]:checked, input[type="checkbox"]:checked, [role="checkbox"][aria-checked="true"], button[data-option][aria-pressed="true"]'));
    });
}"""

# Labels (at most 10, 120 chars each) of the visible required controls `_READY_JS` still finds empty: the same three checks,
# used to say WHY a form is not ready when the filler reported no blocker of its own.
_UNANSWERED_REQUIRED_JS = "el => {" + _COMBO_SELECTED_JS + _HEAR_DONE_JS + _FILE_GROUP_JS + r"""
  const out = [], seen = new Set();
  const clean = s => String(s || '').replace(/[*✱✲✳∗＊]/g, '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const labelOf = f => {
    const id = f.getAttribute('aria-labelledby'), named = id && document.getElementById(id);
    const group = f.closest('fieldset');
    return clean([...(f.labels || [])].map(x => x.textContent).join(' ') || (named && named.textContent) || f.getAttribute('aria-label')
      || (group && group.querySelector('legend') && group.querySelector('legend').textContent) || f.placeholder
      || f.name || f.id || f.tagName.toLowerCase());
  };
  const add = text => { text = clean(text) || 'unlabelled required field'; if (out.length < 10 && !seen.has(text)) { seen.add(text); out.push(text); } };
  const shown = f => f.getClientRects().length && !f.disabled;
  for (const f of el.querySelectorAll('input,select,textarea')) if (shown(f) && !f.checkValidity() && !hearDone(f)) add(labelOf(f));
  for (const f of el.querySelectorAll('[aria-required="true"]')) {
    if (!shown(f)) continue;
    const done = fileGroup(f) !== null ? fileGroup(f) : f.type === 'checkbox' || f.getAttribute('role') === 'checkbox' ? f.checked || f.getAttribute('aria-checked') === 'true' || hearDone(f)
      : f.getAttribute('role') === 'combobox' ? !!selectedText(f)
      : !!String(f.value || (f.querySelector('input') && f.querySelector('input').value) || '').trim();
    if (!done) add(labelOf(f));
  }
  for (const label of el.querySelectorAll('.ashby-application-form-question-title[class*="_required_"]')) {
    if (label.control) continue;
    const box = label.closest('fieldset, .ashby-application-form-field-entry');
    const combo = box && box.querySelector('input[role="combobox"]');
    const missing = combo ? !combo.value.trim()
      : !(box && box.querySelector('input[type="radio"]:checked, input[type="checkbox"]:checked, [role="checkbox"][aria-checked="true"], button[data-option][aria-pressed="true"]'));
    if (missing) add(label.textContent);
  }
  return out;
}"""

# Required questions still empty, each tagged data-hunt-q=<index> (radio options data-hunt-opt/-lbl=<q>-<n>).
# kind: text | radio | yesno | select | combobox (react-select, options read by opening it) | autocomplete
# (Ashby location: type and pick) | checkbox | checkgroup (a titled group of short-labelled boxes, options tagged like radios) |
# unsupported (a control HUNT cannot fill).
_REQUIRED_QUESTIONS_JS = "el => {" + _COMBO_SELECTED_JS + r"""
  const shown = n => !!n && n.getClientRects().length > 0;
  // Required markers: '*' and Lever's heavy asterisk U+2731 (plus its look-alikes).
  const clean = s => String(s || '').replace(/[*\u2731\u2732\u2733\u2217\uff0a]/g, '').replace(/\s+/g, ' ').trim();
  // Lever titles a custom question by .application-label (its inputs only carry a placeholder).
  const leverTitle = f => {
    const li = f.closest('li.application-question');
    const t = li && li.querySelector('.application-label .text, .application-label');
    if (!t) return '';
    const copy = t.cloneNode(true);
    copy.querySelectorAll('.required').forEach(x => x.remove());
    return clean(copy.textContent);
  };
  const labelledBy = f => { const id = f.getAttribute('aria-labelledby'); const n = id && document.getElementById(id); return n ? n.textContent : ''; };
  const labelOf = f => clean([...(f.labels || [])].map(x => x.textContent).join(' ') || labelledBy(f)
    || leverTitle(f) || f.getAttribute('aria-label') || f.placeholder);
  const required = f => f.required || f.getAttribute('aria-required') === 'true';
  const out = [], radioNames = new Set(), seenCheckbox = new Set();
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
    if (f.getAttribute('aria-hidden') === 'true') continue;  // react-select's invisible `required` companion input
    if (!['text', 'textarea', 'url', 'number', 'tel', ''].includes(f.type)) continue;
    if (f.getAttribute('role') === 'combobox') {
      if (!selectedText(f)) add(f, {kind: 'combobox', type: 'combobox', question: labelOf(f), options: []});
      continue;
    }
    add(f, {kind: 'text', type: f.type, question: labelOf(f), options: []});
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
    const combo = box.querySelector('input[role="combobox"]');
    if (combo) {
      if (!combo.value.trim()) add(combo, {kind: 'autocomplete', type: 'autocomplete', question, options: []});
      continue;
    }
    // One checkbox under a required title (a certification / acknowledgement): the title and the box's own label are the question.
    const boxes = [...box.querySelectorAll('input[type="checkbox"], [role="checkbox"]')];
    if (boxes.length === 1) {
      const c = boxes[0];
      if (!(c.checked || c.getAttribute('aria-checked') === 'true')) {
        const own = c.labels && c.labels[0] ? clean(c.labels[0].textContent) : '';
        seenCheckbox.add(c);
        add(c, {kind: 'checkbox', type: 'checkbox', question: clean(question + ' ' + own), options: []});
      }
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
  // A titled group of short-labelled boxes ("How did you hear about us?": Careers site, LinkedIn, ...) is ONE question; a consent
  // or long-labelled box is never part of a group, so acknowledgements keep their own one-box-one-question path.
  const consentish = /agree|acknowledg|consent|certif|confirm|privacy|terms|declar|attest|authori[sz]/i;
  const boxText = b => { const l = optionLabel(b); return clean(l ? l.textContent : b.value); };
  const groupTitle = (a, boxes) => {
    const noInput = n => n && !n.querySelector('input') && !boxes.some(b => b.labels && [...b.labels].includes(n));
    const lg = a.querySelector('legend');
    if (noInput(lg) && clean(lg.textContent)) return clean(lg.textContent);
    const ids = a.getAttribute('aria-labelledby'), named = ids && document.getElementById(ids.split(/\s+/)[0]);
    if (noInput(named) && clean(named.textContent)) return clean(named.textContent);
    if (clean(a.getAttribute('aria-label'))) return clean(a.getAttribute('aria-label'));
    for (const n of a.querySelectorAll('label, [class*="label"], [class*="title"], h1, h2, h3, h4, h5, h6, p')) {
      if (noInput(n) && clean(n.textContent) && (n.compareDocumentPosition(boxes[0]) & Node.DOCUMENT_POSITION_FOLLOWING)) return clean(n.textContent);
    }
    let prev = a.previousElementSibling;
    while (prev && !clean(prev.textContent)) prev = prev.previousElementSibling;
    return prev && noInput(prev) && clean(prev.textContent).length < 300 ? clean(prev.textContent) : '';
  };
  const boxGroup = c => {
    const depth = (b, top) => { let d = 0; for (let n = b; n && n !== top; n = n.parentElement) d++; return d; };
    let a = c.parentElement;
    for (let i = 0; i < 4 && a && a !== el; i++, a = a.parentElement) {
      const boxes = [...a.querySelectorAll('input[type="checkbox"]')];
      if (boxes.length < 2) continue;
      const labels = boxes.map(boxText);
      if (labels.some(t => !t || t.length > 80 || consentish.test(t))) return null;
      if (new Set(boxes.map(x => depth(x, a))).size !== 1) return null;  // the options of one question sit alike under it
      const title = groupTitle(a, boxes);
      return title ? {node: a, boxes, title, labels} : null;
    }
    return null;
  };
  for (const c of el.querySelectorAll('input[type="checkbox"]')) {
    if (c.checked || c.disabled || !required(c) || seenCheckbox.has(c)) continue;
    if (!shown(c) && !(c.labels && shown(c.labels[0]))) continue;
    const g = boxGroup(c);
    if (g) {
      g.boxes.forEach(b => seenCheckbox.add(b));
      if (g.boxes.some(b => b.checked)) continue;  // one already ticked: the group is answered
      const q = out.length;
      g.boxes.forEach((b, n) => { b.setAttribute('data-hunt-opt', q + '-' + n);
        const lbl = optionLabel(b); if (lbl) lbl.setAttribute('data-hunt-lbl', q + '-' + n); });
      add(g.node, {kind: 'checkgroup', type: 'checkbox', question: g.title, options: g.labels});
      continue;
    }
    add(c, {kind: 'checkbox', type: 'checkbox', question: labelOf(c), options: []});
  }
  return out;
}"""

# Free-text questions answered from fixed outward quotes (D:/hunt/CLAUDE.md), never by the LLM.
_FIXED_ANSWERS = (
    # Joining time, never a past start ("when did you start at ..."): the 30-day notice quote.
    # Anchored on joining intent ("can/will/are you ... start", "earliest start date") so interview,
    # call or assessment logistics ("start a call", "join a call") never get the notice quote.
    (re.compile(r'notice|how soon\b.{0,40}\b(join|start)'
                r'|\bwhen\b.{0,25}\b(can|could|would|will|are)\s+you\b.{0,20}\b(start|join|begin)\b'
                r'(?!\s+(a|an|the|your|our|my|this|receiving)\b)'
                r'|\b(earliest|available|desired|preferred|expected|possible)\s+(start|joining)\s+date'
                r'|\bavailability\s+to\s+(start|join)\b(?!\s+(a|an|the|your|our|my|this)\b)', re.I), '30 days'),
    (re.compile(r'expect\w*.*(ctc|salary|compensation|pay)|(ctc|salary|compensation|pay).*expect', re.I), '35 LPA (INR 3,500,000 per year)'),
    (re.compile(r'current.*(ctc|salary|compensation|pay)', re.I), '22 LPA CTC'),
)
# The 22 / 35 LPA quotes are TOTAL gross annual CTC. A label asking for a part of it (fixed, variable, base, bonus, stock), a net or
# in-hand figure, a hike / increment / percentage, a band, a date, a payroll detail or a one-off payment is a different fact: parked.
_COMP_SUBTYPE = re.compile(r'\b(fixed|variable|base|basic|bonus\w*|incentives?|stock|esops?|equity|rsus?|shares?|commissions?|allowances?|perks?|benefits?|'
                           r'gross|net|take[- ]?home|in[- ]?hand|hikes?|increments?|raises?|percent\w*|percentage|band|grade|slab|date|slips?|payroll|payments?|payable|payday|paycheck|paying|'
                           r'currency|joining|signing|retention|relocation|quarter\w*|qtr|fortnight\w*|bi[- ]?weekly|rate|deduct\w*|tax\w*|pf|'
                           r'provident|gratuity|insurance|reimburse\w*|history|reason|breakup|break[- ]?up|structure|components?|per\s+h\w*|pm|p\.m|hr)\b'
                           r'|%|/\s*h\b|excluding|including|without|before|after', re.I)
# A numeric box takes the comp figure only when the whole label is the plain ask, with at most one INR / per-year / lakh unit.
_PLAIN_COMP_UNIT = (r'(?:inr|rs\.?|rupees?|lpa|lakhs?|lacs?|per\s+(?:year|annum)|p\.?a\.?|annual|yearly'
                    r'|(?:inr|rs\.?|rupees?)\s+per\s+(?:year|annum|annually)|in\s+(?:inr|rs\.?|rupees?|lpa|lakhs?|lacs?)(?:\s+per\s+(?:year|annum))?)')
_PLAIN_COMP_LABEL = re.compile(r'(?:what\s+(?:is|are)\s+)?(?:your\s+)?(?:(?:current|expected|present)\s+)?(?:(?:annual|yearly|total)\s+)?'
                               r'(?:ctc|salary|compensation|pay)(?:\s+expectations?)?'
                               rf'(?:\s+{_PLAIN_COMP_UNIT}|\s*\(\s*{_PLAIN_COMP_UNIT}\s*\))?\s*:?', re.I)
# A numeric box (<input type=number>) cannot take "35 LPA": Playwright raises a bare Error. It gets the INR amount per year
# (35 LPA = 3500000, 22 LPA = 2200000), the lakh figure when the label asks in LPA / lakhs, and the notice quote in days when the
# label says days. A bare box (no currency or lakh/LPA unit in its label) gets the INR amount ONLY for a job in India: on a US / EU
# form the same number would read as 3.5 million in the local currency. A label naming any other currency, a monthly / hourly /
# weekly period, thousands / millions / crores / a bare K, L, M or Cr unit, '000, a range or a minimum / maximum is parked.
_LPA_QUOTE = re.compile(r'^(\d+) LPA\b')
_LAKH_UNIT = re.compile(r'\b(lpa|lakhs?|lacs?)\b', re.I)
_OTHER_CURRENCY = re.compile(r'\b(usd|eur|gbp|cad|aud|sgd|aed|chf|jpy|dollars?|euros?|pounds?)\b|[$€£]', re.I)
_INR_CURRENCY = re.compile(r'\b(inr|rs|rupees?)\b|₹', re.I)
_NOT_PER_YEAR = re.compile(r'month|hour|week|daily|per day|/\s*(mo|hr|wk|day)\b|thousand|million|\bcrores?\b', re.I)
_AMBIGUOUS_UNIT = re.compile(r"(?<![\w])\d*\s*k\b|['’`]\s*0{3}|\b0{3}s?\b|\bcr\b|\b(?:mn|mm|bn)\b"
                             r"|\b(?:in|of)\s+(?:k|l|m|cr|mn)\b(?!\w)|\(\s*(?:k|l|m|cr|mn)\s*\)"
                             r"|\branges?\b|\bmin(?:imum)?\b|\bmax(?:imum)?\b|\bbetween\b|\bfrom\b.{0,30}\bto\b|\d\s*(?:-|to)\s*\d", re.I)


def _fixed_text_answer(question: str, input_type: str, job_country: str | None = None) -> str | None:
    '''The fixed outward quote for a free-text question, shaped for the input it goes into. None: no fixed answer (the question
    is open); '': a fixed answer exists but this numeric box cannot take it truthfully (park).'''
    if _RESIDENCE_QUESTION.fullmatch(_normalize_label(question)):
        return '' if input_type == 'number' else 'India'
    value = next((v for pattern, v in _FIXED_ANSWERS if pattern.search(question)), None)
    if value is not None and 'LPA' in value and _COMP_SUBTYPE.search(question):
        return ''  # a part of the pay, a net figure, a hike, a date ...: not the total CTC the quote states
    if value is None or input_type != 'number':
        return value
    lpa = _LPA_QUOTE.match(value)
    if lpa:
        if not _PLAIN_COMP_LABEL.fullmatch(_normalize_label(question)):
            return ''  # a numeric box is typed only for the plain "Expected CTC (in LPA)" kind of label
        if (_NOT_PER_YEAR.search(question) or _AMBIGUOUS_UNIT.search(question) or _OTHER_CURRENCY.search(question)
                or (_LAKH_UNIT.search(question) and _INR_CURRENCY.search(question) and re.search(r'\b(thousands?|crores?)\b', question, re.I))):
            return ''
        if _LAKH_UNIT.search(question):
            return lpa.group(1)
        if not _INR_CURRENCY.search(question) and job_country != 'india':
            return ''  # a bare amount is INR only for a job in India
        return str(int(lpa.group(1)) * 100000)
    days = re.match(r'^(\d+) days$', value)
    return days.group(1) if days and re.search(r'\bdays?\b', question, re.I) else ''
# Facts not in the persona or identity/secret fields: leave unanswered so the job is parked.
# A street address / postal code is never in the persona, so it is parked rather than generated.
_PARK_QUESTION = re.compile(r'password|passport|aadhaar|\bpan\b|ssn|social security|date of birth|\bdob\b'
                            r'|(?<!mail )(?<!mail-)(?<!mail)(?<!\bip )(?<!site )(?<!web )(?<!url )\baddress\b'
                            r'|\bzip\b|postal\s*code|post\s?code|\bpin\s?code\b', re.I)
# Facts only a record could settle (school grades, past employer counts): never guessed.
_ACADEMIC_FACT = re.compile(r'high[- ]school|\bgrades?\b|native[- ]language|mother tongue|(number|how many)\s+(of\s+)?companies', re.I)
_EVASIVE_ANSWER = re.compile(r"not available|don't have|do not have|cannot provide|\bn/a\b|not sure"
                             r"|upon request|(available|provided?) on request|will provide|to be (shared|discussed)", re.I)
# Required markers: '*', Lever's heavy asterisk U+2731 and its look-alikes.
_REQ_MARK = re.compile(r'[*✱✲✳∗＊]')
_FIRST_NAME_LABEL = re.compile(r'^(legal\s+)?(first|given)\s+name\s*(\(.*\))?\s*:?$')
_LAST_NAME_LABEL = re.compile(r'^(legal\s+)?(last|family|sur)\s?name\s*(\(.*\))?\s*:?$')
# Questions settled by fixed facts when the answer is one of the listed options.
_NATIONALITY_QUESTION = re.compile(r'\b(nationalit\w*|citizenship)\b', re.I)
# Needs a residence term ("based" alone is also how a role's location is asked) and must not be about the role.
_WORK_COUNTRY_QUESTION = re.compile(r'country.{0,40}\b(currently|reside|residing|live|living)\b'
                                    r'|\b(currently|reside|residing|live|living)\b.{0,30}country', re.I)
_ROLE_REF = re.compile(r'\b(role|job|position|opening|vacancy|office|team|company)\b', re.I)
_EEO_QUESTION = re.compile(r'\b(gender|race|ethnic\w*|veteran|disabilit\w*|sexual orientation|pronouns?)\b', re.I)
_DECLINE_OPTION = re.compile(r"prefer not|decline|do(?: not|n't) (?:wish|want)|rather not|not to (?:say|disclose)", re.I)
_INDIA_OPTION = re.compile(r'\s*(india|indian)\s*', re.I)
# A "location" question about willingness or preference, not about where he is: never typed into.
_NOT_A_PLACE = re.compile(r'relocat|willing|open to|comfortable|prefer', re.I)
_LOCATION_QUESTION = re.compile(r'locat|\bcity\b|where.{0,30}(based|live|reside)', re.I)
# A plain text / combobox box is promoted to "his own city" only when its label is not about a company office, hub, preferred place or
# the job he is applying to ("Which office location are you applying to?"): those are not where he lives.
_NOT_HIS_CITY = re.compile(r'office|appl(?:y|ying|ied|ication)|preferred|\bhubs?\b|relocat'
                           r'|employer|company|previous|former|prior|birth|\bborn\b|spouse|partner|universit|college|school|interview|desired|interest\w*'
                           r'|\bjob\b|\bwork\w*|\brole\b|permanent|hometown|branch|nearest|closest|consider|would\s+like|\bwant|\bwish', re.I)
# Contact fields answered only from settings (APPLICANT_PHONE / APPLICANT_LINKEDIN_URL); unset = park.
# The label must BE the contact field ("Phone number", "LinkedIn profile"); a question that merely
# mentions the word ("mobile app experience", "heard about us on LinkedIn?") is a normal question.
_PHONE_WORD = r'(tele)?phone|mobile|cell|whatsapp'
_PHONE_FIELD = re.compile(rf'^(your\s+)?((primary|personal|home|work|mobile|cell|contact)\s+)?({_PHONE_WORD}|contact)'
                          rf'(\s*/\s*({_PHONE_WORD}))?(\s+(number|no\.?|#))?(\s*\(.*\))?\s*:?$', re.I)
_PHONE_ASK = re.compile(rf'\b({_PHONE_WORD}|contact)\s*(number|no\b|#)|whatsapp|\btelephone\b', re.I)
_LINKEDIN_FIELD = re.compile(r'^(your\s+)?linked\s?in(\s+(profile|url|profile url|link|profile link))?(\s*\(.*\))?\s*:?$', re.I)
_LINKEDIN_ASK = re.compile(r'linked\s?in.{0,30}\b(profile|url|link)\b|\b(profile|url|link)\b.{0,30}linked\s?in', re.I)
# His own GitHub profile ("Link to your Github profile", "GitHub (we'll need this for the SuperDay)"); a repo, project or "include a link" question is not.
_GITHUB_FIELD = re.compile(r'^(your\s+)?(link\s+to\s+your\s+)?git\s?hub(\s+(profile|url|profile url|link|profile link))?(\s*\((?:optional|required|recommended|we(?:\'|\s)?ll need this[^()]*|we need this[^()]*)\))?\s*:?$', re.I)
_GITHUB_ASK = re.compile(r'^(please\s+)?(share|provide|enter|add|include)?\s*(a\s+)?link\s+to\s+your\s+git\s?hub(\s+profile)?$', re.I)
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
_AUTHORIZED_QUESTION = re.compile(
    r'authori[sz]ed to work|right to work|eligible to work|legally (able|permitted) to work|\b(permitted|allowed) to work'
    r'|\bentitled\b|\bable to work\b|\bauthori[sz]ation\s+to\s+work\b'
    # "Do you (currently) have unrestricted work authorization in/for <country>?"
    r'|\bhave\s+(?:(?:the|an?|current|valid|unrestricted|full|legal|lawful|permanent|existing)\s+)*(?:work|employment)\s+authori[sz]ation\s+(?:in|for)\b',
    re.I)
# Work authorization and sponsorship are answered ONLY when the whole normalized label fully matches (re.fullmatch) one of the templates
# below, with the place an enumerated one (see _work_place). Any other label that looks like an authorization, sponsorship or visa question
# (the broad detector above, _NEEDS_SPONSOR_QUESTION, _WORK_STATUS) parks. An allow-list, never a deny-list of words.
_LABEL_LEAD = re.compile(r"^please\s+(?:confirm|indicate|state|advise|specify)\s+(?:whether|if)\s+", re.I)
# A trailing "(i.e. H1-B, TN, OPT)" / "(e.g. H-1B or F-1 OPT status)" only lists visa types: stripped so the standard US sponsorship
# question reaches the allow-list. Only visa-type tokens are allowed inside; any other parenthetical stays and the label parks.
_VISA_TOKEN = r"(?:h-?1-?b|h-?4|tn|opt|cpt|stem|f-?1|j-?1|l-?1|o-?1|e-?3|green card|visa|visas|status|etc\.?|or|and)"
_LABEL_TAIL = re.compile(r"\s*\(required\)\s*$|[\s?*]+$"
                         rf"|\s*\((?:i\.e\.?|e\.g\.?|ie|eg|such as|for example),?\s+{_VISA_TOKEN}(?:[\s,/]+{_VISA_TOKEN})*\s*\)\s*$", re.I)
_WORK_ADVERBS = r"(?:(?:currently|legally|lawfully) )*"
# "for any employer" only restates that the authorization is not tied to one employer: the same fact.
_ANY_EMPLOYER = r"(?:,? for any employer)?"
# "now or in the future" in the wordings the forms use: "now or will you in the future", "now, or in the future,", "now or at any point in the future".
_NOW_OR_FUTURE = r"(?:now,? or (?:will you )?(?:at any (?:point|time) )?in the future,? )?"
# "your country of residence" / "your current location" is where he lives and is a citizen: India (named group `home`, never `place`).
# These templates come first so the general `place` ones never see them.
_HOME_COUNTRY = r"your (?:current )?country of residence"
_AUTHORIZATION_TEMPLATES = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:are you|you are) {_WORK_ADVERBS}(?:authori[sz]ed|eligible|permitted) to work in (?P<home>{_HOME_COUNTRY}){_ANY_EMPLOYER}",
    rf"(?:are you|you are) {_WORK_ADVERBS}(?:authori[sz]ed|eligible|permitted) to work in (?P<place>.+?){_ANY_EMPLOYER}",
    rf"do you {_WORK_ADVERBS}have (?:the )?(?:legal )?(?:right|authori[sz]ation) to work in (?P<place>.+?){_ANY_EMPLOYER}",
    rf"do you {_WORK_ADVERBS}have (?:(?:an?|the) )?(?:(?:unrestricted|valid|legal|full|lawful) )*(?:work|employment) authori[sz]ation (?:in|for) (?P<place>.+?){_ANY_EMPLOYER}",
    # Place-less: "the appropriate work authorization for this role" is the job's country (parks when that is unknown).
    rf"do you {_WORK_ADVERBS}have (?:the )?(?:appropriate|required|necessary|proper) (?:work|employment) authori[sz]ation(?: for (?:this|the) (?:role|job|position))?{_ANY_EMPLOYER}",
))
_SPONSORSHIP_TEMPLATES = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:will|do) you,? {_NOW_OR_FUTURE}require (?:(?:(?:employment|work)(?:[- ]based)? )?visa )?sponsorship to continue working in (?P<home>{_HOME_COUNTRY})",
    rf"(?:will|do) you,? {_NOW_OR_FUTURE}require sponsorship for a visa to remain in (?P<home>your current location|{_HOME_COUNTRY})",
    rf"(?:will|do) you,? {_NOW_OR_FUTURE}require (?:(?:(?:employment|work)(?:[- ]based)? )?visa )?sponsorship"
    r"(?: to work| for (?:work authori[sz]ation|employment(?: visa)?(?: status)?|a work visa))?(?: in (?P<place>.+))?",
    r"(?:will|would) you need (?:(?:employment )?visa )?sponsorship(?: to work in (?P<place>.+))?",
    # "Do you, now or in the future, require a work permit, visa, or additional right to work support for <the country you apply to>?"
    rf"(?:will|do) you,? {_NOW_OR_FUTURE}require (?:a )?work permit,? (?:a )?visa,? or (?:any )?additional right to work support"
    r"(?: (?:for|in) (?P<place>.+))?",
))


# "What is your current country of residence": he lives in India. Answered ONLY for this whole-label shape; the option has to be exactly
# "India" (a free-text box gets "India"). Any other label naming a country of residence parks.
_COUNTRY_OF_RESIDENCE = re.compile(r'country\s+of\s+residence', re.I)
_RESIDENCE_QUESTION = re.compile(r"(?:please (?:select|enter|choose|provide|confirm) )?(?:what(?: is|'s) )?(?:your )?(?:current )?country of residence", re.I)


def _normalize_label(question: str) -> str:
    """The label with whitespace collapsed, trailing '?', '*' and '(required)' and a leading "please confirm/indicate whether|if" removed.
    Case is kept: the place slot is matched case-sensitively where it must be (US vs "us", IN vs "in")."""
    text = ' '.join(question.replace('’', "'").replace('‘', "'").split())
    while True:
        stripped = _LABEL_TAIL.sub('', text)
        if stripped == text:
            break
        text = stripped
    return _LABEL_LEAD.sub('', text, count=1)


# Sanctioned-country citizenship/residence list ("citizen or resident of Cuba, Iran, North Korea, Syria or Crimea ..."): he is an
# Indian citizen living in India, so exactly that question over a list of at least two sanctioned countries (and nothing else) is "No".
_SANCTIONED_COUNTRIES = re.compile(r'\b(cuba|iran|north korea|syria|crimea|russia|belarus|venezuela|sudan)\b', re.I)
_SANCTIONED_DEMONYMS = re.compile(r'\b(cuban|iranian|syrian|russian|belarusian|venezuelan|sudanese|crimean|north korean|dprk)s?\b', re.I)
_SANCTION_NAME = r"(?:cuba|iran|north korea|syria|crimea(?: region(?: of ukraine)?)?|russia|belarus|venezuela|sudan)"
_SANCTION_LIST = rf"{_SANCTION_NAME}(?:(?:\s*,\s*(?:or\s+|and\s+)?|\s*/\s*|\s+or\s+|\s+and\s+){_SANCTION_NAME})+"
_SANCTION_QUESTION = re.compile(
    rf"(?:are you|you are|is your) (?:either )?(?:an? )?(?:citizen|national|resident|ordinarily resident)"
    rf"(?: or (?:an? )?(?:citizen|national|resident))* of (?:any of )?(?:the following(?: countries)?:? )?{_SANCTION_LIST}\.?", re.I)
# Any other label that names a sanctioned country or demonym parks, unless it is a plain skill question (language, experience ...) with no
# word about status, residence, origin or travel.
_SANCTION_TIES = re.compile(
    r"\b(citizen\w*|national\w*|resid\w+|live[sd]?|living|born|birth\w*|origin|descent|ancest\w+|passport\w*|from|based|located|"
    r"travel\w*|visit\w*|visa|ethnic\w*|heritage|ties|connection\w*|family|relatives?)\b", re.I)
_SANCTION_SKILL = re.compile(r"\b(experience|years?|languages?|fluen\w*|speak\w*|proficien\w*|translat\w*|locali[sz]\w*|market|content|skills?)\b", re.I)


def _named_sanctioned(question: str) -> set[str]:
    return {m.group(1).lower() for m in _SANCTIONED_COUNTRIES.finditer(question)}


def _sanctioned_country_question(question: str) -> bool:
    """True only when the whole normalized label fully matches "(are you|you are|is your) (a) citizen|national|resident (or ...) of
    (any of) (the following countries:) <list of 2+ sanctioned countries>" and nothing else (India absent by construction)."""
    label = _normalize_label(question)
    return bool(_SANCTION_QUESTION.fullmatch(label)) and len(_named_sanctioned(label)) >= 2


def _sanctioned_mention(question: str) -> bool:
    """True for ANY label naming a sanctioned country or demonym ("Cuban", "Iranian or Syrian national") that is not a plain skill
    question: the ones not answered 'No' park, they are never left to the choice LLM."""
    if not (_named_sanctioned(question) or _SANCTIONED_DEMONYMS.search(question)):
        return False
    return bool(_SANCTION_TIES.search(question)) or not _SANCTION_SKILL.search(question)


# "Do you need a work visa?" / "Will you require a visa or work permit to work in <country>?" are the sponsorship question.
_NEEDS_SPONSOR_QUESTION = re.compile(r'\b(require|need)\w*\b.{0,60}\b(sponsor|visa|work\s+permit)', re.I)
_WORK_STATUS = re.compile(r'authori[sz]|sponsor|visa|citizen|work permit|right to work|eligible to work|u\.?s\.? person|green\s*card|permanent residen'
                          r'|legally\s+(?:\w+\s+){0,3}?(?:work|employ\w*|allowed|permitted)|eligib\w*\s+(?:for|to)\s+(?:\w+\s+){0,2}?employ\w*'
                          r'|employment\s+(?:eligib\w*|authori[sz]\w*|status|rights?)|immigration|work\s+(?:rights?|status)'
                          r'|export\s+control|\bh-?1b\b', re.I)
# OCI / PIO / a foreign passport: he is an Indian citizen holding an Indian passport (D:/hunt/CLAUDE.md), so these are "No".
# "Foreign national" is relative to the job's country, so it is answered only for a job in India. A negated question, or a
# data field about the passport (number, expiry ...), is never answered blind.
_FOREIGN_HOLDER = re.compile(r'overseas citizen(ship)? of india|\bpio\b|foreign passport', re.I)
# "OCI" alone is also Oracle Cloud Infrastructure: it counts as the card only beside card/status wording, and never beside
# cloud/skill wording (those questions go to the normal path, never to a blind "No").
_OCI = re.compile(r'\boci\b', re.I)
_OCI_CONTEXT = re.compile(r'\b(card\w*|holder\w*|status|overseas|citizen\w*|foreign\w*|passport\w*|pio|national\w*|renew\w*|valid|expired)\b', re.I)
_OCI_NOT_A_CARD = re.compile(r'cloud|infrastructure|oracle|experience|years?\b|certif|proficien|compute|skill|hear about|'
                             r'architect\w*|associate|admin\w*|developer\w*|engineer\w*|kubernetes|\boke\b|professional|'
                             r'specialist|training|course|exam\w*|badge|credential\w*', re.I)
# "hold OCI" / "applied for OCI" with no card wording and no cloud wording could be either sense: it parks, never a blind "No".
_OCI_HOLD_OR_APPLY = re.compile(r'\b(hold\w*|appl(?:y|ied|ying))\b', re.I)
# "Person of Indian origin" is a descent, not the card: he IS of Indian origin, so on its own it is never answered "No".
_PIO_DESCENT = re.compile(r'person of indian origin', re.I)
# What is left once the holder phrases are removed: any other status joined to them ("Indian citizen or OCI", "resident, citizen
# or OCI", "OCI or a foreign national requiring a visa", "Indian passport or OCI") is a different question, so it parks.
_HOLDER_PHRASES = re.compile(r'overseas citizen(ship)? of india|person of indian origin|foreign national|foreign passport|\boci\b|\bpio\b', re.I)
_HOLDER_COMPOUND = re.compile(r'\b(or|and|citizen\w*|national\w*|resident\w*|visa|permit|authori[sz]\w*|sponsor\w*|eligib\w*|'
                              r'passport|indian?|origin|nationality)\b|/', re.I)
_FOREIGN_NATIONAL = re.compile(r'foreign national', re.I)
# The holder / foreign-national answers are facts about HIM only: a spouse, parent, employer ... is someone whose status is not
# in his files, so any third-party subject parks.
_THIRD_PARTY = re.compile(r'\b(spouse|wife|husband|partner|parents?|mother|father|famil\w*|relatives?|siblings?|brother|sister|'
                          r'child\w*|son|daughter|dependents?|manager|employer|reference|guardian|anyone|someone|members?)\b', re.I)
_FOREIGN_NEGATED = re.compile(r"\bnon[- ]|\bnot\b|n't\b|\bwithout\b|\bother than\b|\bexcept\b", re.I)
_FOREIGN_DATA_FIELD = re.compile(r'number|\bno\.|expir|issued|details|\bid\b|country of|\bwhich\b|\bwhat\b|specify|name of', re.I)
# A history / validity / plan question about the card or passport is a fact that is not in his files: it parks.
_FOREIGN_HISTORY = re.compile(r'\bever\b|applied|\bapply\b|\bplan\w*|\bvalid\w*|expired|\brenew\w*|previous\w*|former\w*|\bhad\b|\bheld\b', re.I)
# A card/holder word: a "PIO" question without one may mean descent, not the card.
_CARD_WORD = re.compile(r'\bcard\w*|\bholder\w*', re.I)


def _foreign_holder(question: str) -> bool:
    """True when the question asks about an OCI/PIO card or a foreign passport (not Oracle Cloud Infrastructure)."""
    if _FOREIGN_HOLDER.search(question):
        return True
    return bool(_OCI.search(question) and _OCI_CONTEXT.search(question) and not _OCI_NOT_A_CARD.search(question))
_INDIA_PLACE = re.compile(
    r'\bindia\b|\b(bengaluru|bangalore|blr|mumbai|delhi|new delhi|ncr|noida|gurgaon|gurugram|hyderabad|pune|chennai|'
    r'kolkata|ahmedabad|thane|navi mumbai|kochi|cochin|coimbatore|jaipur|chandigarh|mohali|indore|vadodara|'
    r'trivandrum|thiruvananthapuram|lucknow|bhubaneswar|nagpur|mysore|mysuru|visakhapatnam|surat|goa|'
    r'karnataka|maharashtra|telangana|tamil nadu|kerala|gujarat|haryana|uttar pradesh|west bengal|rajasthan)\b', re.I)
# A bare ", IN" / "IN" is NOT India: it is the US state code for Indiana ("Indianapolis, IN"). A location counts as
# Indian only when it names India or an Indian city/state; "Bengaluru, IN" still matches through "Bengaluru", while
# "Remote, IN" leaves the job country unknown so the place-less authorization/sponsorship questions park.
_INDIA_LOCATION = _INDIA_PLACE
_FOREIGN_PLACE = re.compile(
    r'\b(united states|united kingdom|america|canada|europe|eu|emea|germany|france|ireland|netherlands|spain|'
    r'poland|portugal|italy|switzerland|sweden|australia|new zealand|singapore|japan|china|israel|dubai|uae|'
    r'brazil|mexico|london|new york|san francisco|seattle|boston|austin|toronto|berlin|amsterdam|paris|tel aviv)\b'
    r'|(?<!\w)(?-i:U\.S\.(?:A\.)?|U\.K\.)(?!\w)|(?-i:\b(?:the|in|to|within|of)\s+(?:US|USA|UK)\b|^(?:US|USA|UK)\b|[,\-(/]\s*(?:US|USA|UK)\b)'
    r'|(?-i:,\s*(?:CA|NY|WA|TX|MA|IL|CO|GA|NJ|VA|NC|PA|FL|OR|UT|AZ|MN|OH|MI|MD)\b)', re.I)
# "the country where this role is located": the one non-place slot a work-authorization question may name; it resolves to the job's country.
_WORK_ROLE_COUNTRY = re.compile(
    r'the\s+country\s+(?:where|in\s+which)\s+(?:this|the)\s+(?:role|job|position)(?:\s+you\s+are\s+applying\s+(?:for|to))?\s+is\s+(?:located|based)'
    # "the country where you are applying to work": the country of the job he is applying to
    r'|the\s+country\s+(?:where|in\s+which)\s+you\s+are\s+applying(?:\s+to\s+work)?'
    # "the country for which you are applying": the same job country
    r'|the\s+country\s+for\s+which\s+you\s+are\s+applying(?:\s+to\s+work)?',
    re.I)


def _job_country(location: str | None) -> str | None:
    """'india' / 'abroad' when the job's location says so plainly; None for unknown, remote-anywhere or
    mixed (the caller parks rather than guess)."""
    location = location or ''
    india, foreign = bool(_INDIA_LOCATION.search(location)), bool(_FOREIGN_PLACE.search(location))
    if india != foreign:
        return 'india' if india else 'abroad'
    return None


def _work_place(place: str, job_country: str | None) -> str | None:
    """'india' / 'abroad' for a place slot that IS one enumerated place (India and the Indian places in _INDIA_PLACE, the named foreign
    places in _FOREIGN_PLACE), the job's country for "the country where this role is located"; None for anything else."""
    place = place.strip()
    if _WORK_ROLE_COUNTRY.fullmatch(place):
        return job_country
    for candidate in (place, re.sub(r'^the\s+', '', place, flags=re.I), place.rstrip('.')):
        if _INDIA_PLACE.fullmatch(candidate):
            return 'india'
        if _FOREIGN_PLACE.fullmatch(candidate):
            return 'abroad'
    return None


def _work_authorization_fact(label: str, job_country: str | None) -> str:
    """'yes' / 'no' only when the WHOLE normalized label fully matches one authorization / sponsorship template with an enumerated
    place; every other authorization, sponsorship or visa wording parks. Authorized only in India, sponsorship needed everywhere else."""
    for templates, authorized in ((_AUTHORIZATION_TEMPLATES, True), (_SPONSORSHIP_TEMPLATES, False)):
        for template in templates:
            match = template.fullmatch(label)
            if match is None:
                continue
            groups = match.groupdict()
            place = groups.get('place')
            country = 'india' if groups.get('home') else _work_place(place, job_country) if place else job_country
            if country is None:
                return 'park'
            return ('yes' if country == 'india' else 'no') if authorized else ('no' if country == 'india' else 'yes')
    return 'park'


def _yes_no_fact(question: str, job_country: str | None) -> str | None:
    """'yes' / 'no' for questions settled by fixed facts, 'park' for a work-status question that cannot
    be answered for sure, None for a question these facts do not cover."""
    question = question.replace('\u2019', "'").replace('\u2018', "'")  # "don\u2019t" negates exactly like "don't"
    label = _normalize_label(question)
    fact = _work_authorization_fact(label, job_country)
    if fact != 'park':
        return fact  # the whole label fully matched one authorization / sponsorship template
    if _AUTHORIZED_QUESTION.search(question) or _NEEDS_SPONSOR_QUESTION.search(question):
        return 'park'
    if _COUNTRY_OF_RESIDENCE.search(label):
        return None if _RESIDENCE_QUESTION.fullmatch(label) else 'park'  # only the plain question is his India; every other wording parks
    if _sanctioned_country_question(question):
        return 'no'  # an Indian citizen living in India is no citizen or resident of Cuba, Iran, North Korea, Syria ...
    if _sanctioned_mention(question):
        return 'park'  # any other label naming a sanctioned country (someone else, a history, a birthplace ...): never left to the choice LLM
    holder, national = _foreign_holder(question), _FOREIGN_NATIONAL.search(question)
    if (not holder and _OCI.search(question) and _OCI_HOLD_OR_APPLY.search(question)
            and not _OCI_NOT_A_CARD.search(question)):
        return 'park'  # "Do you hold an OCI?": the card or an Oracle Cloud Infrastructure credential, unknowable
    if _PIO_DESCENT.search(question) and (not holder or not _CARD_WORD.search(question)):
        return 'park'  # descent, not the card: he IS of Indian origin
    if (holder or national) and _THIRD_PARTY.search(question):
        return 'park'  # "Is your spouse an OCI cardholder?": someone else's status, unknown
    if (holder or national) and _FOREIGN_HISTORY.search(question):
        return 'park'  # ever held / applied for / valid / expired / renew: a history fact, not today's status
    if (holder or national) and not _FOREIGN_DATA_FIELD.search(question):
        if _FOREIGN_NEGATED.search(question) or _HOLDER_COMPOUND.search(_HOLDER_PHRASES.sub(' ', question)):
            return 'park'
        return 'no' if holder or job_country == 'india' else 'park'
    if _WORK_STATUS.search(question):
        return 'park'  # citizenship, visa, export-control status: never left to a guess
    if _AGE_QUESTION.search(question) and not _AGE_NEGATED.search(question):
        return 'yes'
    return None


def _contact_answer(question: str, input_type: str, settings) -> str | None:
    """The configured phone/LinkedIn for a contact field, '' when that field is asked but not configured
    (or is any other link), None when the question is not a contact field."""
    q = _REQ_MARK.sub('', question).strip()
    if _NOT_APPLICANT_PHONE.search(q) and (input_type == 'tel' or _PHONE_TAIL.search(q)):
        return ''  # an emergency contact / referee / manager phone: never his number, never invented
    if input_type == 'tel' or _PHONE_FIELD.match(q):
        return settings.applicant_phone.strip()
    if _PHONE_ASK.search(q):
        return ''
    if _LINKEDIN_FIELD.match(q) or _LINKEDIN_ASK.search(q):
        return '' if _LINKEDIN_NOT_HIS.search(q) else settings.applicant_linkedin_url.strip()
    if _GITHUB_FIELD.match(q) or _GITHUB_ASK.match(q):
        return '' if _LINKEDIN_NOT_HIS.search(q) else (getattr(settings, 'applicant_github_url', '') or '').strip()
    if input_type == 'url' or _LINK_QUESTION.search(q):
        return ''
    return None


# Phones that are not the applicant's own (emergency contact, referee, manager ...): never typed with his number.
# The word must START a word: "Preferred phone" contains "referr" and "Apparent" contains "parent", and are his own.
# Other people named outright (employer, recruiter, friend, next of kin ...) must match a whole word; "of/for your <person>" names one too.
_NOT_APPLICANT_PHONE = re.compile(
    r'(?<![a-z])(emergency|referen|referee|referr|manager|guardian|parent|supervisor|spouse|alternat|secondary)'
    r'|(?<![a-z])(employers?|recruiters?|friends?|colleagues?|co-?workers?|team-?mates?|relatives?|kin|fathers?|mothers?|'
    r'siblings?|brothers?|sisters?|partner|husband|wife|nominee|hr)(?![a-z])'
    r'|\b(of|for)\s+(your|his|her|their)\s+(?!own\b|application\b|interview\b)[a-z]', re.I)
# A label that ends in a phone word ("Emergency contact phone", "Referee mobile number"): the field itself, not a
# question that merely mentions one.
_PHONE_TAIL = re.compile(rf'\b({_PHONE_WORD})(\s+(number|no\.?|#))?\s*(\(.*\))?\s*:?$', re.I)
_SUCCESS_TEXT_JS = """p => !!document.body
    && ![...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]), textarea, select')]
        .some(el => el.getClientRects().length)
    && new RegExp(p, 'i').test(document.body.innerText)"""
_MIN_NATIONAL_DIGITS = 10  # the shortest national number (India: 10) a dial-code-less widget may show on its own


def _digits(value) -> str:
    return re.sub(r'\D', '', value or '')


def _phone_matches(actual, expected) -> bool:
    """Digits-only phone comparison: intl-tel-input and Ashby reformat what is typed (spaces, dashes, +91). A widget with a
    separate dial-code select (+91) shows only the national number, so the digits may also differ from the stored number
    by a genuine country-code prefix: 1-3 digits, not starting with 0 (a trunk prefix), in front of a national number of
    at least 10 digits. A number that merely lost a digit ('000000000' for '9000000000') never matches."""
    a, e = _digits(actual), _digits(expected)
    if not e or not a:
        return False
    if a == e:
        return True
    shorter, longer = sorted((a, e), key=len)
    prefix = len(longer) - len(shorter)
    return (len(shorter) >= _MIN_NATIONAL_DIGITS and longer.endswith(shorter) and 1 <= prefix <= 3
            and not longer.startswith('0'))


def _banner_text(found) -> str:
    """A page's failure banner as it may be stored and shown: no control characters, one line, at most 200 characters."""
    if not isinstance(found, str):
        return ''
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f-\x9f]+', ' ', found)).strip()[:200].rstrip()


# A truthfulness certification ("I certify that the facts contained in this application are true and complete ...") states
# nothing about him beyond honesty. It is recognised by a certify/confirm/agree verb plus a truth word, and only when EVERY
# word is truthfulness vocabulary: any other content word ("5 years", "citizen", "degree", "18") is a fact claim, so it parks.
_CERT_VERB = re.compile(r'\b(certif(y|ies|ication)|confirm\w*|attest\w*|declar(e|es|ation)|affirm\w*|acknowledg\w*|agree\w*)\b', re.I)
_TRUTH_WORD = re.compile(r'\b(true|accurate|correct|complete|truthful|truthfully|accuracy)\b', re.I)
_TRUTH_CONSEQUENCE = re.compile(r'\b(termination|dismissal|disqualification|rejection|withdrawal)\s+(of\s+)?(my\s+)?'
                                r'(employment|application|candidacy|offer)\b')
_TRUTH_VOCABULARY = frozenset('''
    i we hereby do does am is are be been being was were will would may might can could shall should have has had that the this
    these those my our all any each every and or of to in on at by for with as it its if upon which such also further a an yes
    certify certifies certification confirm confirms attest attestation declare declaration affirm acknowledge acknowledges
    acknowledgement acknowledgment agree agrees
    facts fact information statements statement answers answer responses response details data contained provided given
    submitted furnished made application applications resume cv attachments attachment documents document including included
    herein above below following submission applicant
    true accurate correct complete truthful truthfully accuracy completely correctly accurately honest honestly
    best knowledge belief ability understand understanding false misleading incomplete inaccurate untrue omission omissions
    misrepresentation misrepresentations misstatement result results grounds cause disqualification rejection dismissal
    withdrawal consideration
    me other during hiring process recruitment selection company representations representation constitute constitutes
    obligation obligations notify promptly change changes disclose deemed relevant thereto comply failure'''.split())


# The employer's own name ("to Riveron Consulting, LLC"), its defined term ("The Company") and "if employed," are not claims about him.
_EMPLOYER_NAME = re.compile(r"\bto\s+(?:[A-Z][\w&.'-]*,?\s+){0,4}[A-Z][\w&.'-]*,?\s+"
                            r"(?:LLC|L\.L\.C\.|Inc|Incorporated|Ltd|Limited|Corp|Corporation|GmbH|PLC|LLP|Pvt|Co)\b\.?")
_DEFINED_TERM = re.compile(r'\(\s*["\u201c\u2018\']?(the\s+)?(company|employer|we|us)["\u201d\u2019\']?\s*\)', re.I)
_IF_EMPLOYED = re.compile(r'\bif\s+(i\s+am\s+)?(employed|hired|selected)\b,?')


def _truth_certification(label: str) -> bool:
    """True for a checkbox that only certifies that the application is truthful."""
    text = _DEFINED_TERM.sub(' ', _EMPLOYER_NAME.sub('to the company', _REQ_MARK.sub(' ', label or '')))
    text = _IF_EMPLOYED.sub(' ', text.lower().replace('\u2019', "'"))
    if not (_CERT_VERB.search(text) and _TRUTH_WORD.search(text)):
        return False
    text = _TRUTH_CONSEQUENCE.sub(' ', text)
    return all(word in _TRUTH_VOCABULARY for word in re.findall(r"[a-z']+|\d+", text))


# Persona location tokens that are not a city to type into a location box (region, work mode, state, country).
_NON_CITY_PLACE = re.compile(
    r'(ncr|national capital region|remote|hybrid|on-?site|anywhere|wfh|work from home|pan[- ]india|worldwide|global|flexible|'
    r'open to relocation|relocation|india|indian|karnataka|maharashtra|telangana|tamil nadu|kerala|gujarat|haryana|'
    r'uttar pradesh|west bengal|rajasthan|punjab|odisha|bihar|madhya pradesh|andhra pradesh)', re.I)


def _persona_places(location: str | None) -> tuple[list[str], str | None]:
    """(city tokens, lower-case country) from the persona's own location text ('Noida, India / NCR / Remote').
    Only what he gave: a region (NCR), a work mode (Remote) or a state is not a city and is never typed."""
    text = (location or '').strip()
    if not text:
        return [], None
    groups = [[p.strip() for p in group.split(',') if p.strip()] for group in re.split(r'\s*[/;|]\s*', text)]
    country = 'india' if any(p.lower() == 'india' for g in groups for p in g) else next(
        (g[-1].lower() for g in groups if len(g) > 1), None)
    cities: list[str] = []
    for group in groups:
        for part in group:
            part = re.sub(r'\bNCR\b', '', part, flags=re.I).strip(' -')
            if (len(part) > 2 and not _NON_CITY_PLACE.fullmatch(part) and part.lower() != country
                    and part.lower() not in (c.lower() for c in cities)):
                cities.append(part)
    if country is None and cities and _INDIA_LOCATION.search(text):
        country = 'india'
    return cities, country


# He lives in Noida (Delhi NCR) and his resume says "Delhi, India": when his own location names either, a location box is tried
# with Noida first and Delhi last (after any other city he gave), and only a suggestion that is in India is ever picked.
_NCR_HOME = {'noida', 'delhi', 'new delhi'}


def _place_queries(cities: list[str], country: str | None) -> list[str]:
    """The city names to type, in order. His NCR home (Noida / Delhi in his own location, India) becomes Noida first and
    Delhi as the last fallback; any other city list is typed as given."""
    queries = list(cities)
    if (country or '').lower() == 'india' and any(c.lower() in _NCR_HOME for c in queries):
        queries = ['Noida'] + [c for c in queries if c.lower() != 'noida']
        if not any(c.lower() in ('delhi', 'new delhi') for c in queries):
            queries.append('Delhi')
    return queries


_NOIDA_FIRST = re.compile(r'noida(?:\s+sector\s+\d+)?', re.I)
_DELHI_FIRST = re.compile(r'(?:new\s+)?delhi(?:\s+ncr)?', re.I)
_NOIDA_REST = frozenset({'uttar pradesh', 'india', 'gautam buddha nagar', 'gautam buddha nagar district'})
_DELHI_REST = frozenset({'delhi', 'new delhi', 'india', 'uttar pradesh', 'ncr', 'delhi ncr', 'nct', 'nct of delhi', 'national capital region',
                         'national capital territory', 'national capital territory of delhi'})


def _place_matches(city: str, country: str | None, suggestion: str) -> bool:
    """True when a location suggestion is the city he typed, in his country. For his NCR home the WHOLE suggestion has to be an
    allow-listed shape, so a mixed one ("Noida, Illinois, India", "Delhi, Ontario, India") parks: Noida = "Noida" (optionally
    "Sector N") then only Uttar Pradesh / UP / India (and Gautam Buddha Nagar), naming India or Uttar Pradesh; Delhi = "Delhi" /
    "New Delhi" / "Delhi NCR" then only Delhi / NCR / NCT / India, naming India or the NCR. Any other city: starts with the city
    plus his country."""
    name, wanted = city.lower(), (country or '').lower()
    if wanted == 'india' and name in ('noida', 'delhi', 'new delhi'):
        parts = [re.sub(r'\s+', ' ', part).strip(' .') for part in suggestion.split(',') if part.strip()]
        if not parts:
            return False
        first, rest = parts[0], parts[1:]
        if name == 'noida':
            return bool(_NOIDA_FIRST.fullmatch(first) and all(p == 'UP' or p.lower() in _NOIDA_REST for p in rest)
                        and any(p == 'UP' or p.lower() in ('uttar pradesh', 'india') for p in rest))
        return bool(_DELHI_FIRST.fullmatch(first) and all(p.lower() in _DELHI_REST for p in rest)
                    and (re.search(r'ncr', first, re.I) or any(p.lower() in ('india', 'ncr', 'delhi ncr', 'national capital region') for p in rest)))
    return bool(re.match(rf'\s*{re.escape(city)}\b', suggestion, re.I)
                and (re.search(rf'\b{re.escape(country)}\b', suggestion, re.I) if country else not _FOREIGN_PLACE.search(suggestion)))


# A location widget's own empty/loading text ("No location found. Try entering a different location", "Loading") ends up inside
# the label text some forms expose; it is not part of the question and would hide that the box is a location.
_WIDGET_EMPTY_STATE = re.compile(
    r'\s*(?:No\s+(?:locations?|results?|options?|matches|cities)\s+found\b|Try entering a different location)[\s\S]*$', re.I)


def _strip_widget_text(label: str | None) -> str:
    return _WIDGET_EMPTY_STATE.sub('', label or '').strip()


# His notice period is quoted as 30 days (D:/hunt/CLAUDE.md). A notice question with listed options takes the one that
# means 30 days: an exact "30 days"/"1 month" first, then a range ending at 30 ("15-30 days", "<= 1 month"), then one that
# straddles it, then one starting at it. "Immediate" and anything that does not contain 30 is never chosen.
_NOTICE_QUESTION = re.compile(r'\bnotice\b', re.I)
_NOTICE_NUMBER = r'\d+|one|two|three|four'
_NOTICE_SPAN = re.compile(
    r'(?P<pre><=|>=|<|>|up\s*to|within|less\s+than|fewer\s+than|under|below|max(?:imum)?(?:\s+of)?|at\s+most|no\s+more\s+than|'
    r'more\s+than|greater\s+than|over|above|at\s+least|min(?:imum)?(?:\s+of)?)?\s*'
    rf'\b(?P<a>{_NOTICE_NUMBER})\s*(?:-|to)?\s*(?P<b>{_NOTICE_NUMBER})?\s*(?P<plus>\+)?\s*(?P<unit>days?|weeks?|months?)\b'
    r'(?P<post>\s+(?:or|and)\s+(?:less|fewer|below|earlier|sooner|more|above|longer|greater))?', re.I)
_NOTICE_RANGE_END = re.compile(rf'\s*(?:-|to)\s*(?P<n>{_NOTICE_NUMBER})\s*(?P<unit>days?|weeks?|months?)\b', re.I)
_NOTICE_NO_DAYS = re.compile(r'immediate|no notice|serving|\bnow\b|already|negotiable|buy\s?out', re.I)
_NOTICE_WORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4}
_NOTICE_FAR = 10 ** 6


def _notice_days(option: str) -> tuple[int, int] | None:
    """(shortest, longest) days an option allows; None when it names no period."""
    text = option.lower().replace('\u2013', '-').replace('\u2014', '-').replace('\u2264', '<=').replace('\u2265', '>=')
    if _NOTICE_NO_DAYS.search(text):
        return None
    m = _NOTICE_SPAN.search(text)
    if not m:
        return None
    number = lambda s: int(s) if s.isdigit() else _NOTICE_WORDS[s]
    unit = {'d': 1, 'w': 7, 'm': 30}[m['unit'][0]]
    low = number(m['a']) * unit
    high = number(m['b']) * unit if m['b'] else low
    again = None if m['pre'] or m['b'] else _NOTICE_RANGE_END.match(text, m.end())
    if again:  # "30 days to 60 days": the second pair is the upper bound
        high = max(low, number(again['n']) * {'d': 1, 'w': 7, 'm': 30}[again['unit'][0]])
    pre, post = (m['pre'] or '').strip(), (m['post'] or '').strip()
    if re.match(r'<=|up|within|max|at most|no more', pre):
        return 0, high
    if re.match(r'<|less|fewer|under|below', pre):
        return 0, high - 1
    if re.match(r'>=|at least|min', pre):
        return low, _NOTICE_FAR
    if re.match(r'>|more|greater|over|above', pre):
        return low + 1, _NOTICE_FAR
    if m['plus'] or re.search(r'more|above|longer|greater', post):
        return low, _NOTICE_FAR
    if post:
        return 0, high
    return low, high


def _notice_option(options: list[str]) -> str | None:
    """The listed option that means a 30-day notice, or None when none does."""
    best, best_key = None, None
    for option in options:
        span = _notice_days(option)
        if not span or not span[0] <= 30 <= span[1]:
            continue
        low, high = span
        rank = 0 if low == high else 1 if high == 30 else 2 if low < 30 < high else 3
        key = (rank, high - low)
        if best_key is None or key < best_key:
            best, best_key = option, key
    return best


def _status_question(question: str) -> bool:
    """A work-status question (authorization, sponsorship, visa, citizenship, OCI, sanctioned nationality): its fixed answer is
    carried only by a plain option, never by a guess."""
    return bool(_WORK_STATUS.search(question) or _NEEDS_SPONSOR_QUESTION.search(question) or _foreign_holder(question)
                or _FOREIGN_NATIONAL.search(question) or _sanctioned_mention(question))


# An option is the fixed answer only when its whole text is the answer: "Yes" / "No" (also "No."), and for a sanctioned-country question
# also exactly "None of the above" / "Not applicable" / the sentence below. "Yes, as a U.S. citizen", "Nope", "No idea" never are.
_SANCTION_NO_OPTIONS = frozenset({'none of the above', 'not applicable', 'i am not a citizen or resident of any of these countries'})


def _option_key(option: str) -> str:
    return ' '.join(option.replace('\u2019', "'").lower().split()).strip(' .!')


# Export-control (EAR / ITAR) citizenship and permanent-residency radios ("...subject to the U.S. Export Administration Regulations (EAR)...
# confirm citizenship and permanent residency as defined below. Please check the field that applies to you"). He is an Indian citizen
# living in India: no US citizenship, no green card, not a protected individual, so not a US person. An EXACT allow-list: an option is
# picked only when its normalized text (lower case, whitespace collapsed, ends stripped of punctuation, U.S. -> us) IS one of the strings
# below; every other wording ("non-permanent resident", "not a U.S. citizen", "citizen of another country", a visa status ...) parks.
# It is picked only when the question names no third party, no embargo / sanctions / other country list and no other, former, birth
# or pending citizenship; exactly ONE option is on the list; and no other option is itself an "other / dual / elsewhere / visa" option.
_EXPORT_CONTEXT = re.compile(r'export\s+administration|(?-i:\bEAR\b|\bITAR\b)|international\s+traffic\s+in\s+arms|export[- ]control|export\s+compliance', re.I)
_EXPORT_STATUS_ASK = re.compile(r'citizen\w*|permanent\s+resid\w*|u\.?s\.?\s+persons?|green\s*card|nationalit\w*|protected\s+individual|asylee|refugee', re.I)
_EXPORT_EMBARGO = re.compile(r'embargo\w*|sanction\w*|restricted\s+countr\w*|prohibited\s+countr\w*|designated\s+countr\w*|countries\s+of\s+concern'
                             r'|country\s+group|entity\s+list|denied\s+part\w*', re.I)
_EXPORT_OTHER_PERSON = re.compile(r'\b(spouse|wife|husband|partner|parents?|famil\w*|relatives?|dependents?|child\w*|mother|father|'
                                  r'siblings?|brother|sister|friends?)\b', re.I)
# A list or naming of countries other than the US and India in the question: the question is then about those countries, not his status.
_EXPORT_COUNTRY_LIST = re.compile(r'following\s+countr|countries\s+(?:listed|below|including|such\s+as|of\b)|\bcountry\s+list'
                                  r'|\b(?:canada|mexico|china|russia|iran|cuba|syria|belarus|venezuela|sudan|north\s+korea|crimea|pakistan|afghanistan|'
                                  r'myanmar|burma|libya|yemen|somalia|hong\s+kong|united\s+kingdom|germany|france|israel|ukraine|iraq|lebanon)\b', re.I)
# A question about ANOTHER / second / dual citizenship, or a negated one ("Are you NOT a citizen of India?", "other than India"), is not the
# plain status question. (The bare word "not" is no signal: the EAR boilerplate says "not U.S. persons".)
_EXPORT_OTHER_CITIZENSHIP = re.compile(r"\b(another|any\s+other|second|dual|additional|other\s+than|outside|besides|apart\s+from|except)\b"
                                       r"|\b(?:not|never)\s+(?:an?\s+)?(?:\w+\s+)?(?:citizen|national)\b|\b(?:isn|aren|am\s+not|non)[' -]?(?:t\s+)?(?:an?\s+)?(?:\w+\s+)?(?:citizen|national)\b", re.I)
# A former / previous / birth / pending / renounced status, a count of citizenships: a fact about something other than his current status.
_EXPORT_NOT_CURRENT = re.compile(r'\b(?:former|previous|formerly|previously|past|prior\s+(?:citizenship|nationality|residen\w+|status))\b'
                                 r'|\bbirth\w*|\bborn\b|\borigin\b|how\s+many|\bpending\b|\bapplied\b|\bever\b|renounc\w*|revok\w*|expir\w*|naturali[sz]\w*', re.I)
# Another option that could also be true of a person who is none of the listed US statuses: the choice is then ambiguous, so it parks.
_EXPORT_AMBIGUOUS = re.compile(r'\bother\b|\bothers\b|elsewhere|\bdual\b|another|different|outside|non[- ]?permanent|non[- ]?citizen|non[- ]?immigrant'
                               r'|temporary|visa|permit|nation(?:ality)?\s+other')
_EXPORT_US_STATUS = re.compile(r'citizen|permanent\s+resident|green\s*card|protected\s+individual|asylee|refugee|u\.?s\.?\s+person')
# An option that itself states a non-US / foreign / none status: "None of the above" beside one would deny a status the form lists.
_EXPORT_NEGATIVE = re.compile(r'\bnon\b|\bnot\b|n\'t\b|foreign|india|alien|international|neither|\bnone\b|passport|outside|abroad'
                              r'|without|no\s+us|ex[- ]?us|other')
_EXPORT_ALLOWED = {
    **dict.fromkeys(('i am not a us person', "i'm not a us person", 'not a us person', 'non-us person', 'non us person', 'i am a non-us person',
                     'foreign national', 'foreign person', 'i am a foreign national', 'i am a foreign person',
                     'foreign national (non-us person)', 'foreign person (non-us person)'), 'nonus'),
    **dict.fromkeys(('citizen of india', 'indian citizen', 'india', 'i am a citizen of india', 'i am an indian citizen', 'indian national',
                     'national of india'), 'india'),
    **dict.fromkeys(('none of the above', 'none of these', 'none of the above apply', 'none of the above applies'), 'none'),
}


def _export_norm(option: str) -> str:
    """The option text for the exact allow-list: lower case, U.S. / United States -> us, whitespace collapsed, ends stripped of punctuation."""
    text = option.replace('\u2019', "'").replace('\u2018', "'").lower()
    text = re.sub(r'(?<!\w)u\.s\.(?:a\.)?', 'us', text)
    text = re.sub(r'\bunited\s+states(?:\s+of\s+america)?\b', 'us', text)
    return ' '.join(text.split()).strip(' .,;:!?"\'')


# Negated or role-requirement shapes ("which do NOT describe you", "what citizenship does this role require", "leave blank if none
# apply"): the listed status would not be the answer to the question, so they park.
_EXPORT_SHAPE_DENY = re.compile(r"\bdo(?:es)?\s+not\b|n't\b|\bnot\s+(?:apply|describe|hold|meet|qualify|any)\b|\black\b|\bneither\b"
                                r"|\bleave\s+(?:it\s+)?blank\b|\b(?:applicant|candidate)s?\b"
                                r"|\b(?:role|position|job)\s+(?:requires?|needs?)\b|\b(?:required|needed)\s+(?:for|by|in)\s+(?:this|the)\s+(?:role|position|job)\b", re.I)


def _export_control_option(question: str, options: list[str]) -> str | None:
    """The option for an export-control citizenship / residency question, 'park' when none states his non-US status, None when the
    question is not an export-control status question at all."""
    if not (_EXPORT_CONTEXT.search(question) and _EXPORT_STATUS_ASK.search(question)):
        return None
    if (_EXPORT_EMBARGO.search(question) or _sanctioned_mention(question) or _EXPORT_OTHER_PERSON.search(question)
            or _THIRD_PARTY.search(question) or _EXPORT_COUNTRY_LIST.search(question)
            or _EXPORT_OTHER_CITIZENSHIP.search(question) or _EXPORT_NOT_CURRENT.search(question)
            or _EXPORT_SHAPE_DENY.search(question)):
        return 'park'
    keys = [_export_norm(o) for o in options]
    listed = [i for i, key in enumerate(keys) if key in _EXPORT_ALLOWED]
    if len(listed) != 1:
        return 'park'  # none states his status, or several do: ambiguity parks
    i = listed[0]
    kind, others = _EXPORT_ALLOWED[keys[i]], [k for j, k in enumerate(keys) if j != i]
    if any(_EXPORT_AMBIGUOUS.search(k) for k in others):
        return 'park'
    if kind == 'none':
        return 'park'  # "None of the above" depends on what every other option means ("Citizen of a South Asian country" ...): never chosen
    if keys[i] == 'india' and not re.search(r'citizenship|nationality|citizen\b', question, re.I):
        return 'park'  # a bare "India" answers a citizenship / nationality ask only
    return options[i]


def _fixed_option(question: str, options: list[str], job_country: str | None) -> str | None:
    """The listed option settled by fixed facts, 'park' for a work-status or demographic question that cannot
    be answered for sure, None when these facts do not cover the question (the choice LLM then decides)."""
    export = _export_control_option(question, options)
    if export is not None:
        return export
    if _RESIDENCE_QUESTION.fullmatch(_normalize_label(question)):
        return next((o for o in options if _option_key(o) == 'india'), 'park')  # exactly "India", never "Indian" / "India (+91)"
    nationality = bool(_NATIONALITY_QUESTION.search(question))
    # "Nationality" / "Citizenship" as a country dropdown is his India; a sanctioned-country, negated or "other than" wording is not.
    plain = not (_sanctioned_mention(question) or _FOREIGN_NEGATED.search(question) or _THIRD_PARTY.search(question)
                 or re.search(r'\b(another|any other|second|dual|additional)\b', question, re.I))
    india = next((o for o in options if _INDIA_OPTION.fullmatch(o)), None)
    fact = _yes_no_fact(question, job_country)
    if fact == 'park':
        return india if nationality and india and plain else 'park'
    if fact is None and _foreign_holder(question):
        return 'park'  # a data field about the card / passport ("which passport ..."): never chosen for him
    if fact:
        accepted = {fact} | (_SANCTION_NO_OPTIONS if fact == 'no' and _sanctioned_country_question(question) else set())
        keyed = [(o, _option_key(o)) for o in options]
        chosen = next((o for o, key in keyed if key == fact), None) or next((o for o, key in keyed if key in accepted), None)
        if chosen is None and _status_question(question):
            return 'park'  # a status answer with no exact Yes / No option to carry it: never left to the choice LLM
        return chosen
    if nationality and not plain:
        return 'park'  # sanctioned / negated / "other than" nationality: never the plain India option, never the choice LLM
    if _NOTICE_QUESTION.search(question):
        chosen = _notice_option(options)
        if chosen:
            return chosen
    if (nationality or _WORK_COUNTRY_QUESTION.search(question) and not _ROLE_REF.search(question)) and india and plain:
        return india
    if _EEO_QUESTION.search(question):  # a demographic is never chosen for him: decline, or park
        return next((o for o in options if _DECLINE_OPTION.search(o)), 'park')
    if len(options) == 1 and _CONSENT_QUESTION.search(question) and not _FACT_CLAIM.search(question):
        return options[0]  # an acknowledgement that states no fact about him
    return None


# "How did you hear about us": answered from where HUNT discovered the job (Job.source, then the URL host), never from a referral,
# employee, recruiter, event, blog or podcast option, and never guessed when the source is unknown.
_HEAR_QUESTION = re.compile(
    r"\b(?:how|where)\b.{0,15}\b(?:did|do|have|had)\s+you\b.{0,25}?\b(?:hear|heard|learn|learned|learnt|find\s+out|found\s+out"
    r"|get\s+to\s+know|got\s+to\s+know|come\s+across|came\s+across|discover|discovered)\b.{0,15}?\b(?:about|of)\b(?P<obj>.*)$", re.I)
_HEAR_FIND = re.compile(r"\b(?:how|where)\s+(?:did|do)\s+you\s+(?:find|found|discover|come\s+across)\s+(?P<obj>.*)$", re.I)
# What a "hear about" question is about: us, this role / job / position / opportunity / posting / vacancy / opening, or the company.
# A skill, a policy or any other topic ("how did you hear about Python / the visa policy") is not a source question.
_HEAR_OBJECT = re.compile(
    r"(?:us|(?:(?:the|this|that|our|these|those)\s+)?(?:(?!(?:at|with|for|in|on|of|from|and|or|to|about|your|my|his|her|their|last|previous|prior|former|current)\b)\w+\s+){0,4}?"
    r"(?:roles?|jobs?|positions?|opportunit(?:y|ies)|postings?|vacanc(?:y|ies)|openings?|listings?|requisitions?"
    r"|company|team|organi[sz]ation|firm))"
    r"(?:\s+(?:at|with|from|for|in|on)\s+\w+(?:\s+\w+){0,4})?")
_COMPANY_SUFFIX = {'inc', 'llc', 'ltd', 'limited', 'corp', 'corporation', 'co', 'pvt', 'private', 'plc', 'gmbh', 'ag', 'sa', 'bv', 'llp', 'lp'}
_HEAR_SOURCE_HOSTS = (('linkedin.com', 'linkedin'), ('indeed.com', 'indeed'), ('naukri.com', 'naukri'), ('wellfound.com', 'wellfound'),
                      ('angel.co', 'wellfound'), ('foundit.in', 'foundit'), ('remotive.com', 'remotive'))
_HEAR_NAMED = {'indeed': 'indeed', 'naukri': 'naukri', 'wellfound': r'wellfound|angel\.?list', 'foundit': 'foundit', 'remotive': 'remotive'}
_HEAR_TEXT = {'linkedin': 'LinkedIn', 'company': 'Company careers page', 'indeed': 'Indeed', 'naukri': 'Naukri', 'wellfound': 'Wellfound',
              'foundit': 'Foundit', 'remotive': 'Remotive', 'board': 'Job board'}
_HEAR_AVOID = re.compile(r'refer|employee|recruit|agenc|headhunt|friend|colleague|alumn|event|conference|webinar|meetup|\bfair\b|blog|podcast'
                         r'|newsletter|social|twitter|\bx\b|facebook|instagram|youtube|reddit|tiktok|whatsapp|telegram|advert|\bads?\b|content'
                         r'|search engine|google|universit|campus|word of mouth|message|inmail|connection|internal|current|former|sourced'
                         r'|approach|contact|video|press|media|news', re.I)
# "LinkedIn Ads" claims he saw an advert, so no ad wording is accepted for a LinkedIn-found job.
_HEAR_LINKEDIN = re.compile(r'linked\s?in(?:\.com)?(?:\s*[-:\u2013(]?\s*(?:jobs?|job posts?|job postings?|job board|postings?|website|site))?\)?')
# A company-site option that names another platform ("Company LinkedIn Page", "Company Glassdoor page") is that platform, not the careers page.
_HEAR_PLATFORM = re.compile(r'linked\s?in|glassdoor|indeed|medium|slack|discord|wikipedia|github|quora|stack\s?overflow|naukri|wellfound|angel|monster'
                            r'|ziprecruiter|telegram|whatsapp|youtube|twitch|meetup|crunchbase|builtin|tiktok|pinterest|snapchat|mastodon|bluesky|threads')
_HEAR_JOB_BOARD = re.compile(r'(?:online |internet |other )?(?:job|jobs|employment|recruitment)s?\s*(?:boards?|sites?|portals?|websites?|aggregators?)(?:\s*\(.*\))?')
_HEAR_COMPANY_SITE = re.compile(r'\b(?:career|careers|company|corporate|employer|official|organi[sz]ation)\b.{0,20}\b(?:site|page|website|web site|webpage|portal)\b'
                                r'|(?:the |our |your |their )?(?:company |official |careers? )?(?:website|web site|site)'
                                r'|careers?|jobs? page|careers? (?:page|site|website|portal)')
# Short source-named boxes that make a run of ungrouped checkboxes ("Careers Website", "LinkedIn", "Glassdoor", ...) one question.
_HEAR_VOCAB = re.compile(r'linked\s?in|\bcareers?\b|\bwebsite\b|\bsite\b|glassdoor|indeed|naukri|twitter|facebook|instagram|youtube|google'
                         r'|search engine|job\s*boards?|referral|referred|employee|friend|recruiter|conference|event|blog|podcast|newsletter'
                         r'|content|advert|\bads?\b|social media|universit|campus|word of mouth|^others?$|wellfound|angel|monster|reddit|github', re.I)
_HEAR_STRONG = re.compile(r'linked\s?in|glassdoor|indeed|naukri|\bcareers?\b|referral|referred|job\s*boards?|recruiter|conference|social media|company web', re.I)


def _hear_object(obj: str, company: str | None) -> bool:
    """What a "how did you hear about ..." question is about is us / this role / the company, not a skill or a policy."""
    words = re.findall(r"\w+", re.sub(r"\([^)]*\)", " ", obj.split('?')[0].lower()))
    if not words:
        return False
    tokens = ' '.join(words)
    if _HEAR_OBJECT.fullmatch(tokens):
        return True
    name = re.findall(r"\w+", (company or '').lower())
    core = [w for w in name if w not in _COMPANY_SUFFIX] or name
    for variant in (name, core):
        squashed = ''.join(variant)
        if len(squashed) < 2:
            continue
        pattern = r"\s*".join(re.escape(ch) for ch in squashed)
        if re.fullmatch(rf"(?:(?:the|our|this)\s+)?{pattern}(?:\s+s)?(?:\s+(?:team|company|careers?|jobs?|roles?|positions?|opportunit(?:y|ies)|openings?))?"
                        r"(?:\s+(?:at|with|from|for|in|on)\s+\w+(?:\s+\w+){0,4})?", tokens):
            return True
    return False


def _hear_question(question: str, company: str | None = None) -> bool:
    """True for "How did you hear / learn / find out about this role / us / <company>?" (a source question, not a skill one:
    "How did you learn about Python?" is not)."""
    text = _normalize_label(question or '') if question else ''
    if not text:
        return False
    return any(m and _hear_object(m.group('obj'), company) for m in (_HEAR_QUESTION.search(text), _HEAR_FIND.search(text)))


def _discovery_source(job) -> str | None:
    """Where HUNT found the job: linkedin | company (a company ATS board) | indeed | naukri | wellfound | foundit | remotive |
    board (any other job board) | None when neither Job.source nor the URL host says."""
    raw = getattr(job, 'source', None)
    source = raw.strip().lower() if isinstance(raw, str) else ''
    if source.startswith('linkedin'):
        return 'linkedin'
    if source in ('greenhouse', 'lever', 'ashby', 'workday'):
        return 'company'
    if source in _HEAR_NAMED:
        return source
    if source in ('board', 'jobboard', 'job_board', 'glassdoor', 'ziprecruiter', 'monster'):
        return 'board'  # any OTHER source string (referral, recruiter, email, company ...) is not guessed: None, the form parks
    url = getattr(job, 'url', None)
    if hosted_ats_platform(url):
        return 'company'
    try:
        host = (urlsplit(url).hostname or '').lower() if isinstance(url, str) else ''
    except ValueError:
        return None
    return next((name for domain, name in _HEAR_SOURCE_HOSTS if host == domain or host.endswith('.' + domain)), None)


def _hear_text(source: str | None) -> str | None:
    """A short truthful phrase for a free-text "how did you hear" field, None when the source is unknown."""
    return _HEAR_TEXT.get(source or '')


def _hear_option(options: list[str], source: str | None, company: str | None = None) -> str | None:
    """The ONE listed option that truthfully names where HUNT found the job, None when no option fits (the form then parks).
    LinkedIn -> a LinkedIn option; a company ATS board -> the company's careers / website option; a named job board -> that
    board; then a plain 'Job board' option (not for a company board) and finally exactly 'Other'. A referral, employee, recruiter,
    event, blog, podcast or social option is never chosen, and an unknown source only ever gets 'Other'."""
    keyed = [(o, _option_key(o)) for o in options]
    company_key = _option_key(company or '')

    def named(key):
        return re.compile(rf'(?:{_HEAR_NAMED[key]})(?:\.com|\.in|\.co)?(?:\s+(?:jobs?|job board|website|site))?')

    def company_site(k):
        if _HEAR_AVOID.search(k):
            return False
        if _HEAR_PLATFORM.search(k.replace(company_key, ' ') if company_key else k):
            return False
        if _HEAR_COMPANY_SITE.fullmatch(k) or re.search(r'\b(?:career|careers|company|corporate|employer|official)\b.{0,20}\b(?:site|page|website|web site|webpage|portal)\b', k):
            return True
        return bool(company_key) and bool(re.fullmatch(
            rf"{re.escape(company_key)}(?:'s)?\s+(?:careers?|jobs?|website|web site|site|careers? (?:page|site|website)|career (?:page|site))", k))

    linkedin = lambda k: bool(_HEAR_LINKEDIN.fullmatch(k))
    linkedin_exact = lambda k: k in ('linkedin', 'linked in', 'linkedin.com')
    board = lambda k: bool(_HEAR_JOB_BOARD.fullmatch(k)) and not _HEAR_AVOID.search(k)
    other = lambda k: k in ('other', 'others')
    if source == 'linkedin':
        order = [linkedin_exact, linkedin, board, other]
    elif source == 'company':
        order = [company_site, other]
    elif source in _HEAR_NAMED:
        order = [lambda k, p=named(source): bool(p.fullmatch(k)), board, other]
    elif source == 'board':
        order = [board, other]
    else:
        order = [other]
    for accept in order:
        chosen = next((o for o, k in keyed if accept(k)), None)
        if chosen is not None:
            return chosen
    return None


def _hear_checkbox_run(questions: list[dict]) -> list[int]:
    """Indices of ungrouped checkbox questions that are really the options of ONE "how did you hear" question: at least three
    short boxes named after sources, two of them clearly job-source words. A consent or any long label breaks the run."""
    run = [i for i, q in enumerate(questions) if q.get('kind') == 'checkbox' and _hear_source_label(q.get('question') or '')]
    return run if _hear_sources([questions[i]['question'] for i in run]) else []


def _hear_source_label(label: str) -> bool:
    return 0 < len(label) <= 60 and bool(_HEAR_VOCAB.search(label)) and not _CONSENT_QUESTION.search(label)


def _hear_sources(labels: list[str]) -> bool:
    """These option labels are a list of job sources: at least three short source names, two of them clearly job-source words."""
    return (len(labels) >= 3 and all(_hear_source_label(t) for t in labels)
            and sum(1 for t in labels if _HEAR_STRONG.search(t)) >= 2)


async def _eval_retry(locator, js, tries=3):
    """locator.evaluate that survives the page re-rendering underneath it (resume parse, hydration)."""
    from playwright.async_api import Error as PlaywrightError
    for attempt in range(tries):
        try:
            return await locator.evaluate(js, timeout=5000)
        except PlaywrightError as exc:
            if attempt == tries - 1 or not re.search(r'Execution context was destroyed|not attached|detached', str(exc)):
                raise
            await asyncio.sleep(.3)


_RESUME_READBACK_SECONDS = 8
_RESUME_RETRY_PAUSE = 2
_RESUME_UPLOAD_RETRIES = 2
_RESUME_REUPLOAD_SETTLE = 1.5  # after a re-upload, let the uploader finish before judging, so a stale error can't burn the next retry
_RESUME_GROUP_JS = """(form, name) => {
    const label = document.getElementById('upload-label-resume');
    const group = label && label.parentElement;
    if (!group) return 'none';
    const chips = [...group.querySelectorAll('.file-upload__filename')];
    const same = chip => (chip.textContent || '').trim() === name || [...chip.querySelectorAll('p')].some(p => (p.textContent || '').trim() === name);
    if (chips.some(same)) return 'ok';  // a matching chip is success, whatever stale error class is still on the group
    if (group.querySelector('.upload-label--error') || label.classList.contains('upload-label--error')
        || /Cannot read properties/i.test(group.textContent || '')) return 'error';
    return 'missing';
}"""


async def _resume_attached(form, upload, name) -> str:
    """'ok' | 'error' | 'missing': is the resume really attached? Greenhouse removes the file input after a good upload and
    shows a filename chip in the resume group; an input that merely holds the file is never proof there (it may carry an
    uploader error). Lever/Ashby keep the input, so there its files are checked directly."""
    from playwright.async_api import Error as PlaywrightError
    try:
        state = await form.evaluate(_RESUME_GROUP_JS, name, timeout=5000)
        if state != 'none':
            return state
        if await upload.count() != 1:
            return 'missing'
        ok = await upload.evaluate('(el, n) => el.files.length === 1 && el.files[0].name === n', name, timeout=3000)
        return 'ok' if ok else 'missing'
    except PlaywrightError:
        return 'missing'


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


# Greenhouse job-boards is a Remix app: the server-rendered form is visible long before React hydrates, and
# hydration resets every controlled input (and the resume binding) to empty. Nothing may be filled before it.
_HYDRATION_TIMEOUT_MS = 20000
_NEEDS_HYDRATION_JS = """() => typeof window.__remixContext !== 'undefined' || typeof window.__reactRouterContext !== 'undefined'
    || !!document.querySelector('[class*="remix-css"]')"""
_REACT_HYDRATED_JS = """() => { const el = document.querySelector('form input, form textarea');
  return !!el && Object.keys(el).some(k => k.startsWith('__reactProps$') || k.startsWith('__reactFiber$')); }"""
# A challenge a person must solve. Only the invisible reCAPTCHA badge (an anchor iframe with size=invisible) every
# Greenhouse board carries is not one: an anchor showing a checkbox (size=normal or no size) is, and an hCaptcha
# widget stays hidden until Submit is pressed.
_CAPTCHA_PRESENT = ('input[autocomplete="one-time-code"], '
                    'iframe[src*="captcha"]:not([src*="size=invisible"]):visible, '
                    'iframe[src*="challenge"]:visible')
_CHALLENGE_SHOWN = ('iframe[src*="bframe"]:visible, iframe[src*="hcaptcha.com"][src*="challenge"]:visible, '
                    'iframe[title*="challenge" i]:visible, iframe[src*="challenges.cloudflare.com"]:visible')
# After the automated click: the form is still there and says something is required/invalid.
# Returns false, true (a field is invalid / says it is required), or the text of a visible Ashby failure banner
# (e.g. "flagged as possible spam"), which carries no required/invalid wording and is an error whatever it says.
_VALIDATION_ERRORS_JS = r"""() => {
  const shown = n => n.getClientRects().length > 0;
  const banner = [...document.querySelectorAll('.ashby-application-form-failure-container, div[role="alert"][data-highlight="negative"]')]
    .find(n => shown(n));
  if (banner) return String(banner.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 200) || true;
  const form = document.querySelector('#form[role="tabpanel"], form');
  if (!form) return false;
  if ([...form.querySelectorAll('[aria-invalid="true"], input:invalid, textarea:invalid, select:invalid')].some(shown)) return true;
  return [...form.querySelectorAll('[role="alert"], [class*="error" i]')].some(n => shown(n) && n.textContent.length < 300
    && /\b(required|invalid)\b|please (enter|fill|select|provide|complete)/i.test(n.textContent));
}"""


# After a resume upload the page may re-render and wipe what was typed (autofill, parse, hydration). Poll the
# text/email values until they have not changed for _SETTLE_QUIET_S, but never longer than _SETTLE_MAX_S.
_SETTLE_POLL_S, _SETTLE_QUIET_S, _SETTLE_MAX_S = .5, 2.0, 6.0
_FIELD_VALUES_JS = """el => [...el.querySelectorAll('input')].filter(i => ['text', 'email', 'tel'].includes(i.type)
    && i.getClientRects().length).map(i => i.value)"""
# The board answers a closed or unknown Greenhouse job with a redirect to the board index carrying ?error=true.
_GOTO_TIMEOUT_MS = 30000
_GOTO_RETRY_SECONDS = 3  # pause before the single retry of a transient network error on the posting URL
_TRANSIENT_NAV_ERROR = re.compile(r'net::ERR_(NAME_NOT_RESOLVED|CONNECTION_\w+|TIMED_OUT)')
_FORM_WAIT_MS = 15000


def _closed_job_redirect(platform_name: str, hops) -> bool:
    return platform_name == 'greenhouse' and any('error=true' in str(hop) for hop in hops)


class HostedATSSubmitter(PlatformSubmitter):
    """Fill known identity fields and exact PDF; hand final submit to a human unless ATS auto-submit is on."""
    platform_name = 'hosted_ats'
    success_selector = ''
    success_text = ''  # optional regex (case-insensitive) over the visible page text, a fallback when the markup is unknown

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

    async def _fill_identity(self, page, form, identity, *, email, name, mode, _retagged=False):
        """Fill the name/e-mail/legal-name/phone fields; returns a failure reason or None.

        mode 'initial' always types the value; 'refill' retypes only a field that no longer holds it (the page
        re-rendered after the resume upload); 'strict' fails instead of retyping, as the last look before the
        automated click."""
        from hunt.config import get_settings
        parts = name.split()
        phone = get_settings().applicant_phone.strip()  # his own number only; unset = the field stays empty (never invented)
        # Bind every visible input to a stable handle BEFORE anything is typed: `input:visible >> nth(i)` is positional, and
        # filling the phone makes the widget pick a country, which unmounts an invisible `required` input in front of it and
        # shifts every later position (the phone's read-back then hit a different input and failed).
        await form.evaluate("el => el.querySelectorAll('[data-hunt-f]').forEach(n => n.removeAttribute('data-hunt-f'))", timeout=5000)
        visible = await form.locator('input:visible').all()
        for n, field in enumerate(visible):
            await field.evaluate("(el, n) => el.setAttribute('data-hunt-f', String(n))", n, timeout=5000)
        fields = [form.locator(f'input[data-hunt-f="{n}"]') for n in range(len(visible))]
        for field in fields:
            if self.posting_identity(page.url) != identity:
                return 'ats_redirect_unsupported'
            if await field.count() != 1:
                if mode == 'strict' and not _retagged:  # remounted since it was bound: bind again and look at every field once more
                    return await self._fill_identity(page, form, identity, email=email, name=name, mode=mode, _retagged=True)
                continue  # this input unmounted since it was bound (and a second look found no other)
            metadata = await field.evaluate("""el => ({type:el.type, name:el.name, id:el.id,
                label:[...(el.labels||[])].map(x=>x.textContent).join(' '), aria:el.getAttribute('aria-label')||'',
                required: !!el.required || el.getAttribute('aria-required')==='true'
                    || [...(el.labels||[])].some(x=>/_required_/.test(x.className||''))})""", timeout=5000)
            if metadata['type'] not in ('text', 'email', 'tel'):
                continue
            raw_label = ' '.join((metadata['label'], metadata['aria']))
            label = re.sub(r'\s+', ' ', _REQ_MARK.sub('', raw_label)).strip().lower()
            required = bool(metadata.get('required')) or bool(_REQ_MARK.search(raw_label))
            key = (metadata['name'] or metadata['id']).lower()
            first, last = _FIRST_NAME_LABEL.match(label), _LAST_NAME_LABEL.match(label)
            value = None
            is_phone = False
            if metadata['type'] in ('text', 'tel') and (
                    metadata['type'] == 'tel' or key == '_systemfield_phone' or _PHONE_FIELD.match(label)
                    or _PHONE_FIELD.match(re.sub(r'[_-]+', ' ', key).strip())):
                if _NOT_APPLICANT_PHONE.search(f'{label} {key}'):
                    continue  # an emergency contact / referee / manager phone is somebody else's number
                is_phone = True
                value = phone or None
            elif label in ('email', 'email address') or key in ('email', 'email_address', '_systemfield_email'):
                value = str(email)
            elif label in ('full name', 'name') or key in ('name', 'full_name', '_systemfield_name'):
                value = name
            elif first or key in ('first_name', 'firstname'):
                value = parts[0]
            elif last or key in ('last_name', 'lastname'):
                # "Legal last name (as per Aadhaar)" is his surname; a plain last-name box keeps the rest of the name
                legal = last and last.group(1)
                value = parts[-1] if legal and len(parts) > 1 else name.split(maxsplit=1)[1] if len(parts) > 1 else None
            if value:
                def fail(reason, label=label, key=key, kind=metadata['type'], required=required):
                    # Which field, never its value: the next failure must be diagnosable from the log alone.
                    log.warning('ats_identity_failed', reason=reason, mode=mode, platform=self.platform_name,
                                label=label[:80], key=key[:60], type=kind, required=required)
                    return reason
                # Widgets (intl-tel-input, Ashby) reformat a phone as it is typed: compare its digits only.
                same = (lambda a: _phone_matches(a, value)) if is_phone else (lambda a: a == value)
                if await field.is_disabled(timeout=5000) or await field.get_attribute('readonly', timeout=5000) is not None:
                    if not same(await field.input_value(timeout=5000)):
                        return fail('ats_prefilled_identity_mismatch')
                    continue
                if mode != 'initial' and same(await field.input_value(timeout=5000)):
                    continue
                # An optional phone the widget rejects or reverts is emptied and skipped; a required one fails the run.
                optional_phone = is_phone and not required
                if mode == 'strict':
                    if optional_phone and await self._clear_optional_phone(field, 'reverted_after_fill'):
                        continue
                    return fail('ats_values_reverted_after_fill')
                await field.fill(value, timeout=5000)
                await field.blur(timeout=5000)
                if not same(await field.input_value(timeout=5000)):
                    if optional_phone and await self._clear_optional_phone(field, 'readback_failed'):
                        continue
                    return fail('ats_field_readback_failed')
        return None

    async def _clear_optional_phone(self, field, why: str) -> bool:
        """Empty an optional phone box the widget would not keep our number in, so no wrong or half-typed number is
        sent. True only when the box is really empty afterwards (a widget that refills it leaves the failure standing)."""
        try:
            await field.fill('', timeout=5000)
            await field.blur(timeout=5000)
            cleared = not _digits(await field.input_value(timeout=5000))
        except Exception:
            cleared = False
        if cleared:
            log.warning('ats_optional_phone_skipped', reason=why, platform=self.platform_name)
        return cleared

    async def _wait_form_settled(self, form) -> None:
        """Wait until the form's text/email values stop changing (bounded), so a late wipe is seen by the refill."""
        loop = asyncio.get_running_loop()
        start = changed = loop.time()
        last = None
        while True:
            try:
                values = await _eval_retry(form, _FIELD_VALUES_JS)
            except Exception:
                values = None
            now = loop.time()
            if values != last:
                last, changed = values, now
            if now - changed >= _SETTLE_QUIET_S or now - start >= _SETTLE_MAX_S:
                return
            await asyncio.sleep(_SETTLE_POLL_S)

    async def _combobox_options(self, form, node) -> list[str]:
        """Open a react-select, read its listed options, close it again."""
        await node.click(timeout=5000)
        options = form.page.locator('[role="option"]:visible')
        try:
            await options.first.wait_for(state='visible', timeout=3000)
            listed = [re.sub(r'\s+', ' ', t).strip() for t in await options.all_text_contents()]
        except Exception:
            listed = []
        await form.page.keyboard.press('Escape')
        return [o for o in listed if o]

    async def _pick_place(self, form, node, cities: list[str], country: str | None) -> str | None:
        """Type each city he gave (his NCR home: Noida first, Delhi last), in order, into a location box and pick the first
        suggestion that names that city and his country. Returns the picked text, or None (box left empty) when no suggestion qualifies; nothing else is ever typed."""
        options = form.page.locator('[role="option"]:visible')
        for city in _place_queries(cities, country):
            await node.click(timeout=5000)
            await node.fill('', timeout=5000)
            await node.press_sequentially(city, delay=40, timeout=5000)
            try:
                await options.first.wait_for(state='visible', timeout=8000)
            except Exception:
                continue  # this city lists nothing: try the next one he gave
            await asyncio.sleep(.4)  # the suggestion list can still be filling
            listed = [re.sub(r'\s+', ' ', t).strip() for t in await options.all_text_contents()]
            pick = next((n for n, t in enumerate(listed) if _place_matches(city, country, t)), None)
            if pick is not None:
                await options.nth(pick).click(timeout=5000)
                return listed[pick]
        await node.fill('', timeout=5000)
        await form.page.keyboard.press('Escape')
        return None

    async def _answer_required(self, form, *, job, artifact, persona, blockers: list | None = None) -> bool:
        """Answer every required empty question it can; True only when nothing was left unanswered.

        Fixed facts first (contact fields from settings, outward quotes, age/authorisation/sponsorship);
        then the LLM for open text and for choosing among listed options. A question it must not answer
        (links, secrets, personal data, EEO, unknown facts, an unsure LLM) or a control that will not take its
        answer is a blocker: it is logged (`ats_park`), appended to `blockers` as {question, kind, reason}, and
        left empty while every other question is still answered. `_READY_JS` stays the gate before any click."""
        from hunt.config import get_settings
        from hunt.submit import screening_qa
        found: list[dict] = []

        def park(q, reason):
            item = {'question': (q or {}).get('question') or '', 'kind': (q or {}).get('kind') or '', 'reason': reason}
            found.append(item)
            log.warning('ats_park', **item)

        def finish() -> bool:
            if blockers is not None:
                blockers.extend(found)
            return not found

        questions = await _eval_retry(form, _REQUIRED_QUESTIONS_JS)
        if not questions:
            park(None, 'no required question could be collected (a control type HUNT cannot see)')
            return finish()
        parked: set[int] = set()
        for i, q in enumerate(questions):  # a react-select lists its options only once opened
            if q['kind'] == 'combobox' and q['question']:
                try:
                    q['options'] = await self._combobox_options(form, form.locator(f'[data-hunt-q="{i}"]'))
                except Exception as exc:
                    parked.add(i)
                    park(q, f'could not open the dropdown: {type(exc).__name__}')
                    try:
                        await form.page.keyboard.press('Escape')
                    except Exception:
                        pass
        settings = get_settings()
        job_country = _job_country(job.location)
        answers: dict[int, str] = {}
        open_text, open_choice = [], []
        hear_source = _discovery_source(job)
        hear_tags: dict[int, tuple[str, list[str]]] = {}   # answered "how did you hear" box -> (group tag, selectors of every box of the group)
        handled: set[int] = set()
        run = _hear_checkbox_run(questions)  # ungrouped source-named boxes: one question, ONE box ticked, never the rest
        if run:
            handled.update(run)
            labels = [questions[j]['question'] for j in run]
            picked_label = _hear_option(labels, hear_source, job.company)
            if picked_label is None:
                park(questions[run[0]], 'no truthful "how did you hear" option for where the job was found')
            else:
                chosen = run[labels.index(picked_label)]
                answers[chosen] = 'checked'
                hear_tags[chosen] = (f'g{run[0]}', [f'[data-hunt-q="{j}"]' for j in run])
        for i, q in enumerate(questions):
            if i in parked or i in handled:
                continue
            text, kind = q['question'], q['kind']
            clean_text = _strip_widget_text(text)
            if clean_text != text:  # "Current location No location found. ...Loading": the widget's empty state, not the question
                q['question'] = text = clean_text
                if (kind == 'text' and _LOCATION_QUESTION.search(text) and not _NOT_A_PLACE.search(text)
                        and not _NOT_HIS_CITY.search(text)):
                    q['kind'] = kind = 'autocomplete'
            if not text or kind == 'unsupported':
                park(q, 'a control HUNT cannot fill' if text else 'the question has no readable label')
                continue
            # A titled checkbox group is a source question only if its TITLE says so; options that merely look like sources
            # ("Which do you use? LinkedIn / GitHub / Indeed") never make it one (the source-list test is for untitled runs only).
            if kind in ('text', 'radio', 'yesno', 'select', 'combobox', 'checkgroup') and _hear_question(text, job.company):
                if kind == 'text':
                    value = _hear_text(hear_source)
                    if value:
                        answers[i] = value
                    else:
                        park(q, 'where the job was found is unknown')
                elif not q['options']:
                    park(q, 'no listed options to choose from')
                else:
                    option = _hear_option(q['options'], hear_source, job.company)
                    if option is None:
                        park(q, 'no truthful "how did you hear" option for where the job was found')
                    else:
                        answers[i] = option
                        if kind == 'checkgroup':
                            hear_tags[i] = (str(i), [f'[data-hunt-opt^="{i}-"]'])
                continue
            if kind == 'checkgroup':
                park(q, 'checkbox group that is not a "how did you hear" question')
                continue
            # "OCI cardholder holding a foreign passport?" is a yes/no he settles himself (Indian passport); the passport
            # number and every other record-only fact still park.
            foreign_status = (kind in ('radio', 'yesno', 'select', 'combobox') and _foreign_holder(text)
                              and _yes_no_fact(text, job_country) == 'no')
            # Only the word "passport" is excused for that yes/no; a date of birth, address ... beside it still parks.
            park_text = re.sub(r'passport', ' ', text, flags=re.I) if foreign_status else text
            if _PARK_QUESTION.search(park_text) or _ACADEMIC_FACT.search(text):
                park(q, 'personal data or a fact only a record can settle')
                continue
            if kind == 'text' and _EEO_QUESTION.search(text):
                park(q, 'demographic (EEO) question')  # never typed for him, and never left to the LLM
                continue
            if (kind == 'combobox' and not q['options'] and _LOCATION_QUESTION.search(text) and not _NOT_A_PLACE.search(text)
                    and not _NOT_HIS_CITY.search(text)):
                q['kind'] = kind = 'autocomplete'  # Greenhouse 'Location (City)': a react-select that lists options only once typed into
            if kind == 'autocomplete':  # Ashby / Greenhouse location: his own city from the persona, never a guess
                if not _LOCATION_QUESTION.search(text):
                    park(q, 'autocomplete that is not a location')
                elif not (getattr(persona, 'location', None) or '').strip():
                    park(q, 'no location in the persona')
                elif not _persona_places(persona.location)[0]:
                    park(q, 'no city in the persona location')
                else:
                    answers[i] = persona.location.strip()
            elif kind == 'checkbox':
                if _truth_certification(text) or (_CONSENT_QUESTION.search(text) and not _FACT_CLAIM.search(text)):
                    answers[i] = 'checked'
                else:
                    park(q, 'checkbox that is not a plain acknowledgement')
            elif kind == 'text':
                value = _contact_answer(text, q['type'], settings)
                if value is None:
                    fact = _yes_no_fact(text, job_country)
                    if fact == 'park':
                        park(q, 'work-status question that fixed facts cannot settle')
                        continue
                    value = fact.capitalize() if fact else _fixed_text_answer(text, q['type'], job_country)
                    if value is None:
                        open_text.append(i)
                        continue
                if not value:
                    park(q, 'numeric box whose currency, period or unit HUNT cannot state truthfully' if q['type'] == 'number'
                         else 'contact or link field with no configured value')
                    continue
                answers[i] = value
            else:  # radio / yesno / select / combobox
                if not q['options']:
                    park(q, 'no listed options to choose from')
                    continue
                option = _fixed_option(text, q['options'], job_country)
                if option == 'park':
                    park(q, 'work-status or demographic question that fixed facts cannot settle')
                elif option:
                    answers[i] = option
                else:
                    open_choice.append(i)
        common = dict(persona=persona, resume=artifact.resume, jd_title=job.title, jd_company=job.company,
                      jd_description=job.description)
        if found:
            # Every blocker so far (unsupported control, personal data, EEO, link, unknown fact, work status, a dropdown that
            # would not open) is one no LLM answer can resolve: the form is parked whatever it says, so spend no quota on it.
            # The deterministic answers (phone, fixed facts) are still filled below for the reviewer.
            for i in open_text + open_choice:
                park(questions[i], 'not asked: another required question already needs review')
            open_text, open_choice = [], []
        if open_text:
            generated = await screening_qa.answer_questions(**common, questions=[questions[i]['question'] for i in open_text])
            for i in open_text:
                value = (generated.get(questions[i]['question']) or '').strip()
                if not value or value == screening_qa._CANNED_FALLBACK or _EVASIVE_ANSWER.search(value):
                    park(questions[i], 'the LLM had no confident answer')
                else:
                    answers[i] = value
        if open_choice:
            picked = await screening_qa.choose_options(**common, candidate_facts=_candidate_facts(persona, job),
                questions=[(questions[i]['question'], questions[i]['options']) for i in open_choice])
            for i in open_choice:
                value = picked.get(questions[i]['question'])
                if not value or value not in questions[i]['options']:
                    park(questions[i], 'the LLM was unsure which option to choose')
                else:
                    answers[i] = value
        for i, q in enumerate(questions):
            if i not in answers:
                continue
            node, value = form.locator(f'[data-hunt-q="{i}"]'), answers[i]
            if q['kind'] == 'text' and q['type'] == 'number' and not re.fullmatch(r'\d+(\.\d+)?', value):
                park(q, 'numeric box and the answer is not a number')  # Playwright cannot type text into <input type=number>
                continue
            try:
                if q['kind'] == 'text':
                    await node.fill(value, timeout=5000)
                    ok = (await node.input_value(timeout=5000)).strip() == value
                elif q['kind'] == 'combobox':
                    await node.click(timeout=5000)
                    await form.page.get_by_role('option', name=value, exact=True).first.click(timeout=5000)
                    ok = await node.evaluate("f => {" + _COMBO_SELECTED_JS + " return selectedText(f); }", timeout=5000) == value
                elif q['kind'] == 'autocomplete':
                    if not await self._pick_place(form, node, *_persona_places(value)):
                        park(q, 'no suggestion in his own city and country')  # park rather than take the first suggestion
                        continue
                    # Ashby keeps the pick in the box; a react-select clears the box and shows it as the selected value.
                    ok = bool(await node.evaluate("f => {" + _COMBO_SELECTED_JS + " return selectedText(f) || f.value.trim(); }", timeout=5000))
                elif q['kind'] == 'select':
                    await node.select_option(label=value, timeout=5000)
                    ok = await node.evaluate('s => s.selectedOptions[0]?.textContent.replace(/\\s+/g, " ").trim()', timeout=5000) == value
                elif q['kind'] == 'checkbox':
                    try:
                        await node.check(timeout=3000)
                    except Exception:  # a visually hidden native box under its styled label: click the label like a person would
                        label = node.locator('xpath=ancestor::label[1]')
                        if not await label.count():
                            label = form.locator(f'label[for="{await node.get_attribute("id", timeout=3000) or ""}"]')
                        if await label.count():
                            await label.first.click(position={'x': 4, 'y': 4}, timeout=3000)  # the left edge, never a link in the label's middle
                        else:
                            await node.check(force=True, timeout=3000)
                    ok = await node.is_checked(timeout=5000)
                elif q['kind'] == 'yesno':
                    button = node.locator(f'button[data-option="{value.lower()}"]')
                    await button.click(timeout=5000)
                    ok = await button.get_attribute('aria-pressed', timeout=5000) == 'true'
                else:  # radio: click its label like a person would; fall back to the input itself
                    tag = f'{i}-{q["options"].index(value)}'
                    label = form.locator(f'[data-hunt-lbl="{tag}"]')
                    radio = form.locator(f'[data-hunt-opt="{tag}"]')
                    if await label.count():
                        await label.first.click(timeout=5000)
                    else:
                        await radio.check(timeout=5000)
                    ok = await radio.is_checked(timeout=5000)
                if not ok:
                    park(q, 'the control did not keep the answer')
                elif i in hear_tags:  # the group is answered by this one box: the others must not read as unanswered
                    tag, selectors = hear_tags[i]
                    for selector in selectors:
                        await form.locator(selector).evaluate_all("(els, t) => els.forEach(e => e.setAttribute('data-hunt-hear', t))", tag)
            except Exception as exc:  # a control that would not take the answer blocks only itself, never crashes the run
                park(q, f'filling failed: {type(exc).__name__}')
                try:
                    await form.page.keyboard.press('Escape')  # an open dropdown would swallow the next control's clicks
                except Exception:
                    pass
        return finish()

    async def submit(self, *, user_id, job, artifact, page):
        from hunt.auth.models import User
        from hunt.persona.repo import PersonaRepo
        from hunt.config import get_settings
        from hunt.cockpit.bus import event_bus
        def failure(reason):
            return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error=reason)
        async def failure_with_screenshot(reason):
            """A failure whose page is worth a look afterwards: keep a screenshot, but never let it hide the reason."""
            result = failure(reason)
            try:
                shot = await take_confirmation_screenshot(page, user_id=user_id, job_id=str(job.id), platform=self.platform_name)
                result.confirmation_screenshot_path = str(shot)
            except Exception as exc:
                log.warning('ats_failure_screenshot_failed', reason=reason, error=type(exc).__name__)
            return result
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
            navigated = []  # main-frame URLs requested during goto, kept even if goto itself times out
            def note_request(request):
                try:
                    if request.is_navigation_request() and request.frame == page.main_frame:
                        navigated.append(request.url)
                except Exception:
                    pass
            page.on('request', note_request)
            try:
                for attempt in range(2):  # one retry of a transient network error (DNS, connection reset, net timeout)
                    try:
                        response = await page.goto(url, wait_until='domcontentloaded', timeout=_GOTO_TIMEOUT_MS)
                        break
                    except Exception as exc:
                        if _closed_job_redirect(self.platform_name, navigated):
                            return failure('ats_job_closed')  # Point72: redirected to ?error=true, then the final hop hung
                        if attempt or not _TRANSIENT_NAV_ERROR.search(str(exc)):
                            raise
                        log.warning('ats_goto_retry', platform=self.platform_name, job_id=str(job.id), error=str(exc).splitlines()[0][:120])
                        await asyncio.sleep(_GOTO_RETRY_SECONDS)
            finally:
                page.remove_listener('request', note_request)
            if self.posting_identity(page.url) != identity:
                hops, request = [page.url, *navigated], getattr(response, 'request', None)
                while request is not None and len(hops) < 24:
                    hops.append(request.url)
                    request = request.redirected_from
                if _closed_job_redirect(self.platform_name, hops):
                    return failure('ats_job_closed')
                return failure('ats_redirect_unsupported')
            # A redirect to another page (or Greenhouse's ?error=true) was classified above; a 404/410 on the posting's own URL is final.
            if response is not None and response.status in (404, 410):
                return failure('ats_job_not_hosted')  # e.g. Cursor on Ashby: listed in the API, but no hosted application page
            if await page.locator(_CAPTCHA_PRESENT).count():
                return SubmitResult(status=SubmitStatus.CAPTCHA, platform=self.platform_name, error='ats_captcha_or_otp_requires_human')
            root_selector = '#form[role="tabpanel"]:visible, form:visible' if self.platform_name == 'ashby' else 'form:visible'
            form = page.locator(root_selector)
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError
            try:
                await form.first.wait_for(state='visible', timeout=_FORM_WAIT_MS)
            except PlaywrightTimeoutError:
                return await failure_with_screenshot('ats_application_form_unverified')
            if await form.count() != 1:
                return await failure_with_screenshot('ats_application_form_unverified')
            form = form.first
            if self.platform_name == 'greenhouse' and await page.evaluate(_NEEDS_HYDRATION_JS):
                try:  # fill only once React owns the inputs, or hydration wipes what was typed
                    await page.wait_for_function(_REACT_HYDRATED_JS, timeout=_HYDRATION_TIMEOUT_MS)
                except Exception:
                    return failure('ats_form_not_hydrated')
                if await page.locator(_CAPTCHA_PRESENT).count():
                    return SubmitResult(status=SubmitStatus.CAPTCHA, platform=self.platform_name, error='ats_captcha_or_otp_requires_human')
            reason = await self._fill_identity(page, form, identity, email=owner.email, name=name, mode='initial')
            if reason:
                return failure(reason)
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
            await upload.set_input_files(str(pdf), timeout=10000)
            attached, retries = 'missing', 0
            deadline = asyncio.get_running_loop().time() + _RESUME_READBACK_SECONDS
            while True:  # Greenhouse swaps the input for a filename chip ~1s after a good upload, or flags an uploader error
                attached = await _resume_attached(form, upload, pdf.name)
                if attached == 'ok':
                    break
                if attached == 'error':
                    if await upload.count() != 1:  # input gone: the chip may be on its way; no retry spent, keep polling to the deadline
                        if asyncio.get_running_loop().time() >= deadline:
                            break
                        await asyncio.sleep(.5)
                        continue
                    if retries >= _RESUME_UPLOAD_RETRIES:
                        break
                    await asyncio.sleep(_RESUME_RETRY_PAUSE)  # the uploader was not ready: give it a moment, upload again
                    if await _resume_attached(form, upload, pdf.name) == 'ok':  # it finished during the pause: nothing to redo
                        attached = 'ok'
                        break
                    if await upload.count() == 1:  # a retry counts only when a real re-upload happens
                        retries += 1
                        try:  # clear first: re-selecting the identical file would fire no change event
                            await upload.set_input_files([], timeout=3000)
                            await upload.set_input_files(str(pdf), timeout=3000)
                        except Exception:
                            pass
                        await asyncio.sleep(_RESUME_REUPLOAD_SETTLE)
                        deadline = asyncio.get_running_loop().time() + _RESUME_READBACK_SECONDS
                    continue
                if asyncio.get_running_loop().time() >= deadline:
                    break
                await asyncio.sleep(.5)
            if attached != 'ok':
                return await failure_with_screenshot('ats_resume_readback_failed')
            if self.platform_name == 'lever':  # Lever parses the resume and autofills; wait it out, then restate identity
                try:
                    await page.wait_for_function("() => !/Analyzing resume/i.test("
                        "document.querySelector('li.application-question.resume')?.innerText || '')", timeout=20000)
                except Exception:
                    pass
            await self._wait_form_settled(form)  # a resume upload can reset the form (autofill/parse): look again
            reason = await self._fill_identity(page, form, identity, email=owner.email, name=name, mode='refill')
            if reason:
                return failure(reason)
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
                }, true); }""", timeout=5000)
            if self.platform_name in ('ashby', 'lever'):
                await terminal.evaluate("""chosen => chosen.addEventListener('click', event => {
                    if(event.isTrusted && !chosen.disabled && event.target.closest('button,input')===chosen &&
                       (!chosen.form || chosen.form.checkValidity()))
                        window.__hunt_ats_human_submit();
                }, true)""", timeout=5000)
            ready = await _eval_retry(form, _READY_JS) and await terminal.is_enabled(timeout=5000)
            from hunt.submit.models import SubmitMode
            from hunt.submit.platforms._shared import current_submit_mode
            auto = get_settings().ats_auto_submit and current_submit_mode() == SubmitMode.AUTO_SUBMIT
            blockers: list[dict] = []
            if auto and not ready and await self._answer_required(form, job=job, artifact=artifact, persona=persona, blockers=blockers):
                ready = await _eval_retry(form, _READY_JS) and await terminal.is_enabled(timeout=5000)
            if auto and not ready and not blockers:
                # The filler found nothing to park, yet the form is not ready: name the required controls it never saw.
                try:
                    unseen = await _eval_retry(form, _UNANSWERED_REQUIRED_JS)
                except Exception:
                    unseen = []
                blockers.extend({'question': str(label)[:120], 'kind': 'unseen', 'reason': 'required field the filler cannot see'}
                                for label in (unseen or [])[:10])
                if not blockers:
                    blockers.append({'question': '', 'kind': 'unseen',
                                     'reason': 'submit button disabled / form invalid, no empty required field found'})
            if auto and not ready:
                log.warning('ats_manual_review', platform=self.platform_name, job_id=str(job.id), url=page.url,
                            blockers=[f"{b['question'] or '?'} [{b['kind']}]: {b['reason']}" for b in blockers])
            seconds = get_settings().submit_handoff_seconds
            try:
                await asyncio.wait_for(event_bus.emit(user_id=user_id,
                    kind='submit_ready' if ready else 'submit_manual_review', agent='submitter',
                    summary=f'{job.company}: review application' if ready else f'{job.company}: required fields need your input',
                    payload={'job_id':str(job.id),'platform':self.platform_name,'form_url':page.url,'handoff_seconds':seconds,
                             **({'blockers': blockers} if blockers and not ready else {})}),timeout=2)
            except Exception:
                pass
            # Automated final click only with ATS_AUTO_SUBMIT and SUBMIT_MODE=auto_submit; otherwise a human clicks.
            outcome = 'timeout'
            validation_text = ''  # a visible failure banner's own words (Ashby: "flagged as possible spam")
            clicked = False
            if auto and ready:
                if self.posting_identity(page.url) != identity:
                    return failure('ats_redirect_unsupported')
                # Last look before the irreversible click: identity and resume must still be what we typed.
                reason = await self._fill_identity(page, form, identity, email=owner.email, name=name, mode='strict')
                if reason:
                    return failure(reason)
                if await _resume_attached(form, upload, pdf.name) != 'ok':
                    return failure('ats_resume_cleared_after_fill')
                await terminal.click(timeout=5000)
                clicked = True
                human_submitted = True
                seconds = max(seconds, 60)
            if seconds > 0:
                try:
                    async with asyncio.timeout(seconds):
                        ticks = 0
                        while True:
                            from playwright.async_api import Error as PlaywrightError
                            ticks += 1
                            try:
                                success = await page.locator(self.success_selector).evaluate_all('els => els.some(el => el.getClientRects().length)')
                                if not success and self.success_text:  # a confirmation page whose markup we do not know: its wording
                                    # Only once the form itself is gone: a description saying "thank you for applying" above a form that is
                                    # still on screen (a re-render that hides the submit button) is not a confirmation.
                                    success = await page.evaluate(_SUCCESS_TEXT_JS, self.success_text)
                                if human_submitted and success and not await terminal.count():
                                    outcome = 'success' if self.posting_identity(page.url) == identity else 'unknown_redirect'
                                    break
                                if clicked and ticks % 3 == 0 and await page.locator(_CHALLENGE_SHOWN).count():
                                    outcome = 'captcha'  # a challenge opened over the form: only a person can solve it
                                    break
                                if clicked and ticks % 10 == 0:
                                    found = await page.evaluate(_VALIDATION_ERRORS_JS)
                                    if found:
                                        outcome, validation_text = 'validation', _banner_text(found)
                                        break
                            except PlaywrightError as exc:
                                if 'Execution context was destroyed, most likely because of a navigation' not in str(exc):
                                    raise
                                # Navigation may replace the document between read-only checks.
                                # Retry within the same deadline; an exception never proves success.
                            await asyncio.sleep(.1)
                except TimeoutError:
                    pass
            if clicked and outcome == 'timeout':
                try:
                    found = await page.evaluate(_VALIDATION_ERRORS_JS)
                    if found:
                        outcome, validation_text = 'validation', _banner_text(found)
                except Exception:
                    pass
            screenshot = await take_confirmation_screenshot(page,user_id=user_id,job_id=str(job.id),platform=self.platform_name)
            if outcome == 'captcha':
                return SubmitResult(status=SubmitStatus.CAPTCHA, platform=self.platform_name, confirmation_url=page.url,
                    confirmation_screenshot_path=str(screenshot), error='ats_captcha_or_otp_requires_human')
            return SubmitResult(status=SubmitStatus.SUBMITTED if outcome=='success' else
                SubmitStatus.READY_FOR_SUBMIT if ready and not auto else SubmitStatus.FAILED,
                platform=self.platform_name, confirmation_url=page.url,
                confirmation_screenshot_path=str(screenshot),
                error=None if outcome=='success' else (
                        f'ats_submit_validation_failed: {validation_text}' if validation_text else 'ats_submit_validation_failed')
                    if outcome=='validation'
                    else 'ats_auto_submit_unconfirmed' if ready and auto
                    else 'ats_handoff_timeout' if ready else 'ats_required_fields_need_review')
        except Exception as exc:
            from hunt.submit.orchestrator import _PROVIDER_LIMIT_ERRORS
            if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
                raise  # LLM quota/outage while answering: the orchestrator leaves the job queued
            import logging
            logging.getLogger(__name__).warning('%s submit failed for %s: %s: %s', self.platform_name, job.url,
                                                type(exc).__name__, str(exc).splitlines()[0][:200] if str(exc) else '')
            return failure(f'ats_browser_error:{type(exc).__name__}')


class GreenhouseSubmitter(HostedATSSubmitter):
    platform_name = 'greenhouse'
    success_selector = '#application_confirmation'


class LeverSubmitter(HostedATSSubmitter):
    platform_name = 'lever'
    success_selector = '.application-confirmation'


class AshbySubmitter(HostedATSSubmitter):
    platform_name = 'ashby'
    success_selector = ('[data-testid="application-success"], .ashby-application-form-success, '
                        '.ashby-application-form-success-container')
    success_text = r'application (was )?(successfully )?submitted|thank you for applying'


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
        # R294112, JR-12345, Senior-AI-Engineer_R-294103-1 (a trailing -N is the posting's variant, not part of the id).
        match = re.search(r'(?:^|_)((?:[A-Za-z]{1,8}-[0-9]{4,})|(?:[A-Za-z]{1,8}[0-9]{4,}))(?:-[0-9]+)?$', job_parts[-1])
        if not match:
            return None
        # The hyphen is cosmetic: R-294112 and R294112 are the same requisition.
        return (parsed.hostname, parts[0], match.group(1).replace('-', '').upper())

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
