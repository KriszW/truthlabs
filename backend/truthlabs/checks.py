import asyncio
import logging
import time
from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from .auth import CurrentUser
from .config import Settings
from .db import Check
from .errors import CheckError, ServiceError
from .factcheck import FactChecker
from .ratelimit import Limit, RateLimiter, Ticket
from .schemas import CheckOut, CheckSummary, LimitsOut, MeOut, TextCheckIn, UsageOut
from .transcribe import AudioError, Transcriber, decode_audio

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["checks"])


def _limits(settings: Settings) -> dict[str, Limit]:
    return {
        "text": Limit("text", settings.text_checks_per_hour, 3600),
        "audio": Limit("audio", settings.audio_checks_per_hour, 3600),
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
        self._tasks: set[asyncio.Task] = set()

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

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def start(self, check: Check, ticket: Ticket, samples: np.ndarray | None = None) -> None:
        task = asyncio.create_task(self._run(check.id, check.text, samples, ticket))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(
        self, check_id: str, text: str | None, samples: np.ndarray | None, ticket: Ticket
    ) -> None:
        try:
            if samples is not None:
                await self._save(check_id, status="transcribing")
                text = await asyncio.to_thread(self._transcriber.transcribe, samples)
                samples = None  # Free the audio; verifying can take minutes.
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


@router.get("/checks/{check_id}")
async def get_check(check_id: str, request: Request, user: CurrentUser) -> CheckOut:
    async with request.app.state.sessions() as db:
        check = await db.scalar(select(Check).where(Check.id == check_id, Check.user_id == user.id))
    if not check:
        raise HTTPException(404, "That check does not exist.")
    return CheckOut.model_validate(check)
