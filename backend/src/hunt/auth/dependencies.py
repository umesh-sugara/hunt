from datetime import datetime, timezone

from beanie import PydanticObjectId
from fastapi import Cookie, HTTPException, status

from hunt.auth.models import Session, User
from hunt.auth.tokens import decode_session_token, hash_session_token
from hunt.utils.time import as_utc


COOKIE_NAME = "hunt_session"


async def get_current_user(hunt_session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> User:
    if not hunt_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    try:
        payload = decode_session_token(hunt_session)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session") from None

    token_hash = hash_session_token(hunt_session)
    session = await Session.find_one(Session.token_hash == token_hash)
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session revoked")
    if as_utc(session.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session expired")

    user = await User.get(PydanticObjectId(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
    return user
