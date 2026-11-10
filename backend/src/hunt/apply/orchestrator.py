from __future__ import annotations

import math
import re
from collections import Counter

from beanie import PydanticObjectId

from hunt.apply.critic import critique
from hunt.apply.models import TailoredArtifact
from hunt.apply.tailor import (
    GATE_EXEMPT_TERMS, TailorOutput, _norm_tokens, analyze_jd, persona_keywords, persona_plain_text,
    persona_text, persona_total_years, skill_terms, tailor_for_job,
)
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.models import PersonaIn
from hunt.persona.repo import PersonaRepo
from hunt.submit.review import _resume_text


MAX_REVISIONS = 2
SUBMIT_GATE_SCORE = 0.80  # matches hunt.submit.tier_router.SUBMIT_GATE_SCORE
KEYWORD_COVERAGE_MIN = 0.70  # share of persona-held JD keywords the resume must show

# With the level gate off a critic flag only RANKS the job lower when it is plainly level/seniority wording
# (allow-list); anything else, or anything that also carries fabrication / eligibility wording, stops auto-submit
# because an automatic answer that could be untrue is never acceptable (a person decides). When in doubt, PARK.
_NON_LEVEL_FLAG_RE = re.compile(
    r"fabricat|invent|unsupported|not (in|supported)|overclaim|claim|false|fake|mislead|unverif|exaggerat"
    r"|made[- ]?up|\blie[sd]?\b|\blying\b|inflat|authori[sz]|clearance|visa|sponsor|citizen|work permit"
    r"|overstat|misrepresent|embellish|\bpad(ded)?\b|contradict|cannot verify|can'?t verify|don'?t match|doesn'?t match"
    r"|mismatch.*persona|unsupportab"
    r"|evidence|proof|reloca|on-?site|location|resid|reside|eligib|right to work|security|background check|polygraph"
    r"|export control|itar|green card|\bh-?1b\b|\bopt\b|\bus person|work status|legally"
    # resume-side assertions or a persona comparison: the flag may say the RESUME has what the persona lacks
    # (fabrication), and a gap word cannot tell which side lacks it, so these always block
    r"|\b(?:lists|includes|included|adds|added|describes|described|says|states|stated|mentions|cites|asserts)\b"
    # hard-requirement eligibility that is not a skill gap, and resume-quality problems
    r"|\bbased\b|passport|permanent resident|\bpr\b|fluen|language|degree|\bph\.?d\b|master'?s|bachelor|certif|licen"
    r"|stuff|duplicat",
    re.IGNORECASE)
# Skill/keyword/seniority GAP wording ("Missing observability keywords", "Resume lacks Kafka", "Keyword gap"): the
# resume merely does not show something the JD wants. That only ranks the job lower (standing mandate 2026-11-06),
# so with the level gate off it is ignorable, but only when no fabrication/eligibility wording is also present.
_GAP_FLAG_RE = re.compile(
    r"\b(missing|misses|lacks?|lacking|absent|absence|gaps?|keywords?|unfamiliar|short of|shortfall"
    r"|no (?:\w+[- ]){0,2}(?:experience|exposure|background)|limited (?:experience|exposure)"
    r"|not (?:listed|mentioned|shown|demonstrated|present|covered|highlighted)|without (?:experience|exposure))\b",
    re.IGNORECASE)
# Pure level wording is an allow-list: once the level vocabulary and neutral filler are removed, no word may remain.
# Any other word (a skill, employer, degree, claim) means the flag says something else, so it blocks.
_LEVEL_VOCAB = frozenset({
    "level", "senior", "seniority", "junior", "staff", "principal", "year", "years", "yr", "yrs", "yoe", "sr", "jr",
    "over", "under", "overqualified", "underqualified", "qualified", "lead", "tier", "band", "grade", "mismatch"})
_LEVEL_FILLER = frozenset({
    "jd", "asks", "ask", "requires", "require", "required", "needs", "need", "needed", "role", "roles", "is", "are",
    "above", "below", "beyond", "persona", "the", "a", "an", "of", "and", "for", "with", "to", "at", "least",
    "minimum", "min", "plus", "experience", "exceeds", "exceed", "higher", "lower", "than", "your", "candidate",
    "engineer", "scope", "position", "title", "job", "n", "or", "in", "by", "more", "less", "too", "expects",
    "this", "that", "expected", "looking", "seeking", "wants", "want", "demands", "stated", "listed", "range", "relevant", "total",
    "vs", "versus", "has", "have", "only", "short", "shy", "fewer", "about", "approximately", "roughly", "against", "s"})


def _is_pure_level_flag(flag: str) -> bool:
    """True only for a flag made of level/seniority/years wording and neutral filler (digits and punctuation ignored)."""
    words = re.findall(r"[a-z]+", flag.lower())
    return bool(words) and any(w in _LEVEL_VOCAB for w in words) and all(
        w in _LEVEL_VOCAB or w in _LEVEL_FILLER for w in words)


def _level_gate_enabled() -> bool:
    from hunt.submit import tier_router   # lazy: submit.orchestrator imports this module
    return tier_router.level_gate_enabled()


def blocking_human_flag(flags, gate_on: bool) -> str | None:
    """The first critic flag that must keep a pass out of auto-submit, else None. Gate on: any flag.
    Gate off: blocking is the default; only a flag that is pure level/seniority/years wording (allow-list) or
    plain skill/keyword/seniority gap wording, and carries no fabrication/eligibility/contradiction wording, is
    ignorable, and it only ranks lower."""
    cleaned = [str(f).strip() for f in (flags or []) if str(f).strip()]
    if gate_on:
        return cleaned[0] if cleaned else None
    return next((f for f in cleaned if _NON_LEVEL_FLAG_RE.search(f)
                 or not (_is_pure_level_flag(f) or _GAP_FLAG_RE.search(f))), None)


def _keyword_coverage(wanted: list[str], artifact: TailorOutput) -> tuple[float, list[str]]:
    """Coverage of the JD top keywords the persona HAS; keywords the persona lacks never count."""
    if not wanted:
        return 1.0, []
    have = skill_terms(_resume_text(artifact))
    missing = [k for k in wanted if k not in have]
    return round((len(wanted) - len(missing)) / len(wanted), 2), missing


def _coverage_note(coverage: float, missing: list[str]) -> str:
    return (
        f"ATS keyword coverage is {coverage:.0%} (min {KEYWORD_COVERAGE_MIN:.0%}). "
        f"Missing JD keywords that ARE in the persona: {', '.join(missing)}. "
        "Add each ONCE in the Core stack line. Never repeat a keyword more than twice in the summary and "
        "Core stack line combined. Experience and Projects bullets may use a skill wherever the persona "
        "genuinely shows it."
    )


# --- deterministic fabrication gate (runs before the critic, every attempt) ---------------

_SENIORITY_WORDS = ("principal", "staff", "architect", "lead", "head", "director", "manager",
                    "senior", "sr", "chief", "vp", "distinguished", "fellow", "founder")
# "Private Limited" is one suffix; a run of suffix words ('Acme Corp Private Limited') is one name, never split.
_ORG_SUFFIX = r"(?:Inc|Ltd|LLC|Pvt|Corp|Corporation|Private[^\S\r\n]+Limited|Limited|GmbH|University|Institute|College)"
# One capitalised token; a '.' belongs to it only when a word character follows ('Amazon.com'), so a sentence
# period ('Jobgether. My') ends the name. Words join on any whitespace but a newline (NBSP, U+202F, U+3000
# included): a name never spans a line.
_ORG_WORD = r"[A-Z][\w&-]*(?:\.[\w&-]+)*"
_ORG_J = r"[^\S\r\n]+"
_ORG_SUFFIXED = re.compile(rf"\b((?:{_ORG_WORD}{_ORG_J}){{0,3}}{_ORG_SUFFIX}(?:{_ORG_J}{_ORG_SUFFIX})*)\b")
_ORG_AT = re.compile(rf"(?:\bat|@)(?:{_ORG_J}|[^\S\r\n]*\r?\n[^\S\r\n]*)({_ORG_WORD}(?:{_ORG_J}{_ORG_WORD}){{0,3}})")
_ORG_SUFFIX_ONLY = re.compile(rf"{_ORG_SUFFIX}(?:{_ORG_J}{_ORG_SUFFIX})*")
# A suffix with no name before it on its line: the name may end the previous line (ONE newline), or the
# suffix may open an 'of' form ('University of Delhi').
_ORG_PREV_LINE = re.compile(rf"({_ORG_WORD}(?:{_ORG_J}{_ORG_WORD}){{0,2}})[^\S\r\n]*\r?\n[^\S\r\n]*$")
_ORG_OF_FORM = re.compile(rf"{_ORG_J}of(?:{_ORG_J}{_ORG_WORD}){{1,3}}")


def _complete_lone_suffix(text: str, m: re.Match, shown: str) -> str:
    """A suffix-only capture ('University') completed from the text around it, or returned unchanged."""
    prev = _ORG_PREV_LINE.search(text[:m.start()])
    if prev:
        return f"{prev.group(1)} {shown}"
    tail = _ORG_OF_FORM.match(text, m.end())
    return f"{shown} {' '.join(tail.group(0).split())}" if tail else shown
_ORG_AT_STOP = frozenset({"scale", "production", "speed", "the"})   # "at Scale", "at the edge" are not employers
_YEAR_CLAIM = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
# "N years of/in/with <skill>": what follows names the skill the claim is about.
_YEAR_SKILL_AFTER = re.compile(
    r"\s+(?:of|in|with)\s+(?:(?:hands-on|professional|production|practical|commercial)\s+)?([^\n]{0,40})", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])(?<!\d-)([\u20b9$]?)(\d[\d,]*(?:\.\d+)?)\s?(%|x\b|k\b|m\b|cr\b|lakh\b|lpa\b)?", re.IGNORECASE)
_YEARS_AFTER = re.compile(r"\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)

# Ambiguous skill words are checked in context on the raw (case-sensitive) text: each is a failure
# unless the persona's own text matches the same pattern.
_CONTEXT_CHECKS = (
    ("Go", re.compile(r"(?:^|[,;:(]\s*)Go\s*(?:[,;)]|$)|\bGolang\b", re.M)),
    ("Node", re.compile(r"\bNode(?:\.?(?:js|JS))?\b")),
    ("REST API", re.compile(r"\bREST(?:ful)?\s+API")),
    ("Hugging Face", re.compile(r"Hugging\s*Face")),
    ("vector search/database", re.compile(r"vector\s+(?:db|database|store|search)", re.IGNORECASE)),
)
ALLOWED_HEADINGS = frozenset({"skills", "experience", "projects", "education", "certifications"})
RESUME_WORD_MAX = 600


def _unsupported_skills(text: str, have: set[str], plain: str, lacks: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Skill terms in text the persona does not evidence: vocabulary terms first (sorted), then JD keywords the
    persona lacks (`lacks`: this reaches the prose-exempt words such as 'eval'), then ambiguous words that fail
    their context check. The single predicate behind the gate, the skills strip and the cover-letter strip."""
    found = skill_terms(text)
    terms = sorted((found - have) - GATE_EXEMPT_TERMS)
    lacked = sorted((found & set(lacks)) - have - set(terms))
    return terms + lacked + [label for label, pat in _CONTEXT_CHECKS if pat.search(text) and not pat.search(plain)]


def _resume_parts(artifact: TailorOutput) -> list[str]:
    """Resume body parts. The name and contact line are excluded (their digits and separators are not claims)."""
    r = artifact.resume
    parts = [r.headline, r.summary]
    for block in r.blocks:
        parts.append(block.heading)
        parts.extend(block.bullets)
        if block.body:
            parts.append(block.body)
    return [p for p in parts if p]


def _output_text(artifact: TailorOutput) -> str:
    """Resume body + cover letter."""
    return "\n".join([*_resume_parts(artifact), *([artifact.cover_letter] if artifact.cover_letter else [])])


def _phrase(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", (value or "").lower()).split())


def _numbers(text: str) -> list[tuple[str, str, str]]:
    """(raw, number, unit) for figures that need provenance: unit/currency, or >=2 integer digits."""
    found = []
    for m in _NUMBER.finditer(text):
        cur, num, unit = m.group(1), m.group(2).replace(",", ""), (m.group(3) or "").lower()
        if not unit and not cur:
            if re.fullmatch(r"(19|20)\d{2}", num) or len(num.split(".")[0]) < 2:
                continue
            if _YEARS_AFTER.match(text[m.end():]):
                continue
        found.append((m.group(0).strip(), num, unit))
    return found


def _skill_years_limit(persona: PersonaIn, after: str, total: float | None) -> tuple[bool, int | None]:
    """(is_skill_claim, limit) for text following 'N years': the matched persona skill's years, else floor(total)."""
    m = _YEAR_SKILL_AFTER.match(after)
    if not m:
        return False, None
    rest = m.group(1).lower()
    best = None
    for s in persona.skills:
        name = s.name.lower().strip()
        if name and rest.startswith(name) and not re.match(r"\w", rest[len(name):len(name) + 1] or " "):
            if best is None or len(name) > len(best.name):
                best = s
    if best is None:
        return False, None
    if best.years:
        return True, math.floor(best.years)
    return True, (math.floor(total) if total is not None else None)


def _lacked_keywords(persona, jd_keywords: list[str] | None, jd_description: str | None) -> frozenset[str]:
    """JD top keywords the persona does not evidence. `jd_keywords` wins; else they come from the JD text."""
    if jd_keywords is None:
        jd_keywords = analyze_jd("", jd_description).top_keywords if jd_description else []
    have = persona_keywords(persona)
    return frozenset(k for k in jd_keywords if k not in have)


def _core_stack_lines(text: str) -> list[str]:
    """The item lists after each 'Core stack:' in text: up to the sentence end, a newline, or the closing
    parenthesis of a '(core stack: ...)' (the same bounds the strip uses)."""
    lines = []
    for hit in _CORE_STACK.finditer(text or ""):
        rest = text[hit.end():]
        end = _CORE_END.search(rest)
        stop = end.start() if end else len(rest)
        if text[:hit.start()].count("(") > text[:hit.start()].count(")"):
            close = rest.find(")")
            if 0 <= close < stop:
                stop = close
        lines.append(rest[:stop])
    return lines


def _lacked_claim_zones(artifact: TailorOutput) -> list[str]:
    """Where a lacked JD keyword is a claim: Core stack lines, the Skills block, and the cover letter."""
    r = artifact.resume
    zones = list(_core_stack_lines(r.summary or ""))
    for block in r.blocks:
        lines = [*block.bullets, *([block.body] if block.body else [])]
        if (block.heading or "").strip().lower() == "skills":
            zones += lines
        else:
            zones += [c for line in lines for c in _core_stack_lines(line)]
    return [*zones, *([artifact.cover_letter] if artifact.cover_letter else [])]


def _validate_artifact(persona, artifact: TailorOutput, company: str | None = None,
                       jd_description: str | None = None, jd_keywords: list[str] | None = None) -> list[str]:
    """Hard failures: anything in the output that the persona does not support. [] = clean."""
    if not isinstance(persona, PersonaIn):
        return []
    resume_text = "\n".join(_resume_parts(artifact))
    cover_text = artifact.cover_letter or ""
    text = _output_text(artifact)
    ptext = persona_text(persona)
    jd = (jd_description or "").lower()
    failures: list[str] = []

    # a. skill terms the persona does not evidence (plain prose words are exempt; ambiguous ones go by context)
    failures += [f"skill '{t}' is not in the persona"
                 for t in _unsupported_skills(text, persona_keywords(persona), persona_plain_text(persona))]
    # a2. JD keywords the persona lacks, claimed in a Core stack line, the Skills block or the cover letter
    #     (reaches the prose-exempt words such as 'eval'; the strips use the same predicate)
    lacks = _lacked_keywords(persona, jd_keywords, jd_description)
    if lacks:
        have = persona_keywords(persona)
        claimed = sorted({t for zone in _lacked_claim_zones(artifact) for t in skill_terms(zone) & lacks} - have)
        failures += [f"skill '{t}' is not in the persona" for t in claimed
                     if f"skill '{t}' is not in the persona" not in failures]

    # b. employers / institutions that are not the persona's (or the target company)
    orgs = [o.lower() for o in (
        [e.company for e in persona.experiences] + [e.institution for e in persona.educations]
        + [p.name for p in persona.projects] + [c.issuer or "" for c in persona.certifications]) if o]
    comp = re.sub(r"\s*\([^)]*\)", "", company or "").strip().lower()      # "Acme (partner employer)" -> "acme"
    seen: set[str] = set()
    for zone, ztext in (("resume", resume_text), ("cover", cover_text)):
        for pat in (_ORG_SUFFIXED, _ORG_AT):
            for m in pat.finditer(ztext):
                shown = " ".join(m.group(1).strip(" .,-").split())
                lone = False
                if pat is _ORG_SUFFIXED and _ORG_SUFFIX_ONLY.fullmatch(shown):
                    shown = _complete_lone_suffix(ztext, m, shown)
                    lone = bool(_ORG_SUFFIX_ONLY.fullmatch(shown))     # still a bare suffix: never an allowed name
                cand = shown.lower()
                if not cand or cand in seen:
                    continue
                if pat is _ORG_AT and cand.split()[0] in _ORG_AT_STOP:
                    continue
                seen.add(cand)
                if not lone and (cand in ptext or any(o in cand for o in orgs)
                                 or (comp and (comp in cand or cand in comp))):
                    continue
                if not lone and zone == "cover" and cand in jd:      # the cover letter may name what the JD itself names
                    continue
                failures.append(f"organisation '{shown}' is not in the persona")

    # c. year claims above what the persona shows
    total = persona_total_years(persona)
    for m in _YEAR_CLAIM.finditer(text):
        n = int(m.group(1))
        is_skill, limit = _skill_years_limit(persona, text[m.end():], total)
        if limit is None and total is not None:
            limit = math.floor(total)
        if limit is not None:
            if n > limit:
                what = "that skill" if is_skill else "total experience"
                failures.append(f"claims {n} years but the persona shows at most {limit} for {what} (total ~{total:g})"
                                if total is not None else f"claims {n} years but the persona shows at most {limit}")
        elif not re.search(rf"(?<!\d){n}(?!\d)", ptext):
            failures.append(f"claims {n} years and the persona has no dated experience or such figure")

    # d. seniority words the persona never uses in its headline or job titles
    claim_zone = f"{artifact.resume.headline}\n{artifact.resume.summary}".lower()
    title_zone = " ".join([persona.headline or "", *(e.title for e in persona.experiences)]).lower()
    for word in _SENIORITY_WORDS:
        if re.search(rf"\b{word}\b", claim_zone) and not re.search(rf"\b{word}\b", title_zone):
            failures.append(f"seniority word '{word}' is not in the persona's headline or job titles")

    # d2. the headline is the candidate's real headline or one of their real job titles
    allowed_titles = [_phrase(x) for x in [persona.headline or "", *(e.title for e in persona.experiences)] if x]
    headline = _phrase(artifact.resume.headline)
    if allowed_titles and headline and not any(headline in a for a in allowed_titles):
        failures.append(f"headline '{artifact.resume.headline}' is not the candidate's real headline or a real job title")

    # e. numeric provenance (figures must be the persona's own, verbatim)
    p_keys = {(num, unit) for _, num, unit in
              ((m.group(0), m.group(2).replace(",", ""), (m.group(3) or "").lower()) for m in _NUMBER.finditer(ptext))}
    p_nums = {num for num, _ in p_keys}
    for zone, ztext in (("resume", resume_text), ("cover", cover_text)):
        for raw, num, unit in _numbers(ztext):
            ok = (num, unit) in p_keys if unit or raw[:1] in "\u20b9$" else num in p_nums
            if ok or (zone == "cover" and raw.lower() in jd):
                continue
            failures.append(f"number '{raw}' is not in the persona")

    # f. cheap ATS checks
    for block in artifact.resume.blocks:
        if block.heading.strip().lower() not in ALLOWED_HEADINGS:
            failures.append(f"non-standard heading '{block.heading}' (allowed: Skills, Experience, Projects, "
                            "Education, Certifications; the summary is rendered separately)")
    if "|" in resume_text:
        failures.append("ATS format: '|' (column/table separator) found in the resume")
    if "\t" in resume_text:
        failures.append("ATS format: tab-aligned columns found in the resume")
    if "**" in resume_text:
        failures.append("ATS format: markdown '**' found in the resume (plain text only)")
    if any(line.lstrip().startswith("#") for line in resume_text.splitlines()):
        failures.append("ATS format: a line starting with '#' (markdown heading) found in the resume")
    words = len(resume_text.split())
    if words > RESUME_WORD_MAX:
        failures.append(f"resume is {words} words (max {RESUME_WORD_MAX}; it must fit one page)")
    return failures


def _remove_note(failures: list[str]) -> str:
    return ("Remove: " + "; ".join(failures) + ". Use only employers, skills, years, titles and figures "
            "that appear in the persona, verbatim.")


_CORE_END = re.compile(r"[.!?](?:\s|$)|\n")


def _evidence_warnings(artifact: TailorOutput) -> list[str]:
    """Warn-level: Core stack keywords need bullet evidence; headline + summary + Core line may not stuff a keyword."""
    r = artifact.resume
    warnings: list[str] = []
    zones = [r.summary] + [b for blk in r.blocks for b in [*blk.bullets, blk.body or ""]]
    core_line, core_in_summary = None, False
    for i, z in enumerate(zones):
        low = z.lower()
        if "core stack:" in low:
            rest = z[low.index("core stack:") + len("core stack:"):]
            core_line, core_in_summary = _CORE_END.split(rest, 1)[0], i == 0
            break
    if core_line is not None:
        core_terms = skill_terms(core_line)
        evidence = skill_terms("\n".join(
            b for blk in r.blocks if re.search(r"experience|project", blk.heading, re.I)
            for b in [*blk.bullets, blk.body or ""]))
        warnings += [f"Core stack keyword '{k}' has no Experience/Projects bullet showing it"
                     for k in sorted(core_terms - evidence)]
    # Repetition is counted only where stuffing happens; bullets may use a skill wherever it is genuine.
    stuffed = [r.headline, r.summary] + ([core_line] if core_line is not None and not core_in_summary else [])
    for k, n in sorted(Counter(_norm_tokens("\n".join(stuffed))).items()):
        if n > 2:
            warnings.append(f"keyword '{k}' appears {n} times in the headline, summary and Core stack line "
                            "(max 2): remove the repetition")
    return warnings


def _normalize_separators(resume) -> None:
    """The model likes 'Python | SQL' and 'email | phone'; '|' reads as a table column to ATS parsers.
    Swap it for a middle dot in place, so a formatting habit never fails the ATS gate."""
    fix = lambda text: re.sub(r"\s*\|\s*", " · ", text) if text else text
    resume.headline, resume.contact_line, resume.summary = fix(resume.headline), fix(resume.contact_line), fix(resume.summary)
    for block in resume.blocks:
        block.body = fix(block.body)
        block.bullets = [fix(b) for b in block.bullets]


_CORE_STACK_HEADING = re.compile(r"^\s*core\s+stack\s*:?\s*$", re.I)


def _fold_core_stack_block(resume) -> None:
    """The prompt asks for a 'Core stack:' line; the model sometimes makes it a section of its own, which ATS
    parsers (and the heading gate) reject. Fold it into Skills as one line, in place."""
    core = [b for b in resume.blocks if _CORE_STACK_HEADING.match(b.heading or "")]
    if not core:
        return
    items = [x.strip() for b in core for x in ([b.body] if b.body else []) + b.bullets if x and x.strip()]
    rest = [b for b in resume.blocks if b not in core]
    line = ["Core stack: " + ", ".join(items)] if items else []
    skills = next((b for b in rest if (b.heading or "").strip().lower() == "skills"), None)
    if skills is not None:
        skills.bullets = line + skills.bullets
    elif line:
        at = resume.blocks.index(core[0])
        rest.insert(len([b for b in resume.blocks[:at] if b not in core]),
                    type(core[0])(heading="Skills", bullets=line))
    resume.blocks = rest


# 'Senior', 'Sr.', 'senior-level' as a standalone word; an optional article before it is re-chosen afterwards.
# Glued forms ('Senior/Lead', '(Senior)', 'senior-most', 'SR-71') are left alone and still go to the gate.
_SENIOR_CLAIM = re.compile(r"(?<![\w/(-])(?:(\b[Aa]n?)\s+)?(?:senior-level|senior|sr\.|sr)(?![\w/)-])\s*", re.I)


# 'Lead', 'Principal', 'Staff' as the title adjective of the candidate's OWN title: only at the start of the
# headline / summary / a summary sentence (optionally after a/an), followed by 0-3 Title-Case or ALL-CAPS words
# and then a role noun. Any lowercase word between ('the', 'data', a verb object) means it is not a title, so
# 'Lead the engineer team', 'Lead data analyst training', 'Built a lead scoring model', 'Tech Lead Python
# Developer' and 'Worked with the lead engineer' are never touched, nor are the compounds lead scoring /
# generation / time, principal component(s) and staff augmentation.
_ROLE_NOUN = (r"(?i:(?:engineer|developer|scientist|architect|analyst|manager|consultant|programmer|specialist|"
              r"researcher|designer))")
_TITLE_WORD = r"(?-i:[A-Z0-9][A-Za-z0-9/+#.&-]*)"
_RANK_COMPOUND = r"(?!(?:scoring|generation|time)\b|components?\b|augmentation\b)"
_RANK_CLAIMS = {
    word: re.compile(
        rf"(?:^|(?<=[.!?]\s))(?:(\b[Aa]n?)\s+)?{word}\s+{_RANK_COMPOUND}"
        rf"(?=(?:{_TITLE_WORD}\s+){{0,3}}{_ROLE_NOUN}\b)", re.I | re.M)
    for word in ("lead", "principal", "staff")
}
_ACRONYM = re.compile(r"[A-Z][A-Z&]+")
_AN_ACRONYM_LETTERS = "AEFHILMNORSX"      # letter names that start with a vowel sound: ef, el, em, en, ess, ex...
_YOO_WORD = re.compile(r"(?:use|usa|uti|uni|eu)", re.I)


def _article_for(following: str) -> str:
    """'a' or 'an' for the word that starts `following`: by letter name for an acronym (an ML, an SRE, an R&D,
    a UI), otherwise by first letter with the 'yoo' words (use-, uni-, eu-) taking 'a'."""
    m = re.match(r"[A-Za-z0-9&+#]+", following)
    word = m.group(0) if m else ""
    if not word:
        return "a"
    acronym = _ACRONYM.match(word)
    if acronym and (len(word) == 1 or not word[1].islower()):
        return "an" if word[0] in _AN_ACRONYM_LETTERS else "a"
    if _YOO_WORD.match(word):           # 'yoo' words (use-, uni-, eu-) take 'a' before the vowel rule
        return "a"
    return "an" if word[0].lower() in "aeiou" else "a"


def _strip_unsupported_seniority(persona, resume) -> None:
    """Drop 'Senior'/'Sr.' and 'Lead'/'Principal'/'Staff' from the headline and summary when no real title of
    the persona carries that word. Deleting an unsupported adjective keeps the text truthful, so the model's
    habit never fails the gate (the gate's _SENIORITY_WORDS check is the source of these words)."""
    if not isinstance(persona, PersonaIn):
        return
    titles = " ".join([persona.headline or "", *(e.title for e in persona.experiences)]).lower()
    claims = [] if re.search(r"\b(?:senior|sr)\b", titles) else [_SENIOR_CLAIM]
    claims += [pat for word, pat in _RANK_CLAIMS.items() if not re.search(rf"\b{word}\b", titles)]
    if not claims:
        return

    def drop_claim(pat, text):
        def drop(m):
            article = m.group(1)
            if not article:
                return ""
            word = _article_for(text[m.end():])
            return (word.capitalize() if article[0].isupper() else word) + " "
        return pat.sub(drop, text)

    def fix(text):
        if not text or not any(pat.search(text) for pat in claims):
            return text
        out = text
        for pat in claims:
            out = drop_claim(pat, out)
        out = re.sub(r"[ \t]{2,}", " ", out)
        out = re.sub(r"[ \t]+([.,;:!?])", r"\1", out).strip()
        out = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
        return out

    resume.headline, resume.summary = fix(resume.headline), fix(resume.summary)


# Skill lists: items split on , ; | / middle-dot and 'and'/'&' (never inside parentheses, and never inside a
# known slash token such as CI/CD).
_LIST_SEP = re.compile(r"\s*[,;|·/]\s*|\s+(?:and|&)\s+", re.I)
_LIST_LABEL = re.compile(r"^(\s*[^,;|·:()]{1,40}:\s*)(.*)$")
_LIST_ITEM_WORDS = 3   # longer 'items' mean the line is prose, which is left to the gate
_SLASH_TOKENS = re.compile(r"\b(?:ci/cd|tcp/ip|udp/ip|a/b|i/o|ui/ux|pl/sql|ai/ml|ml/ai|and/or)\b", re.I)
_PAREN_ITEM = re.compile(r"^([^()]*?)\s*\(([^()]*)\)\s*([^()]*)$")
_CORE_STACK = re.compile(r"core stack:", re.I)
_QUALIFIER_ONLY = re.compile(
    r"^(?:[\d%+.\s-]|years?|yrs?|months?|expert|advanced|intermediate|basic|beginner|proficient|strong|"
    r"fluent|experienced|familiar|extensive|of|experience)+$", re.I)


def _mask_parens(text: str) -> str:
    depth, out = 0, []
    for ch in text:
        depth += ch == "("
        out.append("x" if depth else ch)
        depth = max(0, depth - (ch == ")"))
    return _SLASH_TOKENS.sub(lambda m: "x" * len(m.group(0)), "".join(out))


def _split_list(text: str) -> tuple[list[str], list[str], bool]:
    """(items, separators, is_prose). separators[k] sits before items[k + 1]; a line with an 'item' of more than
    _LIST_ITEM_WORDS words (parenthetical content not counted) is prose."""
    items, seps, pos = [], [], 0
    for m in _LIST_SEP.finditer(_mask_parens(text)):
        items.append(text[pos:m.start()].strip())
        seps.append(m.group(0))
        pos = m.end()
    items.append(text[pos:].strip())
    prose = any(len(re.sub(r"\([^)]*\)", "()", i).split()) > _LIST_ITEM_WORDS for i in items)
    return items, seps, prose


def _filter_skill_list(text: str, fix_item) -> str | None:
    """Clean a separator-delimited list. `fix_item(item)` returns the item unchanged, a rewritten item, or None to
    drop it. Returns the text unchanged when nothing changes or it is not list-like, None when every item goes,
    else the list with the kept items and their original separators."""
    items, seps, prose = _split_list(text)
    if prose:
        return text
    fixed = {k: fix_item(i) for k, i in enumerate(items) if i}
    if all(v == items[k] for k, v in fixed.items()):
        return text
    keep = [k for k, v in fixed.items() if v is not None]
    if not keep:
        return None
    return fixed[keep[0]] + "".join(seps[k - 1] + fixed[k] for k in keep[1:])


def _strip_unsupported_skills(persona, resume, lacks: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Remove skill items the persona does not evidence from the Skills section and every 'Core stack:' line,
    using the same predicate as the gate (_unsupported_skills). An item goes whole, except 'Word (a, b)', where
    the inner list is filtered and the outer word stays when it is supported or neutral (the parentheses go when
    the inner list empties). A 'Label:' prefix stays unless the bullet ends up empty or the label itself is
    flagged, in which case the label goes and the kept items stay as a bare list. Experience/Projects text is
    never touched: removing words there could change its meaning, so the gate still reports it. `lacks` adds the
    JD keywords the persona lacks to the predicate. Returns the removed items."""
    if not isinstance(persona, PersonaIn):
        return []
    have, plain, removed = persona_keywords(persona), persona_plain_text(persona), []

    def flagged(text: str) -> bool:
        return bool(text.strip()) and bool(_unsupported_skills(text, have, plain, lacks))

    def fix_item(item: str) -> str | None:
        m = _PAREN_ITEM.match(item)
        if not m:
            if flagged(item):
                removed.append(item)
                return None
            return item
        outer, inner, trail = m.group(1).strip(), m.group(2), m.group(3).strip()
        if flagged(f"{outer} {trail}"):
            removed.append(item)
            return None
        kept = _filter_skill_list(inner, fix_item)
        if kept == inner:
            if flagged(inner):          # prose inside the parentheses: drop the item as before
                removed.append(item)
                return None
            return item
        if kept is None:
            return f"{outer} {trail}".strip() or None
        return item[:m.start(2)] + kept + item[m.end(2):]

    def fix_qualified(item: str) -> str | None:
        # inline 'Skill: qualifier' item: a flagged one goes whole, so its qualifier never outlives the skill
        if ":" in item and flagged(item):
            removed.append(item)
            return None
        return fix_item(item)

    def all_skills(kept: str) -> bool:
        # kept values of a flagged label must be bare skills; anything else (years, 'expert', '40%') described it
        items = [i for i in _split_list(kept)[0] if i]
        return bool(items) and all(skill_terms(i) and not i[0].isdigit() and not _QUALIFIER_ONLY.match(i)
                                   for i in items)

    def line(text: str) -> str | None:
        m = _LIST_LABEL.match(text)
        label, rest = (m.group(1), m.group(2)) if m else ("", text)
        label_flagged = bool(m) and flagged(label.rstrip(": \t")) and not _split_list(rest)[2]
        if label_flagged:
            items, _, prose = _split_list(text)
            if not prose and sum(":" in i for i in items) >= 2:      # 'Kafka: 8 years, Python: 3 years'
                kept = _filter_skill_list(text, fix_qualified)
                return None if kept is None else kept.strip() or None
        kept = _filter_skill_list(rest, fix_item)
        if label_flagged:
            removed.append(label.strip(": \t"))
            if kept is None or not all_skills(kept):
                return None
            return kept.strip() or None
        return None if kept is None else (text if kept == rest else label + kept)

    for block in resume.blocks:
        if (block.heading or "").strip().lower() != "skills":
            continue
        block.bullets = [new for b in block.bullets if (new := line(b)) is not None]
        if block.body:
            block.body = "\n".join(new for b in block.body.split("\n") if (new := line(b)) is not None) or None

    # Every 'Core stack:' line in the summary, last to first so earlier offsets stay valid.
    summary = resume.summary or ""
    for hit in reversed(list(_CORE_STACK.finditer(summary))):
        at, start = hit.start(), hit.end()
        rest = summary[start:]
        end = _CORE_END.search(rest)
        stop = end.start() if end else len(rest)
        in_paren = summary[:at].count("(") > summary[:at].count(")")
        close = rest.find(")") if in_paren else -1
        if 0 <= close < stop:        # a hit inside '(' ends at its ')', not at the sentence end
            stop = close
        seg = rest[:stop]
        kept = _filter_skill_list(seg.strip(), fix_item)
        if kept is None:
            head, tail = summary[:at], rest[stop + (1 if stop < len(rest) and rest[stop] in ".!?" else 0):]
            if stop == close and head.rstrip().endswith("("):     # the whole '(core stack: ...)' goes
                head, tail = head.rstrip()[:-1].rstrip(), tail[1:] if tail.startswith(")") else tail
                tail = tail if tail[:1] in ".,;:!?" else " " + tail.lstrip()
            summary = re.sub(r"[ 	]{2,}", " ", head + tail.lstrip(" 	") if stop != close else head + tail).strip()
        elif kept != seg.strip():
            summary = summary[:start] + seg[:len(seg) - len(seg.lstrip())] + kept + rest[len(seg):]
    if resume.summary:
        resume.summary = summary
    return removed


# A sentence ends at . ! ? plus whitespace, except after an abbreviation (e.g. i.e. vs. etc. Mr. Dr. Inc. Ltd.).
_COVER_ABBREV = ("e.g.", "i.e.", "vs.", "etc.", "Mr.", "Mrs.", "Ms.", "Dr.", "Inc.", "Ltd.")
_COVER_SPLIT = re.compile(
    r"((?<=[.!?])" + "".join(rf"(?<!\b{re.escape(a)})" for a in _COVER_ABBREV) + r"\s+|\n\s*\n)", re.IGNORECASE)
_COVER_SALUTATION = re.compile(r"([^\n]*,)([^\S\n]*\n)(?![^\S\n]*\n)")      # first line ending ',' + ONE newline


def _split_cover(text: str) -> tuple[list[str], list[str]]:
    """(units, seps): seps[k] sits between units[k] and units[k + 1]. A comma-ended first line is its own unit."""
    units: list[str] = []
    seps: list[str] = []
    sal = _COVER_SALUTATION.match(text)
    if sal:
        units, seps, text = [sal.group(1)], [sal.group(2)], text[sal.end():]
    parts = _COVER_SPLIT.split(text)
    return units + parts[0::2], seps + parts[1::2]


def _ends_cleanly(unit: str, sep_after: str) -> bool:
    """Terminal punctuation (closing quotes/brackets allowed), or a comma line that a newline follows (salutation)."""
    tail = unit.rstrip().rstrip(")]\"'\u201d\u2019").rstrip()[-1:]
    return tail in (".", "!", "?") or (tail == "," and "\n" in sep_after)


def _drop_flagged_sentences(text: str, flagged) -> tuple[str, list[str]]:
    """Drop every sentence of `text` for which `flagged(sentence)` is true. Whole sentences only, never rewritten;
    the salutation and paragraph breaks are units of their own and the separators around kept text stay. Text
    that would be left with fewer than 2 sentences, or with a fragment, is returned unchanged so the gate reports
    it. Returns (new_text, dropped_sentences)."""
    sentences, seps = _split_cover(text)   # seps[k] sits before sentences[k + 1]
    drop = [k for k, sent in enumerate(sentences) if sent.strip() and flagged(sent)]
    kept = [k for k in range(len(sentences)) if k not in drop and sentences[k].strip()]
    if not drop or len(kept) < 2:
        return text, []
    for k in drop:                     # a drop that would leave a fragment: keep the text so the gate reports it
        before = max((j for j in kept if j < k), default=None)
        after = min((j for j in kept if j > k), default=None)
        if before is not None and not _ends_cleanly(sentences[before], seps[before]):
            return text, []
        if after is not None and sentences[after].lstrip()[:1].islower():
            return text, []
    out = sentences[kept[0]]
    for prev, k in zip(kept, kept[1:]):
        gap = seps[prev:k]                     # the separators across the dropped units
        # a paragraph break anywhere in the gap survives (the dropped sentence may end its paragraph)
        out += next((g for g in gap if "\n" in g), gap[0]) + sentences[k]
    return out, [sentences[k].strip() for k in drop]


def _strip_unsupported_cover_sentences(persona, artifact: TailorOutput,
                                       lacks: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Drop every cover-letter sentence that _unsupported_skills flags (the gate's own predicate, `lacks`
    included) via _drop_flagged_sentences. Returns the dropped sentences."""
    if not isinstance(persona, PersonaIn) or not artifact.cover_letter:
        return []
    have, plain = persona_keywords(persona), persona_plain_text(persona)
    artifact.cover_letter, dropped = _drop_flagged_sentences(
        artifact.cover_letter, lambda sent: bool(_unsupported_skills(sent, have, plain, lacks)))
    return dropped


# A comma/'and' list inside one sentence: ', ', ', and ', ' and ' (a trailing . ! ? stays out of the items).
_PROSE_LIST_SEP = re.compile(r"\s*,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+", re.I)
_PROSE_TAIL = re.compile(r"[.!?]+\s*$")
_ITEM_PREPOSITION = re.compile(r"\b(?:with|in|for|on|of|using|by|at|to|via|from)\b", re.I)
# A list item after the first never opens with a preposition/conjunction/relative word, or with a verb: that is a
# new clause, not a noun-list member.
_ITEM_CLAUSE_START = re.compile(
    r"^(?:(?:with|plus|while|including|for|to|in|on|of|across|using|by|at|via|from|as|but|or|then|which|that|who|"
    r"where|when|whereas|after|before|so|yet|like|such|within|without|through|over|under|into|during|"
    r"built|led|ran|wrote|made|drove|grew)\b|\w{3,}ed\b|\w+ing\s)", re.I)
# The first 'item' is the lead-in plus the first member ('Experienced in agent systems'); a clean noun-list tail has a
# lead-in word before the list. 'Built agents, Kafka and Python' is a verb phrase and is not one.
_LEAD_IN = re.compile(r"\b(?:in|of|with|including|across|using|on|for|like|as|spanning|around|from|via|through)\b", re.I)


def _drop_list_items(sentence: str, flagged) -> tuple[str, list[str]]:
    """Remove flagged skill items from a comma/'and' list that forms the tail of `sentence` and rejoin the rest
    grammatically ('a, b, and c' -> 'a and c'). Only a short, non-leading item without a preposition counts as a
    list item, and only a clean noun-list tail is touched: the sentence is returned unchanged (for the sentence
    drop or the gate to decide) when it has parentheses or a semicolon, when the lead-in has no preposition, or
    when any later item is longer than _LIST_ITEM_WORDS, opens with a preposition/conjunction or is a verb phrase.
    Returns (new_sentence, removed_items)."""
    tail = _PROSE_TAIL.search(sentence)
    body, end = (sentence[:tail.start()], tail.group(0)) if tail else (sentence, "")
    # A thousands comma ('10,000 users') is not a list separator: splitting there would rewrite the figure.
    if re.search(r"[();]|\d,\d", body):
        return sentence, []
    items, last, oxford = [], 0, False
    for m in _PROSE_LIST_SEP.finditer(body):
        items.append(body[last:m.start()])
        # The serial comma follows the list's final separator ('a, b and c, and d' -> 'a, c, and d').
        oxford = bool(re.fullmatch(r"\s*,\s*(?:and|&)\s+", m.group(0), re.I))
        last = m.end()
    items.append(body[last:])
    if len(items) < 2 or not _LEAD_IN.search(items[0]):
        return sentence, []
    if any(len(i.split()) > _LIST_ITEM_WORDS or _ITEM_CLAUSE_START.match(i.strip()) for i in items[1:]):
        return sentence, []
    drop = [k for k, item in enumerate(items) if k > 0 and item.strip() and flagged(item)
            and not _ITEM_PREPOSITION.search(item)]
    if not drop:
        return sentence, []
    kept = [item.strip() for k, item in enumerate(items) if k not in drop]
    if len(kept) == 1:
        joined = kept[0]
    elif len(kept) == 2:
        joined = f"{kept[0]} and {kept[1]}"
    else:
        joined = ", ".join(kept[:-1]) + (", and " if oxford else " and ") + kept[-1]
    return joined + end, [items[k].strip() for k in drop]


def _strip_unsupported_summary(persona, resume) -> list[str]:
    """Strip unsupported skill claims from the summary prose, by the gate's own predicate (_unsupported_skills, no
    `lacks`: prose-exempt words are not claims there either). A flagged item of a clean noun-list tail goes alone
    and the list is re-joined ('in agent systems, observability, and RAG' -> 'in agent systems and RAG'); any
    other flagged sentence goes whole (_drop_flagged_sentences, so a summary left with fewer than 2 sentences is
    kept for the gate to report). The headline is never touched: it has to be the persona's real headline, which
    the gate (check d2) and the retry enforce. Returns the removed items and sentences."""
    if not isinstance(persona, PersonaIn):
        return []
    have, plain, removed = persona_keywords(persona), persona_plain_text(persona), []

    def flagged(text: str) -> bool:
        return bool(text.strip()) and bool(_unsupported_skills(text, have, plain))

    if resume.summary and flagged(resume.summary):
        units, seps = _split_cover(resume.summary)
        fixed = []
        for unit in units:
            new, items = _drop_list_items(unit, flagged) if flagged(unit) else (unit, [])
            fixed.append(new)
            removed += items
        text = fixed[0] + "".join(sep + unit for sep, unit in zip(seps, fixed[1:]))
        resume.summary, dropped = _drop_flagged_sentences(text, flagged)
        removed += dropped
    return removed


def _strip_unsupported_bullets(persona, resume) -> list[str]:
    """Drop Experience/Projects/etc. bullets and body lines that carry an unsupported skill claim (the gate's
    predicate; the gate scans `block.body` too), only when the block keeps at least 2 non-blank lines; the Skills
    block is _strip_unsupported_skills' job. A line is never rewritten. Returns the dropped lines."""
    if not isinstance(persona, PersonaIn):
        return []
    have, plain, removed = persona_keywords(persona), persona_plain_text(persona), []

    def bad(text: str) -> bool:
        return bool(text.strip()) and bool(_unsupported_skills(text, have, plain))

    for block in resume.blocks:
        if (block.heading or "").strip().lower() == "skills":
            continue
        body_lines = block.body.split("\n") if block.body else []
        flagged_lines = [b for b in [*block.bullets, *body_lines] if bad(b)]
        total = sum(1 for b in [*block.bullets, *body_lines] if b.strip())
        if flagged_lines and total - len(flagged_lines) >= 2:
            block.bullets = [b for b in block.bullets if not bad(b)]
            if block.body:
                block.body = "\n".join(b for b in body_lines if not bad(b)).strip() or None
            removed += flagged_lines
    return removed


async def tailor_with_critic(
    *,
    user_id: str,
    job_id: str,
    submit_after_pass: bool = False,
    reviewer_notes: list[str] | None = None,
) -> TailoredArtifact:
    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        raise ValueError("job not found")

    persona = PersonaRepo(user_id).fetch()

    from hunt.cockpit.bus import event_bus
    await event_bus.emit(user_id=user_id, kind="tailor_started", agent="tailor",
                          summary=f"Tailoring resume for {job.title} @ {job.company}",
                          payload={"job_id": job_id})

    revision_notes: list[str] = []
    artifact: TailorOutput | None = None
    verdict = None
    jd_profile = analyze_jd(job.title, job.description or "")
    have = persona_keywords(persona)
    wanted = [k for k in jd_profile.top_keywords if k in have]
    lacks = _lacked_keywords(persona, jd_profile.top_keywords, None)
    coverage, missing = 1.0, []
    failures: list[str] = []
    prev_failures: list[str] | None = None
    stalled = False

    for attempt in range(MAX_REVISIONS + 1):
        artifact = await tailor_for_job(
            persona=persona,
            jd_title=job.title,
            jd_company=job.company,
            jd_description=job.description,
            revision_notes=[*(reviewer_notes or []), *revision_notes] or None,
            jd_profile=jd_profile,
        )
        _normalize_separators(artifact.resume)
        _strip_unsupported_seniority(persona, artifact.resume)
        _fold_core_stack_block(artifact.resume)
        stripped_skills = _strip_unsupported_skills(persona, artifact.resume, lacks)
        if stripped_skills:
            log.info("tailor_unsupported_skills_stripped", user_id=user_id, job_id=job_id, attempt=attempt,
                     removed=stripped_skills)
        stripped_cover = _strip_unsupported_cover_sentences(persona, artifact, lacks)
        if stripped_cover:
            log.info("tailor_unsupported_cover_sentences_stripped", user_id=user_id, job_id=job_id, attempt=attempt,
                     removed=stripped_cover)
        stripped_summary = _strip_unsupported_summary(persona, artifact.resume)
        if stripped_summary:
            log.info("tailor_unsupported_summary_stripped", user_id=user_id, job_id=job_id, attempt=attempt,
                     removed=stripped_summary)
        stripped_bullets = _strip_unsupported_bullets(persona, artifact.resume)
        if stripped_bullets:
            log.info("tailor_unsupported_bullets_stripped", user_id=user_id, job_id=job_id, attempt=attempt,
                     removed=stripped_bullets)
        # Deterministic ATS gate before the critic: cheap, and no LLM call is spent on a resume
        # that already fails the keyword check while a retry is still available.
        failures = _validate_artifact(persona, artifact, company=job.company, jd_description=job.description,
                                      jd_keywords=jd_profile.top_keywords)
        coverage, missing = _keyword_coverage(wanted, artifact)
        # The same gate failures twice in a row: another tailor call would only repeat them, so go to the critic.
        stalled = bool(failures) and failures == prev_failures
        prev_failures = failures
        if (failures or coverage < KEYWORD_COVERAGE_MIN) and attempt < MAX_REVISIONS and not stalled:
            log.info("tailor_keyword_gate", user_id=user_id, job_id=job_id, attempt=attempt,
                     coverage=coverage, missing=missing, failures=failures)
            revision_notes = []
            if failures:
                revision_notes.append(_remove_note(failures))
            if coverage < KEYWORD_COVERAGE_MIN:
                revision_notes.append(_coverage_note(coverage, missing))
            continue
        verdict = await critique(
            artifact=artifact,
            jd_title=job.title,
            jd_description=job.description,
            jd_profile=jd_profile,
            persona=persona,
        )
        warnings = _evidence_warnings(artifact)
        if warnings:
            verdict.issues = [*verdict.issues, *warnings]
        log.info("tailor_critic_attempt", user_id=user_id, job_id=job_id, attempt=attempt, verdict=verdict.verdict, score=verdict.score)
        await event_bus.emit(
            user_id=user_id, kind="critic_verdict", agent="critic",
            summary=f"Critic: {verdict.verdict} ({verdict.score:.2f}) for {job.company}",
            severity="block" if verdict.verdict == "block" else ("warn" if verdict.verdict == "revise" else "info"),
            payload={"job_id": job_id, "verdict": verdict.verdict, "score": verdict.score, "issues": verdict.issues, "attempt": attempt},
        )

        if verdict.verdict in {"pass", "block"} or stalled:
            break
        revision_notes = verdict.issues

    assert artifact is not None and verdict is not None
    if failures:
        # Never let a packet with unsupported claims pass: the submit gate needs verdict "pass" + score.
        verdict.issues = [*verdict.issues, *(f"Fabrication gate: {f}" for f in failures)]
        if verdict.verdict == "pass":
            verdict.verdict = "revise"
        verdict.score = min(verdict.score, SUBMIT_GATE_SCORE - 0.01)
    if coverage < KEYWORD_COVERAGE_MIN:
        # Out of retries: keep the packet but surface the gap to the reviewer.
        verdict.issues = [*verdict.issues, _coverage_note(coverage, missing)]

    # Keep prior packets: approved reviews refer to their exact artifact ID.
    doc = TailoredArtifact(
        user_id=user_id,
        job_id=job_id,
        resume=artifact.resume,
        cover_letter=artifact.cover_letter,
        critic_verdict=verdict,
        revision_count=attempt,
        jd_profile=jd_profile,
        keyword_coverage=coverage,
        missing_keywords=missing,
        validation_issues=failures,
    )
    await doc.insert()
    await event_bus.emit(
        user_id=user_id, kind="tailor_completed", agent="tailor",
        summary=f"Tailor done · {verdict.verdict}",
        payload={"job_id": job_id, "revisions": doc.revision_count},
    )

    if (
        submit_after_pass
        and verdict.verdict == "pass"
        and verdict.score >= SUBMIT_GATE_SCORE
        # flags_for_human: level/seniority flags block auto-submit only while LEVEL_GATE_ENABLED is on
        # (Umesh 2026-11-06: level ranks, it never filters); fabrication/claim-style flags always block
        and blocking_human_flag(verdict.flags_for_human, _level_gate_enabled()) is None
    ):
        # Lazy import to avoid circular: submit.orchestrator imports apply.orchestrator
        from hunt.submit.orchestrator import attempt_single

        await attempt_single(
            user_id=user_id, job_id=job_id, artifact_id=str(doc.id)
        )

    return doc
