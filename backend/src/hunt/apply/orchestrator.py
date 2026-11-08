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
_ORG_SUFFIX = r"(?:Inc|Ltd|LLC|Pvt|Corp|Corporation|Limited|GmbH|University|Institute|College)"
_ORG_SUFFIXED = re.compile(r"\b((?:[A-Z][\w&.-]*\s+){0,3}" + _ORG_SUFFIX + r")\b")
_ORG_AT = re.compile(r"(?:\bat|@)\s+([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*){0,3})")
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


def _validate_artifact(persona, artifact: TailorOutput, company: str | None = None,
                       jd_description: str | None = None) -> list[str]:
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
    unsupported = sorted((skill_terms(text) - persona_keywords(persona)) - GATE_EXEMPT_TERMS)
    failures += [f"skill '{t}' is not in the persona" for t in unsupported]
    plain = persona_plain_text(persona)
    for label, pat in _CONTEXT_CHECKS:
        if pat.search(text) and not pat.search(plain):
            failures.append(f"skill '{label}' is not in the persona")

    # b. employers / institutions that are not the persona's (or the target company)
    orgs = [o.lower() for o in (
        [e.company for e in persona.experiences] + [e.institution for e in persona.educations]
        + [p.name for p in persona.projects] + [c.issuer or "" for c in persona.certifications]) if o]
    comp = (company or "").lower()
    seen: set[str] = set()
    for zone, ztext in (("resume", resume_text), ("cover", cover_text)):
        for pat in (_ORG_SUFFIXED, _ORG_AT):
            for m in pat.finditer(ztext):
                shown = m.group(1).strip(" .,-")
                cand = shown.lower()
                if not cand or cand in seen:
                    continue
                if pat is _ORG_AT and cand.split()[0] in _ORG_AT_STOP:
                    continue
                seen.add(cand)
                if cand in ptext or any(o in cand for o in orgs) or (comp and (comp in cand or cand in comp)):
                    continue
                if zone == "cover" and cand in jd:      # the cover letter may name what the JD itself names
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


def _strip_unsupported_seniority(persona, resume) -> None:
    """Drop 'Senior'/'Sr.' from the headline and summary when no real title of the persona carries it.
    Deleting an unsupported adjective keeps the text truthful, so the model's habit never fails the gate."""
    if not isinstance(persona, PersonaIn):
        return
    titles = " ".join([persona.headline or "", *(e.title for e in persona.experiences)]).lower()
    if re.search(r"\b(?:senior|sr)\b", titles):
        return

    def fix(text):
        if not text or not _SENIOR_CLAIM.search(text):
            return text

        def drop(m):
            article = m.group(1)
            if not article:
                return ""
            nxt = text[m.end():m.end() + 1]
            word = ("an" if nxt.lower() in "aeiou" and nxt else "a")
            return (word.capitalize() if article[0].isupper() else word) + " "

        out = _SENIOR_CLAIM.sub(drop, text)
        out = re.sub(r"[ \t]{2,}", " ", out)
        out = re.sub(r"[ \t]+([.,;:!?])", r"\1", out).strip()
        out = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
        return out

    resume.headline, resume.summary = fix(resume.headline), fix(resume.summary)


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
    coverage, missing = 1.0, []
    failures: list[str] = []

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
        # Deterministic ATS gate before the critic: cheap, and no LLM call is spent on a resume
        # that already fails the keyword check while a retry is still available.
        failures = _validate_artifact(persona, artifact, company=job.company, jd_description=job.description)
        coverage, missing = _keyword_coverage(wanted, artifact)
        if (failures or coverage < KEYWORD_COVERAGE_MIN) and attempt < MAX_REVISIONS:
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

        if verdict.verdict in {"pass", "block"}:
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
        and not verdict.flags_for_human   # anything flagged for a person is never auto-submitted
    ):
        # Lazy import to avoid circular: submit.orchestrator imports apply.orchestrator
        from hunt.submit.orchestrator import attempt_single

        await attempt_single(
            user_id=user_id, job_id=job_id, artifact_id=str(doc.id)
        )

    return doc
