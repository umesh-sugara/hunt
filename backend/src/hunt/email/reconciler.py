from __future__ import annotations

import re

from hunt.email.classifier import MailClassification


_COMPANY_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(s: str) -> set[str]:
    return set(_COMPANY_TOKEN_RE.findall(s.lower()))


def match_job_for_email(
    *,
    from_addr: str,
    subject: str,
    body: str,
    candidate_jobs: list[dict],
    classification: MailClassification,
) -> str | None:
    """Return the best-matching Job id for the given email, or None.

    Strategy:
    1. If interview_invite → prefer the company name extracted by the classifier.
    2. Otherwise → look for any candidate company name appearing in from_addr / subject / body.
    3. Skip 'unrelated' / 'spam'.
    """
    if classification.classification in {"unrelated", "spam"}:
        return None

    if classification.classification == "interview_invite" and classification.interview:
        target = classification.interview.company
        if target:
            target_tokens = _tokens(target)
            for j in candidate_jobs:
                if target_tokens & _tokens(j["company"]):
                    return j["id"]

    haystack = " ".join([from_addr, subject, body[:1000]]).lower()
    for j in candidate_jobs:
        toks = _tokens(j["company"])
        # Require at least one token >=4 chars to match (avoid false positives on common short words)
        meaningful = {t for t in toks if len(t) >= 4}
        if any(t in haystack for t in meaningful):
            return j["id"]
    return None
