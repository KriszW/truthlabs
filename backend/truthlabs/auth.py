import asyncio
import hashlib
import secrets
import time
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .db import AuthSession, User
from .ratelimit import Limit
from .schemas import SessionOut, SignIn, SignUp

router = APIRouter(prefix="/v1/auth", tags=["auth"])

_hasher = PasswordHasher()
# Checked when the email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _start_session(request: Request, user: User) -> SessionOut:
    token = secrets.token_urlsafe(32)
    now = time.time()
    expires_at = now + request.app.state.settings.session_days * 86400
    async with request.app.state.sessions.begin() as db:
        await db.execute(delete(AuthSession).where(AuthSession.expires_at < now))
        db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id, expires_at=expires_at))
    return SessionOut(token=token, email=user.email, expires_at=expires_at)


@router.post("/signup", status_code=201)
async def sign_up(body: SignUp, request: Request) -> SessionOut:
    state = request.app.state
    if not state.settings.allow_signups:
        raise HTTPException(
            403, "This server is not open to new accounts. Ask the person who runs it."
        )
    await state.limiter.consume(
        Limit("signup", state.settings.signups_per_day, 86400),
        _client_ip(request),
        "Too many accounts were created from this network today. Try again tomorrow.",
    )
    user = User(
        email=body.email.lower(),
        password_hash=await asyncio.to_thread(hash_password, body.password),
    )
    try:
        async with state.sessions.begin() as db:
            db.add(user)
    except IntegrityError:
        raise HTTPException(409, "That email already has an account. Sign in instead.") from None
    return await _start_session(request, user)


async def _count_password_attempt(request: Request) -> None:
    state = request.app.state
    await state.limiter.consume(
        Limit("signin", state.settings.signins_per_15_minutes, 900),
        _client_ip(request),
        "Too many sign-in attempts. Wait 15 minutes, then try again.",
    )


async def confirm_password(request: Request, user: User, password: str) -> None:
    """Refuse the request unless a signed-in user typed their password again."""
    await _count_password_attempt(request)
    if not await asyncio.to_thread(_password_matches, user.password_hash, password):
        # Not 401, which would mean that the session has ended.
        raise HTTPException(403, "That password is incorrect.")


@router.post("/signin")
async def sign_in(body: SignIn, request: Request) -> SessionOut:
    state = request.app.state
    await _count_password_attempt(request)
    async with state.sessions() as db:
        user = await db.scalar(select(User).where(User.email == body.email.lower()))
    password_hash = user.password_hash if user else _DUMMY_HASH
    if not await asyncio.to_thread(_password_matches, password_hash, body.password) or not user:
        raise HTTPException(401, "Email or password is incorrect.")
    return await _start_session(request, user)


_bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def current_user(request: Request, credentials: Credentials) -> User:
    if credentials:
        async with request.app.state.sessions() as db:
            user = await db.scalar(
                select(User)
                .join(AuthSession, AuthSession.user_id == User.id)
                .where(
                    AuthSession.token_hash == _token_hash(credentials.credentials),
                    AuthSession.expires_at > time.time(),
                )
            )
        if user:
            return user
    raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/signout", status_code=204)
async def sign_out(request: Request, _user: CurrentUser, credentials: Credentials) -> Response:
    async with request.app.state.sessions.begin() as db:
        await db.execute(
            delete(AuthSession).where(
                AuthSession.token_hash == _token_hash(credentials.credentials)
            )
        )
    return Response(status_code=204)
