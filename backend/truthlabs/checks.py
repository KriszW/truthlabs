import asyncio
import logging
import math
import time
from collections.abc import Iterable
from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from .auth import CurrentUser, confirm_password
from .config import Settings
from .db import Check, delete_user
from .errors import CheckError, ServiceError
from .factcheck import FactChecker
from .ratelimit import Limit, RateLimiter, Ticket
from .schemas import (
    CheckOut,
    CheckSummary,
    LimitsOut,
    MeOut,
    PasswordIn,
    TextCheckIn,
    TranscriptOut,
    UsageOut,
)
from .transcribe import SAMPLE_RATE, AudioError, Transcriber, decode_audio

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["checks"])

BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_PIECE_SECONDS = 30


def _limits(settings: Settings) -> dict[str, Limit]:
    return {
        "text": Limit("text", settings.text_checks_per_hour, 3600),
        "audio": Limit("audio", settings.audio_checks_per_hour, 3600),
        "live": Limit("live", settings.live_minutes_per_hour * 60, 3600),
    }


class CheckRunner:
    """Runs checks as background tasks in this process, saving progress as it goes."""

    def __init__(
        self,
        sessions: async_sessionmaker,
        limiter: RateLimiter,
        checker: FactChecker,
        transcriber: Transcriber,
    ):
        self._sessions = sessions
        self._limiter = limiter
        self._checker = checker
        self._transcriber = transcriber
        self._tasks: dict[str, asyncio.Task] = {}
        self._transcribing = asyncio.Lock()

    async def recover(self) -> None:
        """Mark checks that a previous process left unfinished."""
        async with self._sessions.begin() as db:
            await db.execute(
                update(Check)
                .where(Check.status.not_in(["done", "failed"]))
                .values(
                    status="failed",
                    error="The server restarted during this check. Run it again.",
                    completed_at=time.time(),
                )
            )

    async def stop(self, check_ids: Iterable[str]) -> None:
        """Stop these checks if they are running, and wait until they have."""
        tasks = [self._tasks[i] for i in check_ids if i in self._tasks]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def close(self) -> None:
        await self.stop(list(self._tasks))

    def start(self, check: Check, ticket: Ticket, samples: np.ndarray | None = None) -> None:
        task = asyncio.create_task(self._run(check.id, check.text, samples, ticket))
        self._tasks[check.id] = task
        task.add_done_callback(lambda _: self._tasks.pop(check.id))

    async def transcribe(self, samples: np.ndarray) -> str:
        # Wait here rather than in a thread. A queue of recordings would otherwise use up the
        # threads that everything else needs, such as signing in.
        async with self._transcribing:
            return await asyncio.to_thread(self._transcriber.transcribe, samples)

    async def _run(
        self, check_id: str, text: str | None, samples: np.ndarray | None, ticket: Ticket
    ) -> None:
        try:
            if samples is not None:
                await self._save(check_id, status="transcribing")
                text = await self.transcribe(samples)
                samples = None  # Free the audio; verifying can take minutes.
                if not text:
                    raise CheckError("No speech was found in that recording.")
            await self._save(check_id, status="finding_claims", text=text)
            claims, omitted = await self._checker.find_claims(text)

            lock = asyncio.Lock()

            async def save_claims(**values) -> None:
                # One at a time, so an older snapshot can never overwrite a newer one.
                async with lock:
                    await self._save(check_id, claims=[c.model_dump() for c in claims], **values)

            await save_claims(status="verifying", omitted_claims=omitted)
            await self._checker.verify_all(claims, text, save_claims)
            await self._save(check_id, status="done", completed_at=time.time())
        except ServiceError as exc:
            await self._fail(check_id, str(exc))
            await self._limiter.refund(ticket)
        except CheckError as exc:
            await self._fail(check_id, str(exc))
        except Exception:
            log.exception("Check %s failed unexpectedly", check_id)
            await self._fail(check_id, "Something went wrong on the server. Try again.")
            await self._limiter.refund(ticket)

    async def _fail(self, check_id: str, message: str) -> None:
        await self._save(check_id, status="failed", error=message, completed_at=time.time())

    async def _save(self, check_id: str, **values) -> None:
        async with self._sessions.begin() as db:
            await db.execute(update(Check).where(Check.id == check_id).values(**values))


async def _consume(request: Request, user_id: str, kind: str) -> Ticket:
    limit = _limits(request.app.state.settings)[kind]
    return await request.app.state.limiter.consume(
        limit,
        user_id,
        f"You have used all {limit.max_uses} {kind} checks for this hour.",
    )


async def _create(request: Request, check: Check) -> Check:
    async with request.app.state.sessions.begin() as db:
        db.add(check)
    return check


@router.get("/me")
async def me(request: Request, user: CurrentUser) -> MeOut:
    """The signed-in user and what is left of their hourly allowance."""
    settings = request.app.state.settings
    usage = {
        name: UsageOut.model_validate(await request.app.state.limiter.usage(limit, user.id))
        for name, limit in _limits(settings).items()
    }
    return MeOut(
        email=user.email,
        limits=LimitsOut(
            **usage,
            max_text_chars=settings.max_text_chars,
            max_audio_bytes=settings.max_audio_bytes,
        ),
    )


@router.post("/me/delete", status_code=204)
async def delete_account(body: PasswordIn, request: Request, user: CurrentUser) -> Response:
    """Delete the user's account and all their checks for good. Needs their password."""
    await confirm_password(request, user, body.password)
    await _stop_checks(request, user.id)
    async with request.app.state.sessions.begin() as db:
        await delete_user(db, user.id)
    return Response(status_code=204)


@router.post("/checks/text", status_code=202)
async def check_text(body: TextCheckIn, request: Request, user: CurrentUser) -> CheckOut:
    """Start fact-checking a text. Poll GET /v1/checks/{id} for the result."""
    max_chars = request.app.state.settings.max_text_chars
    if len(body.text) > max_chars:
        raise HTTPException(
            413, f"That text has {len(body.text):,} characters. The most allowed is {max_chars:,}."
        )
    ticket = await _consume(request, user.id, "text")
    check = await _create(
        request, Check(user_id=user.id, kind="text", status="queued", text=body.text)
    )
    request.app.state.runner.start(check, ticket)
    return CheckOut.model_validate(check)


@router.post("/checks/audio", status_code=202)
async def check_audio(
    file: Annotated[UploadFile, File()], request: Request, user: CurrentUser
) -> CheckOut:
    """Transcribe a recording, then fact-check it. Poll GET /v1/checks/{id} for the result."""
    settings = request.app.state.settings
    # Counted before decoding, because decoding is work an endless stream of bad files could abuse.
    ticket = await _consume(request, user.id, "audio")
    try:
        samples = await asyncio.to_thread(
            decode_audio, await file.read(), settings.max_audio_seconds
        )
    except AudioError as exc:
        raise HTTPException(422, str(exc)) from None
    check = await _create(
        request,
        Check(
            user_id=user.id,
            kind="audio",
            status="queued",
            filename=(file.filename or "recording")[:255],
        ),
    )
    request.app.state.runner.start(check, ticket, samples)
    return CheckOut.model_validate(check)


@router.post("/transcribe")
async def transcribe(request: Request, user: CurrentUser) -> TranscriptOut:
    """Turn a short piece of sound into text, for example from a video that is playing.

    The body is raw sound: 16 kHz, mono, 16-bit little-endian samples. Nothing is stored.
    """
    data = await request.body()
    if not data or len(data) % 2:
        raise HTTPException(422, "Send raw 16-bit samples: 16 kHz, mono.")
    if len(data) > MAX_PIECE_SECONDS * BYTES_PER_SECOND:
        raise HTTPException(413, f"Send at most {MAX_PIECE_SECONDS} seconds at a time.")
    state = request.app.state
    minutes = state.settings.live_minutes_per_hour
    ticket = await state.limiter.consume(
        _limits(state.settings)["live"],
        user.id,
        f"You have used all of this hour's listening time ({minutes} min)."
        if minutes
        else "Listening is turned off on this server.",
        amount=math.ceil(len(data) / BYTES_PER_SECOND),
    )
    try:
        text = await state.runner.transcribe(np.frombuffer(data, dtype="<i2"))
    except ServiceError as exc:
        await state.limiter.refund(ticket)
        raise HTTPException(503, str(exc)) from exc
    return TranscriptOut(text=text)


@router.get("/checks")
async def recent_checks(request: Request, user: CurrentUser) -> list[CheckSummary]:
    """The user's 20 most recent checks, newest first."""
    async with request.app.state.sessions() as db:
        checks = await db.scalars(
            select(Check)
            .where(Check.user_id == user.id)
            .order_by(Check.created_at.desc())
            .limit(20)
        )
        return [
            CheckSummary(
                id=c.id,
                kind=c.kind,
                status=c.status,
                title=c.filename or " ".join(c.text.split())[:120],
                created_at=c.created_at,
            )
            for c in checks
        ]


async def _stop_checks(request: Request, user_id: str) -> None:
    async with request.app.state.sessions() as db:
        ids = await db.scalars(
            select(Check.id).where(Check.user_id == user_id, Check.completed_at.is_(None))
        )
    await request.app.state.runner.stop(ids)


@router.delete("/checks", status_code=204)
async def delete_checks(request: Request, user: CurrentUser) -> Response:
    """Delete all of the user's checks for good, and stop those that are running."""
    await _stop_checks(request, user.id)
    async with request.app.state.sessions.begin() as db:
        await db.execute(delete(Check).where(Check.user_id == user.id))
    return Response(status_code=204)


@router.get("/checks/{check_id}")
async def get_check(check_id: str, request: Request, user: CurrentUser) -> CheckOut:
    async with request.app.state.sessions() as db:
        check = await db.scalar(select(Check).where(Check.id == check_id, Check.user_id == user.id))
    if not check:
        raise HTTPException(404, "That check does not exist.")
    return CheckOut.model_validate(check)


@router.delete("/checks/{check_id}", status_code=204)
async def delete_check(check_id: str, request: Request, user: CurrentUser) -> Response:
    """Delete one check for good, and stop it if it is running."""
    await get_check(check_id, request, user)  # 404 unless it is theirs
    await request.app.state.runner.stop([check_id])
    async with request.app.state.sessions.begin() as db:
        await db.execute(delete(Check).where(Check.id == check_id))
    return Response(status_code=204)
