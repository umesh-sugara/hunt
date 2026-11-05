from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google_auth_httplib2 import AuthorizedHttp
from httplib2 import Http


@dataclass
class FetchedMail:
    provider_message_id: str
    thread_id: str | None
    from_addr: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode("ascii")).decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str:
    if not payload:
        return ""
    if payload.get("mimeType", "").startswith("text/plain") and payload.get("body", {}).get("data"):
        return _decode(payload["body"]["data"])
    for part in payload.get("parts", []) or []:
        text = _extract_body(part)
        if text:
            return text
    return ""


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def fetch_recent(creds: Credentials, *, max_results: int = 50, query: str | None = None) -> list[FetchedMail]:
    service = build("gmail", "v1", http=AuthorizedHttp(creds, http=Http(timeout=60)), cache_discovery=False)
    list_resp = service.users().messages().list(
        userId="me", maxResults=max_results, q=query or "newer_than:7d"
    ).execute()
    out: list[FetchedMail] = []
    for ref in list_resp.get("messages", []) or []:
        msg = service.users().messages().get(userId="me", id=ref["id"], format="full").execute()
        headers = msg.get("payload", {}).get("headers", [])
        from_addr = _header(headers, "From")
        subject = _header(headers, "Subject")
        date_str = _header(headers, "Date")
        try:
            received = parsedate_to_datetime(date_str) if date_str else datetime.now(timezone.utc)
            if received.tzinfo is None:
                received = received.replace(tzinfo=timezone.utc)
        except Exception:
            received = datetime.now(timezone.utc)

        body_text = _extract_body(msg.get("payload", {}))
        out.append(FetchedMail(
            provider_message_id=msg["id"],
            thread_id=msg.get("threadId"),
            from_addr=from_addr,
            subject=subject,
            snippet=msg.get("snippet", ""),
            body_text=body_text,
            received_at=received,
        ))
    return out
