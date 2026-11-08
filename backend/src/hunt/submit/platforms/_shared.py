"""Shared flow + selector struct for T1 Easy Apply platforms.

All 5 T1 platforms share roughly the same flow:
    navigate → click apply → upload resume → answer screening Qs → submit → confirm

The differences are per-platform selectors. Each platform module subclasses
`T1EasyApplyFlow` and overrides the `Selectors` dataclass.

Selectors marked with `# TODO(SP-12-DOM)` need verification against the live
DOM. Run `python scripts/refresh_cookies.py <platform>` first, then in a
Playwright inspector window confirm each selector resolves to the expected
element.
"""
from __future__ import annotations

import asyncio

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from hunt.apply.models import TailoredArtifact
from hunt.apply.pdf import resume_pdf_path
from hunt.config import get_settings
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.models import PersonaIn
from hunt.persona.repo import PersonaRepo
from hunt.submit.models import SubmitMode, SubmitStatus
from hunt.submit.platforms.base import (
    PlatformSubmitter,
    SubmitResult,
    fill_with_humanlike_typing,
    take_confirmation_screenshot,
)
from hunt.submit.playwright_session import human_delay
from hunt.submit.screening_qa import answer_questions

if TYPE_CHECKING:
    from playwright.async_api import Page


_HIGHLIGHT_SUBMIT_JS = """
(sel) => {
  const el = document.querySelector(sel);
  if (!el) return false;
  el.style.outline = '4px solid #ff4444';
  el.style.outlineOffset = '4px';
  el.style.boxShadow = '0 0 24px 4px rgba(255, 68, 68, 0.6)';
  el.scrollIntoView({behavior: 'smooth', block: 'center'});
  const banner = document.createElement('div');
  banner.id = '__hunt_form_fill_banner';
  banner.textContent = 'HUNT pre-filled this form. Review and click Submit yourself.';
  Object.assign(banner.style, {
    position: 'fixed', top: '0', left: '0', right: '0',
    background: '#ff4444', color: 'white', padding: '14px',
    fontSize: '16px', fontWeight: '600', textAlign: 'center',
    zIndex: '999999', fontFamily: 'system-ui, sans-serif', pointerEvents: 'none',
  });
  if (!document.getElementById('__hunt_form_fill_banner')) {
    document.body.appendChild(banner);
  }
  return true;
}
"""


def current_submit_mode() -> SubmitMode:
    raw = (get_settings().submit_mode or "form_fill_only").lower().strip()
    try:
        return SubmitMode(raw)
    except ValueError:
        log.warning("invalid_submit_mode", value=raw, fallback="form_fill_only")
        return SubmitMode.FORM_FILL_ONLY


@dataclass(frozen=True)
class Selectors:
    """Per-platform selector pack.

    All selectors are CSS selectors unless commented otherwise.
    """

    apply_button: str
    """Primary Apply / Easy Apply / Quick Apply button."""

    resume_upload_input: str | None
    """File-input for resume upload. None if platform pulls from saved profile."""

    screening_question_text: str | None
    """Selector matching the text of each screening question (for extraction)."""

    screening_answer_input: str | None
    """Selector for the text input/textarea associated with a screening Q."""

    next_button: str | None
    """Multi-step wizard 'Next' button. None for single-step flows."""

    submit_button: str
    """Final submit button (terminal step)."""

    confirmation_success: str
    """Selector that appears on successful submission."""

    confirmation_failure: str
    """Selector that appears on rejection/error (captcha, invalid form, etc)."""

    captcha_marker: str | None = None
    """If present, indicates a captcha challenge — return status=CAPTCHA."""


class T1EasyApplyFlow(PlatformSubmitter):
    """Shared flow. Subclasses override `selectors` and platform_name."""

    selectors: Selectors

    async def submit(
        self,
        *,
        user_id: str,
        job: Job,
        artifact: TailoredArtifact,
        page: "Page",
    ) -> SubmitResult:
        try:
            return await self._run(user_id=user_id, job=job, artifact=artifact, page=page)
        except TimeoutError as exc:
            return SubmitResult(
                status=SubmitStatus.FAILED,
                platform=self.platform_name,
                error=f"timeout: {exc}",
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("submit_unexpected_error", platform=self.platform_name, error=str(exc))
            return SubmitResult(
                status=SubmitStatus.FAILED,
                platform=self.platform_name,
                error=f"{type(exc).__name__}: {exc}",
            )

    async def _run(
        self,
        *,
        user_id: str,
        job: Job,
        artifact: TailoredArtifact,
        page: "Page",
    ) -> SubmitResult:
        sel = self.selectors

        # 1. Navigate to the job page
        await page.goto(job.url, wait_until="domcontentloaded", timeout=30000)
        await human_delay()

        # 2. Open the apply form
        await page.click(sel.apply_button)
        await human_delay()

        screening_answers: dict[str, str] = {}
        if sel.next_button:
            uploaded = False
            for step in range(12):
                if sel.captcha_marker and await page.query_selector(f":is({sel.captcha_marker}):visible") is not None:
                    return SubmitResult(status=SubmitStatus.CAPTCHA, platform=self.platform_name, error="captcha_detected")
                if sel.resume_upload_input and not uploaded:
                    upload = await page.query_selector(sel.resume_upload_input)
                    active_upload = upload is not None and await upload.evaluate("""el => {
                        if (el.disabled) return false;
                        for (let p=el.parentElement;p;p=p.parentElement) {
                            if (!p.getClientRects().length || getComputedStyle(p).visibility==='hidden') return false;
                        }
                        return true;
                    }""")
                    if active_upload:
                        resume_path = Path(artifact.pdf_path) if artifact.pdf_path else self._resume_path(user_id=user_id, job_id=str(job.id))
                        if not resume_path.is_file():
                            return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="tailored_resume_missing")
                        await page.set_input_files(sel.resume_upload_input, str(resume_path))
                        selected = await upload.evaluate("el => ({count:el.files.length,name:el.files[0]?.name})")
                        if selected.get("count") != 1 or selected.get("name") != resume_path.name:
                            return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="resume_selection_unverified")
                        uploaded = True
                        await human_delay()
                if sel.screening_question_text and sel.screening_answer_input:
                    questions = await self._extract_questions(page)
                    if questions:
                        persona = PersonaRepo(user_id).fetch()
                        answers = await answer_questions(persona=persona, resume=artifact.resume,
                            jd_title=job.title, jd_company=job.company, jd_description=job.description, questions=questions)
                        from hunt.submit.screening_qa import _CANNED_FALLBACK
                        if any(not answers.get(q) or answers[q] == _CANNED_FALLBACK for q in questions):
                            return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="screening_answer_requires_review")
                        answers = {q: answers[q] for q in questions}
                        await self._fill_answers(page, answers)
                        screening_answers.update(answers)
                valid = await page.evaluate("""() => [...document.querySelectorAll('input[required],select[required],textarea[required]')]
                    .filter(el => el.getClientRects().length && !el.disabled && el.type !== 'hidden')
                    .every(el => el.checkValidity())""")
                if not valid:
                    return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="required_fields_need_review")
                terminal = await page.query_selector(f":is({sel.submit_button}):visible")
                if terminal is not None:
                    if not await terminal.is_enabled():
                        return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="wizard_submit_disabled")
                    if sel.resume_upload_input and not uploaded:
                        return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="wizard_resume_upload_missing")
                    break
                navigation = await page.query_selector(f":is({sel.next_button}):visible")
                if navigation is None or not await navigation.is_enabled():
                    return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="wizard_navigation_missing")
                await navigation.click()
                await human_delay()
            else:
                return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="wizard_step_limit")
        else:
            # 3. Captcha check (early exit)
            if sel.captcha_marker:
                captcha = await page.query_selector(sel.captcha_marker)
                if captcha is not None:
                    screenshot = await take_confirmation_screenshot(
                        page, user_id=user_id, job_id=str(job.id), platform=self.platform_name
                    )
                    return SubmitResult(
                        status=SubmitStatus.CAPTCHA,
                        platform=self.platform_name,
                        confirmation_screenshot_path=str(screenshot),
                        error="captcha_detected",
                    )

            # 4. Upload resume if the form has a file input
            if sel.resume_upload_input:
                resume_path = (
                    Path(artifact.pdf_path)
                    if artifact.pdf_path
                    else self._resume_path(user_id=user_id, job_id=str(job.id))
                )
                if not resume_path.exists():
                    return SubmitResult(
                        status=SubmitStatus.FAILED,
                        platform=self.platform_name,
                        error=f"tailored_resume_missing: {resume_path}",
                    )
                await page.set_input_files(sel.resume_upload_input, str(resume_path))
                await human_delay()

            # 5. Answer screening questions if present
            screening_answers: dict[str, str] = {}
            if sel.screening_question_text and sel.screening_answer_input:
                questions = await self._extract_questions(page)
                if questions:
                    persona: PersonaIn = PersonaRepo(user_id).fetch()
                    screening_answers = await answer_questions(
                        persona=persona,
                        resume=artifact.resume,
                        jd_title=job.title,
                        jd_company=job.company,
                        jd_description=job.description,
                        questions=questions,
                    )
                    # answer_questions maps a question it could not answer to None: never type a blank or canned answer.
                    from hunt.submit.screening_qa import _CANNED_FALLBACK
                    if any(not screening_answers.get(q) or screening_answers[q] == _CANNED_FALLBACK for q in questions):
                        return SubmitResult(status=SubmitStatus.FAILED, platform=self.platform_name, error="screening_answer_requires_review")
                    screening_answers = {q: screening_answers[q] for q in questions}
                    await self._fill_answers(page, screening_answers)

        mode = current_submit_mode()

        if mode == SubmitMode.FORM_FILL_ONLY:
            # 6a. Form is filled. Highlight submit button + banner, then STOP.
            try:
                await page.evaluate(_HIGHLIGHT_SUBMIT_JS, sel.submit_button)
            except Exception as exc:  # noqa: BLE001
                # Highlight is cosmetic; never fail the run on it
                log.debug("highlight_failed", platform=self.platform_name, error=str(exc))

            seconds = get_settings().submit_handoff_seconds
            outcome = "disabled"
            if seconds > 0:
                from hunt.cockpit.bus import event_bus
                try:
                    await asyncio.wait_for(event_bus.emit(
                        user_id=user_id, kind="submit_ready", agent="submitter",
                        summary=f"Form ready for {job.company}; review and click Submit within {seconds}s",
                        payload={"job_id": str(job.id), "platform": self.platform_name,
                                 "form_url": page.url, "handoff_seconds": seconds},
                    ), timeout=2)
                except Exception:
                    log.warning("handoff_notification_failed", platform=self.platform_name)
                # Remain inside PlaywrightSession: only the human clicks Submit.
                outcome = await self._wait_for_outcome(page, timeout_ms=seconds * 1000)
            screenshot = await take_confirmation_screenshot(
                page, user_id=user_id, job_id=str(job.id), platform=self.platform_name
            )
            status = (SubmitStatus.SUBMITTED if outcome == "success" else
                      SubmitStatus.FAILED if outcome == "failure" else
                      SubmitStatus.READY_FOR_SUBMIT)
            return SubmitResult(
                status=status,
                platform=self.platform_name,
                confirmation_url=page.url,
                confirmation_screenshot_path=str(screenshot),
                screening_answers=screening_answers,
                error="handoff_timeout" if outcome == "timeout" else
                      "human_submission_failed" if outcome == "failure" else None,
            )

        # 6b. AUTO_SUBMIT mode — actually click submit (ToS-violating; opt-in only)
        await page.click(sel.submit_button)
        outcome = await self._wait_for_outcome(page)

        screenshot = await take_confirmation_screenshot(
            page, user_id=user_id, job_id=str(job.id), platform=self.platform_name
        )

        if outcome == "success":
            return SubmitResult(
                status=SubmitStatus.SUBMITTED,
                platform=self.platform_name,
                confirmation_url=page.url,
                confirmation_screenshot_path=str(screenshot),
                screening_answers=screening_answers,
            )
        return SubmitResult(
            status=SubmitStatus.FAILED,
            platform=self.platform_name,
            confirmation_screenshot_path=str(screenshot),
            error=f"confirmation_failure: {outcome}",
            screening_answers=screening_answers,
        )

    def _resume_path(self, *, user_id: str, job_id: str) -> Path:
        """Match SP-3's render_resume_pdf output path."""
        return resume_pdf_path(user_id, job_id)

    async def _extract_questions(self, page: "Page") -> list[str]:
        """Scrape screening-question text from the rendered form.

        Default implementation collects `inner_text` of every element matching
        `screening_question_text`. Subclasses can override for fancier forms.
        """
        sel = self.selectors
        assert sel.screening_question_text is not None
        elements = await page.query_selector_all(
            f":is({sel.screening_question_text}):visible" if sel.next_button else sel.screening_question_text
        )
        out: list[str] = []
        for el in elements:
            text = (await el.inner_text()).strip()
            if text and text not in out:
                out.append(text)
        return out

    async def _fill_answers(self, page: "Page", answers: dict[str, str]) -> None:
        """Fill each `<input>` paired with a screening question.

        Default assumes 1:1 ordering between question elements and input
        elements. Subclasses override if the platform pairs them differently
        (e.g. ARIA-labelledby).
        """
        sel = self.selectors
        assert sel.screening_answer_input is not None
        inputs = await page.query_selector_all(
            f":is({sel.screening_answer_input}):visible" if sel.next_button else sel.screening_answer_input
        )
        if sel.next_button:
            if len(inputs) != len(answers):
                raise ValueError("screening_field_mapping_requires_review")
            used: set[str] = set()
            for input_el in inputs:
                info = await input_el.evaluate(r"""el => ({
                    tag:el.tagName.toLowerCase(),type:el.type,
                    labels:[...(el.labels||[])].map(l=>l.innerText.trim()),
                    aria:el.getAttribute('aria-label'),
                    labelled:(el.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>document.getElementById(id)?.innerText?.trim()).filter(Boolean)
                })""")
                labels = set(info.get("labels", []) + info.get("labelled", []) + [info.get("aria")])
                matches = [q for q in answers if q in labels]
                if len(matches) != 1 or matches[0] in used:
                    raise ValueError("screening_field_mapping_requires_review")
                question = matches[0]
                answer = answers[question]
                used.add(question)
                if info["tag"] == "select":
                    await input_el.select_option(label=answer)
                    selected = await input_el.evaluate("el => el.selectedOptions[0]?.textContent.trim()")
                    if selected != answer:
                        raise ValueError("screening_selection_unverified")
                elif info["tag"] == "textarea" or (info["tag"] == "input" and info["type"] in ("text", "email", "number", "tel", "url", "search")):
                    await input_el.fill("")
                    await input_el.click()
                    await page.keyboard.type(answer, delay=50)
                else:
                    raise ValueError("screening_control_requires_review")
                await human_delay()
            return
        for input_el, (_, answer) in zip(inputs, answers.items()):
            await input_el.click()
            await page.keyboard.type(answer, delay=50)
            await human_delay()

    async def _wait_for_outcome(self, page: "Page", *, timeout_ms: int = 30000) -> str:
        """Race success selector vs failure selector. Default 30s timeout."""
        from playwright.async_api import TimeoutError as PWTimeout

        sel = self.selectors
        try:
            await page.wait_for_selector(
                f":is({sel.confirmation_success}, {sel.confirmation_failure}):visible",
                timeout=timeout_ms,
            )
        except PWTimeout:
            return "timeout"

        # Check which one resolved
        success_el = await page.query_selector(f":is({sel.confirmation_success}):visible")
        if success_el is not None and await success_el.is_visible():
            return "success"
        return "failure"


__all__ = [
    "T1EasyApplyFlow",
    "Selectors",
    "fill_with_humanlike_typing",
    "PlatformSubmitter",
    "SubmitResult",
]
