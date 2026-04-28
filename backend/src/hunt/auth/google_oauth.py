from __future__ import annotations

import secrets
from datetime import datetime, timezone

from google_auth_oauthlib.flow import Flow

from hunt.config import get_settings


SCOPES_LOGIN = ["openid", "email", "profile"]


def _flow(redirect_uri: str) -> Flow:
    s = get_settings()
    config = {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }
    flow = Flow.from_client_config(config, scopes=SCOPES_LOGIN)
    flow.redirect_uri = redirect_uri
    return flow


_LOGIN_STATE: dict[str, datetime] = {}


def authorization_url(redirect_uri: str) -> tuple[str, str]:
    flow = _flow(redirect_uri)
    state = secrets.token_urlsafe(24)
    _LOGIN_STATE[state] = datetime.now(timezone.utc)
    url, _ = flow.authorization_url(prompt="select_account", state=state)
    return url, state


def consume_state(state: str) -> bool:
    """Accept the state if it was issued in the last 10 minutes."""
    issued = _LOGIN_STATE.pop(state, None)
    if issued is None:
        return False
    return (datetime.now(timezone.utc) - issued).total_seconds() < 600


def exchange_code(code: str, redirect_uri: str) -> dict:
    flow = _flow(redirect_uri)
    flow.fetch_token(code=code)
    creds = flow.credentials
    # Get user info
    import requests
    r = requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()  # {sub, email, name, picture, ...}
