from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from hunt.llm.gemini import extract_json_fast


_PROMPT = """Classify a single inbox email related to a job application.

Return ONLY this JSON:
{{
  "classification": "interview_invite" | "rejection" | "offer" | "spam" | "unrelated",
  "confidence": float in [0, 1],
  "interview": {{
     "company": string,
     "role": string|null,
     "scheduled_at": ISO 8601 string|null,
     "format": "phone"|"video"|"onsite"|"unknown",
     "link": string|null
  }} | null
}}

Rules:
- "interview" is non-null ONLY when classification is "interview_invite".
- scheduled_at: extract date+time as ISO 8601 with timezone offset if mentioned. Use null if unclear.
- format: infer from "Zoom"/"Google Meet"/"video" → video; "phone"/"call" → phone; "onsite"/"in-person" → onsite.
- "rejection" = the candidate was not selected.
- "offer" = an actual job offer was extended.
- "spam" = mass marketing, recruitment spam unrelated to candidate.
- "unrelated" = anything else (newsletters, updates, system notices).

Email:
Subject: {subject}
From: {from_addr}
Body:
{body}
"""


class InterviewExtract(BaseModel):
    company: str
    role: str | None = None
    scheduled_at: datetime | None = None
    format: str | None = None
    link: str | None = None


class MailClassification(BaseModel):
    classification: str
    confidence: float
    interview: InterviewExtract | None = None


def classify(*, subject: str, from_addr: str, body_text: str) -> MailClassification:
    prompt = _PROMPT.format(subject=subject, from_addr=from_addr, body=body_text[:6000])
    data: dict[str, Any] = extract_json_fast(prompt)
    interview = None
    if data.get("interview"):
        interview = InterviewExtract(**data["interview"])
    return MailClassification(
        classification=str(data.get("classification", "unrelated")),
        confidence=float(data.get("confidence", 0.0)),
        interview=interview,
    )
