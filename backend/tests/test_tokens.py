import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.auth.tokens import (
    create_session_token,
    hash_session_token,
    decode_session_token,
)


def test_create_session_token_returns_jwt_string():
    token = create_session_token(user_id="abc123", days=30)
    assert isinstance(token, str)
    assert token.count(".") == 2


def test_decode_session_token_returns_user_id():
    token = create_session_token(user_id="abc123", days=30)
    payload = decode_session_token(token)
    assert payload["sub"] == "abc123"


def test_decode_session_token_rejects_expired():
    token = create_session_token(user_id="abc123", days=-1)
    with pytest.raises(ValueError, match="expired"):
        decode_session_token(token)


def test_decode_session_token_rejects_tampered():
    token = create_session_token(user_id="abc123", days=30)
    tampered = token[:-2] + "xx"
    with pytest.raises(ValueError):
        decode_session_token(tampered)


def test_hash_session_token_is_deterministic():
    token = "some-token-value"
    assert hash_session_token(token) == hash_session_token(token)


def test_hash_session_token_differs_per_input():
    assert hash_session_token("a") != hash_session_token("b")
