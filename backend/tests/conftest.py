import asyncio
import io
import wave

import anthropic
import httpx
import httpx2
import numpy as np
import pytest

from truthlabs.claude import ClaudeModel
from truthlabs.config import Settings
from truthlabs.main import create_app

from .fake_claude import FakeClaude

PASSWORD = "correct horse battery"


class FakeTranscriber:
    text = "The moon is made of cheese."

    def __init__(self):
        self.samples = None

    def transcribe(self, samples: np.ndarray) -> str:
        self.samples = samples
        return self.text


def make_wav(seconds: float, rate: int = 44_100) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(int(seconds * rate) * 4))
    return buffer.getvalue()


@pytest.fixture
def claude():
    return FakeClaude()


@pytest.fixture
def transcriber():
    return FakeTranscriber()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
        text_checks_per_hour=3,
        audio_checks_per_hour=2,
        signins_per_15_minutes=4,
        signups_per_day=3,
        max_claims=3,
        max_text_chars=500,
        max_audio_seconds=5,
        max_audio_bytes=1_000_000,
    )


def claude_client(claude: FakeClaude) -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(
        api_key="test",
        base_url="http://claude.test",
        max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(
            transport=httpx2.ASGITransport(app=claude.app)
        ),
    )


@pytest.fixture
def app(settings, claude, transcriber):
    return create_app(settings, ClaudeModel(settings, claude_client(claude)), transcriber)


@pytest.fixture
async def api(app):
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://api.test"
        ) as client,
    ):
        yield client


async def sign_up(api, email="ada@example.com") -> dict:
    response = await api.post("/v1/auth/signup", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture
async def auth(api):
    return await sign_up(api)


async def finish(api, auth, response) -> dict:
    """Wait for the check that `response` started."""
    assert response.status_code == 202, response.text
    for _ in range(200):
        check = (await api.get(f"/v1/checks/{response.json()['id']}", headers=auth)).json()
        if check["status"] in ("done", "failed"):
            return check
        await asyncio.sleep(0.01)
    raise AssertionError(f"Check did not finish: {check}")
