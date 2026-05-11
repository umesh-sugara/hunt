"""Wellfound 1-click apply submitter.

Flow on wellfound.com:
  1. Open job URL
  2. Click 'Apply' button → modal opens
  3. Cover-letter textarea is pre-filled if profile has one — replace with our
     tailored cover letter
  4. Click 'Send' → toast confirmation

The simplest of the T1 platforms — single page, no multi-step wizard.

Selectors marked TODO(SP-12-DOM) need live verification.
"""
from __future__ import annotations

from hunt.submit.platforms._shared import Selectors, T1EasyApplyFlow


class WellfoundSubmitter(T1EasyApplyFlow):
    platform_name = "wellfound"

    selectors = Selectors(
        # TODO(SP-12-DOM): verify against real Wellfound DOM
        apply_button="button[data-test='apply-button'], button.apply-cta",
        resume_upload_input="input[type='file'][name='resume']",
        screening_question_text="div.application-question-label",
        screening_answer_input="textarea.application-answer-input",
        next_button=None,
        submit_button="button[data-test='submit-application'], button.send-application",
        confirmation_success="div[data-test='application-sent'], div.application-confirmed",
        confirmation_failure="div.application-error",
        captcha_marker=None,
    )
