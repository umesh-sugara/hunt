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
    """Link only uniquely evidenced jobs; ambiguous replies stay unlinked."""
    if classification.classification in {"unrelated", "spam"}:
        return None
    text = " ".join([subject, body]).lower()
    haystack_tokens = _tokens(" ".join([from_addr, subject, body]))
    generic = {"inc", "incorporated", "corp", "corporation", "company", "co",
               "ltd", "limited", "llc", "pbc", "group", "plc", "private", "pvt"}
    company_matches = set()
    explicit_matches = set()
    for job in candidate_jobs:
        company_tokens = _tokens(job["company"]) - generic
        if company_tokens and any(len(t) >= 4 for t in company_tokens) and company_tokens <= haystack_tokens:
            company_matches.add(job["id"])
        external_id = str(job.get("external_id") or "").lower()
        if len(external_id) >= 4 and re.search(
            r"\b(?:job|requisition|req|posting)(?:\s*(?:id|number|no\.?))?\s*[:#-]?\s*"
            + re.escape(external_id) + r"(?![a-z0-9_-])", text
        ):
            explicit_matches.add(job["id"])
        url = str(job.get("url") or "").lower()
        if url and re.search(re.escape(url) + r"(?=$|[\s<>\"'])", text):
            explicit_matches.add(job["id"])
    if explicit_matches:
        if len(explicit_matches) != 1:
            return None
        chosen = next(iter(explicit_matches))
        if company_matches and chosen not in company_matches:
            return None
        return chosen
    if classification.classification == 'application_receipt':
        return None  # Receipt identity requires explicit posting evidence, not company alone.
    return next(iter(company_matches)) if len(company_matches) == 1 else None
