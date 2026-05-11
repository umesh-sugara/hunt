"""Foundit (ex-Monster India) Quick Apply submitter.

Flow on foundit.in:
  1. Open job URL → 'Apply Now' button
  2. If session expired → phone OTP prompt (treat as captcha — log + pause platform)
  3. Skill confirmation modal sometimes appears → click 'Apply'
  4. Submit → confirmation banner

Selectors marked TODO(SP-12-DOM) need live verification.
"""
from __future__ import annotations

from hunt.submit.platforms._shared import Selectors, T1EasyApplyFlow


class FounditSubmitter(T1EasyApplyFlow):
    platform_name = "foundit"

    selectors = Selectors(
        # TODO(SP-12-DOM): verify against real Foundit DOM
        apply_button="button.applyButton, button.apply-now-btn, button.styles_applyBtn",
        resume_upload_input=None,  # uses profile resume
        screening_question_text="div.jobQuestionLabel, label.application-question",
        screening_answer_input="textarea.jobAnswerInput, input.application-answer",
        next_button="button.nextStepBtn",
        submit_button="button.submitApplicationBtn, button.styles_submitApply",
        confirmation_success="div.applicationSuccess, div.success-msg",
        confirmation_failure="div.applicationError, div.error-msg",
        captcha_marker="div.otp-prompt, div.phone-verification, iframe[src*='captcha']",
    )
