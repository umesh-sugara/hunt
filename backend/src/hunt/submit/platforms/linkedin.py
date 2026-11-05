"""LinkedIn Easy Apply submitter.

The hardest T1 platform — LinkedIn rotates selectors frequently and ramps
up captcha challenges aggressively on volume.

Flow on linkedin.com:
  1. Open job URL (https://www.linkedin.com/jobs/view/<jobId>/)
  2. Click 'Easy Apply' button (visible only if employer enabled it)
  3. Multi-step modal:
     a. Contact info (usually pre-filled, click Next)
     b. Resume select (use profile-saved OR upload tailored .docx)
     c. Recruiter questions (1-5 short fields) — multi-page sometimes
     d. Review page
  4. Submit → 'Your application was sent' modal

Hard rule: if ANY page shows a captcha challenge, abort with status=CAPTCHA
and pause this platform 24h. Retry-with-stealth is NOT worth the ban risk.

Selectors marked TODO(SP-12-DOM) need live verification (LinkedIn ships
selector changes ~monthly).
"""
from __future__ import annotations

from hunt.submit.platforms._shared import Selectors, T1EasyApplyFlow


class LinkedInEasyApplySubmitter(T1EasyApplyFlow):
    platform_name = "linkedin_easy_apply"

    selectors = Selectors(
        # TODO(SP-12-DOM): verify against real LinkedIn DOM (refresh monthly)
        apply_button=(
            "button.jobs-apply-button:not(.artdeco-button--disabled), "
            "button[data-control-name='jobdetails_topcard_inapply']"
        ),
        resume_upload_input="input[type='file'][name='file']",
        screening_question_text=(
            "label.artdeco-text-input--label, "
            "label.jobs-easy-apply-form-element__label, "
            "fieldset legend"
        ),
        screening_answer_input=(
            "input.artdeco-text-input--input, "
            "textarea.jobs-easy-apply-form-element__textarea, "
            "select.artdeco-dropdown__select"
        ),
        next_button="button[aria-label='Review your application'], button[aria-label='Continue to next step'], button.artdeco-button--primary[data-easy-apply-next-button]",
        submit_button="button[aria-label='Submit application'], button.jobs-apply-button--submit",
        confirmation_success=(
            "h2.artdeco-modal__header:has-text('application was sent'), "
            "div.jobs-easy-apply-content--ok, "
            "div.jobs-post-apply-content"
        ),
        confirmation_failure="div.artdeco-inline-feedback--error, div.jobs-easy-apply-content--error",
        captcha_marker="iframe[src*='challenges'], iframe[src*='captcha'], div#captcha",
    )
