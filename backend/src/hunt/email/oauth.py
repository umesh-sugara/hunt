from __future__ import annotations

from datetime import datetime, timedelta, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from hunt.config import get_settings


SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def _flow() -> Flow:
    s = get_settings()
    if not s.google_client_id or not s.google_client_secret:
        raise RuntimeError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not configured")
    config = {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [s.google_redirect_uri],
        }
    }
    flow = Flow.from_client_config(config, scopes=SCOPES)
    flow.redirect_uri = s.google_redirect_uri
    return flow


def authorization_url(state: str) -> str:
    flow = _flow()
    url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # ensures refresh_token returned
        state=state,
    )
    return url


def exchange_code(code: str) -> tuple[Credentials, str, datetime]:
    """Returns (credentials, account_email, expiry_dt). Caller persists tokens."""
    flow = _flow()
    flow.fetch_token(code=code)
    creds = flow.credentials
    # Account email comes from the userinfo endpoint via the credentials' id_token claims,
    # but the simpler path is calling Gmail profile API once.
    from googleapiclient.discovery import build
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    email = profile.get("emailAddress", "")
    # creds.expiry is naive UTC; normalize to aware
    exp = creds.expiry.replace(tzinfo=timezone.utc) if creds.expiry and creds.expiry.tzinfo is None else (
        creds.expiry or datetime.now(timezone.utc) + timedelta(hours=1)
    )
    return creds, email, exp


def credentials_from_record(*, access_token: str, refresh_token: str, expiry: datetime) -> Credentials:
    s = get_settings()
    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=s.google_client_id,
        client_secret=s.google_client_secret,
        scopes=SCOPES,
        expiry=expiry.replace(tzinfo=None) if expiry.tzinfo else expiry,
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return creds
