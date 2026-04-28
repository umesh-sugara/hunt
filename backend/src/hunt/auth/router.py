from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from hunt.auth.dependencies import COOKIE_NAME, get_current_user
from hunt.auth.models import Session, User
from hunt.auth.passwords import hash_password, verify_password
from hunt.auth.rate_limit import login_limiter
from hunt.auth.schemas import AuthResponse, LoginRequest, SignupRequest, UserResponse
from hunt.auth.tokens import create_session_token, hash_session_token
from hunt.config import get_settings


router = APIRouter()


def _set_session_cookie(response: Response, token: str, days: int) -> None:
    settings = get_settings()
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=days * 86400,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )


async def _create_session(user: User, request: Request) -> str:
    settings = get_settings()
    token = create_session_token(user_id=str(user.id), days=settings.auth_session_days)
    await Session(
        user_id=str(user.id),
        token_hash=hash_session_token(token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.auth_session_days),
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    ).insert()
    return token


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, request: Request, response: Response) -> AuthResponse:
    settings = get_settings()
    existing = await User.find_one(User.email == payload.email)
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email already registered")
    user = User(email=payload.email, password_hash=hash_password(payload.password))
    await user.insert()
    token = await _create_session(user, request)
    _set_session_cookie(response, token, settings.auth_session_days)
    return AuthResponse(user=UserResponse(id=str(user.id), email=user.email))


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, request: Request, response: Response) -> AuthResponse:
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    rl_key = f"login:{ip}:{payload.email.lower()}"
    if not login_limiter.check(rl_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many login attempts, try again in 5 minutes",
        )

    user = await User.find_one(User.email == payload.email)
    if user is None or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")

    user.last_login = datetime.now(timezone.utc)
    await user.save()

    token = await _create_session(user, request)
    _set_session_cookie(response, token, settings.auth_session_days)
    return AuthResponse(user=UserResponse(id=str(user.id), email=user.email))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> Response:
    cookie_value = request.cookies.get(COOKIE_NAME)
    if cookie_value:
        session = await Session.find_one(Session.token_hash == hash_session_token(cookie_value))
        if session is not None:
            await session.delete()
    response.delete_cookie(COOKIE_NAME, path="/")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse(id=str(user.id), email=user.email)
