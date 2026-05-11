"""Naukri Quick Apply submitter.

Flow on naukri.com:
  1. Open job URL → page shows "Apply" or "Easy Apply" button
  2. Click → if profile auto-fill enabled, single-page confirmation modal
  3. Sometimes a skill-confirmation modal appears (just click 'Save')
  4. Submit → green success toast appears

Selectors marked TODO(SP-12-DOM) need live verification.
"""
from __future__ import annotations

from hunt.submit.platforms._shared import Selectors, T1EasyApplyFlow


class NaukriSubmitter(T1EasyApplyFlow):
    platform_name = "naukri"

    selectors = Selectors(
        # TODO(SP-12-DOM): verify all selectors against real Naukri DOM
        apply_button="button.apply-button, button.styles_apply-button__uJI3A, a.apply-button",
        resume_upload_input=None,  # Naukri uses profile-saved resume by default
        screening_question_text="div.question-label, div.styles_label__question",
        screening_answer_input="textarea.question-input, input.question-input",
        next_button="button.continue-button",
        submit_button="button.submit-application, button.styles_submit",
        confirmation_success="div.success-toast, div.application-success-msg",
        confirmation_failure="div.error-toast, div.application-error",
        captcha_marker="iframe[src*='captcha'], div.captcha-wrapper",
    )
