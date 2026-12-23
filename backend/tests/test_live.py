import asyncio

import numpy as np
import pytest

from truthlabs.errors import ServiceError

from .conftest import finish, make_wav


def sound(seconds: float) -> bytes:
    return np.arange(int(seconds * 16_000), dtype="<i2").tobytes()


async def send(api, auth, data):
    return await api.post("/v1/transcribe", content=data, headers=auth)


async def left(api, auth) -> int:
    return (await api.get("/v1/me", headers=auth)).json()["limits"]["live"]["remaining"]


@pytest.fixture
def settings(settings):
    settings.live_minutes_per_hour = 1
    return settings


async def test_sound_becomes_text_and_nothing_is_stored(api, auth, transcriber):
    response = await send(api, auth, sound(2.5))
    assert response.json() == {"text": transcriber.text}
    assert transcriber.samples.tolist() == list(np.arange(40_000, dtype="<i2"))
    assert (await api.get("/v1/checks", headers=auth)).json() == []
    assert await left(api, auth) == 57


async def test_silence_is_not_an_error(api, auth, transcriber):
    transcriber.text = ""
    assert (await send(api, auth, sound(1))).json() == {"text": ""}


async def test_silent_recording_is_still_reported(api, auth, transcriber):
    transcriber.text = ""
    files = {"file": ("a.wav", make_wav(1))}
    check = await finish(api, auth, await api.post("/v1/checks/audio", files=files, headers=auth))
    assert check["error"] == "No speech was found in that recording."


async def test_listening_is_limited_by_the_minute(api, auth):
    codes = [(await send(api, auth, sound(25))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    # What is left can still be used.
    assert (await send(api, auth, sound(10))).status_code == 200
    assert await left(api, auth) == 0


async def test_parallel_pieces_cannot_exceed_the_limit(api, auth):
    replies = await asyncio.gather(*(send(api, auth, sound(20)) for _ in range(6)))
    assert sorted(r.status_code for r in replies) == [200] * 3 + [429] * 3


async def test_listening_can_be_turned_off(api, auth, settings):
    settings.live_minutes_per_hour = 0
    response = await send(api, auth, sound(1))
    assert (response.status_code, "turned off" in response.json()["detail"]) == (429, True)


async def test_failure_on_our_side_is_given_back(api, auth, transcriber, monkeypatch):
    def fail(_):
        raise ServiceError("Speech recognition is not set up correctly on the server.")

    monkeypatch.setattr(transcriber, "transcribe", fail)
    response = await send(api, auth, sound(5))
    assert (response.status_code, "not set up" in response.json()["detail"]) == (503, True)
    assert await left(api, auth) == 60


@pytest.mark.parametrize(("data", "status"), [(b"", 422), (b"abc", 422), (sound(31), 413)])
async def test_bad_sound_is_refused_and_not_counted(api, auth, data, status):
    assert (await send(api, auth, data)).status_code == status
    assert await left(api, auth) == 60
