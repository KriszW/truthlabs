from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from starlette.responses import JSONResponse

from . import auth, checks
from .claude import ClaudeModel
from .config import Settings
from .db import Base, make_engine, make_sessionmaker
from .factcheck import FactChecker, Model
from .local import LocalModel
from .ratelimit import RateLimiter
from .transcribe import Transcriber, WhisperTranscriber

# Room for the multipart headers that wrap an uploaded file.
MULTIPART_OVERHEAD = 16 * 1024


class BodyLimitMiddleware:
    """Refuse oversized bodies while they arrive.

    FastAPI reads the whole body before it runs a route or checks sign-in, so without this anyone
    could fill the disk.
    """

    def __init__(self, app, settings: Settings):
        self._app = app
        # A character takes at most 12 bytes in JSON: an escaped surrogate pair.
        self._default_limit = settings.max_text_chars * 12 + 1024
        self._limits = {
            "/v1/checks/audio": settings.max_audio_bytes + MULTIPART_OVERHEAD,
            "/v1/transcribe": checks.MAX_PIECE_SECONDS * checks.BYTES_PER_SECOND,
        }

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self._app(scope, receive, send)

        limit = self._limits.get(scope["path"], self._default_limit)
        detail = f"That {'file' if scope['path'] in self._limits else 'request'} is too large."
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            return await JSONResponse({"detail": detail}, 413)(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, detail)
            return message

        await self._app(scope, limited_receive, send)


def make_model(settings: Settings) -> Model:
    return LocalModel(settings) if settings.local_llm_url else ClaudeModel(settings)


def create_app(
    settings: Settings | None = None,
    model: Model | None = None,
    transcriber: Transcriber | None = None,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings.database_url)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = make_sessionmaker(engine)
        limiter = RateLimiter(sessions)
        fact_checking_model = model or make_model(settings)
        runner = checks.CheckRunner(
            sessions,
            limiter,
            FactChecker(fact_checking_model, settings),
            transcriber
            or WhisperTranscriber(
                settings.whisper_model, settings.whisper_device, settings.whisper_compute_type
            ),
        )
        await runner.recover()
        app.state.settings = settings
        app.state.sessions = sessions
        app.state.limiter = limiter
        app.state.runner = runner
        yield
        await runner.close()
        await fact_checking_model.close()
        await engine.dispose()

    app = FastAPI(title="TruthLabs", version="0.1.0", lifespan=lifespan)
    app.add_middleware(BodyLimitMiddleware, settings=settings)
    app.include_router(auth.router)
    app.include_router(checks.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        # The extension reads `service` to tell this server from any other.
        return {"service": "truthlabs", "status": "ok"}

    return app


app = create_app()
