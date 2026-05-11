"""Indeed Easy Apply submitter.

Flow on in.indeed.com:
  1. Open viewjob URL → "Easy Apply" inside an iframe
  2. Resume upload page → choose existing or upload
  3. Screening Q wizard (multi-page)
  4. Review → Submit
  5. Confirmation page renders 'Application submitted' h1

Selectors marked TODO(SP-12-DOM) need live verification.

NOTE: Indeed's apply flow runs inside an iframe. The actual platform code may
need a `frame_locator(...)` wrapper around `page` before invoking the shared
flow. For now we proceed with a simplified single-frame assumption — wrap
during real-DOM tuning.
"""
from __future__ import annotations

from hunt.submit.platforms._shared import Selectors, T1EasyApplyFlow


class IndeedSubmitter(T1EasyApplyFlow):
    platform_name = "indeed"

    selectors = Selectors(
        # TODO(SP-12-DOM): verify against real Indeed DOM; wrap in frame_locator
        apply_button="button[data-tn-element='apply-button-easy-apply'], #indeedApplyButton",
        resume_upload_input="input[type='file'][name='resume']",
        screening_question_text="div[data-testid='question-label'], legend.ia-Questions-label",
        screening_answer_input="textarea[data-testid='question-answer'], input[data-testid='question-answer']",
        next_button="button[data-testid='continue-button']",
        submit_button="button[data-testid='submit-application-button']",
        confirmation_success="h1[data-testid='post-apply-success'], h1.post-apply-confirmation",
        confirmation_failure="div[role='alert'].post-apply-error",
        captcha_marker="iframe[src*='hcaptcha'], iframe[src*='recaptcha']",
    )
