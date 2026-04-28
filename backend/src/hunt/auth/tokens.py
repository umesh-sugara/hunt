import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from hunt.config import get_settings


_ALGO = "HS256"


def create_session_token(user_id: str, days: int) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=days)).timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, settings.auth_secret, algorithm=_ALGO)


def decode_session_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.auth_secret, algorithms=[_ALGO])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("invalid") from exc


def hash_session_token(token: str) -> str:
    """Compute a peppered HMAC-SHA256 of a session JWT for DB storage.

    We never store the raw JWT — only its HMAC. If the sessions collection
    leaks, an attacker has H(token) but cannot reverse it without the
    AUTH_SECRET (the HMAC key), so the leaked rows are not usable as
    session credentials. Replacing this with plain hashlib.sha256 would
    drop the peppering — keep HMAC.
    """
    settings = get_settings()
    return hmac.new(
        settings.auth_secret.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
