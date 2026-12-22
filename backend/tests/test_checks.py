import asyncio

import pytest
from sqlalchemy import update

from truthlabs.db import Check

from .conftest import finish, make_wav, sign_up
from .fake_claude import citation, cited, json_message, message


async def post_text(api, auth, text="Water boils at 100 C at sea level."):
    return await api.post("/v1/checks/text", json={"text": text}, headers=auth)


async def post_audio(api, auth, data, name="talk.wav"):
    return await api.post("/v1/checks/audio", files={"file": (name, data)}, headers=auth)


async def remaining(api, auth, kind="text"):
    return (await api.get("/v1/me", headers=auth)).json()["limits"][kind]["remaining"]


async def test_text_is_checked_with_sources(api, auth, claude):
    text = "Water boils at 100 C  at sea level. The moon is made of cheese."
    check = await finish(api, auth, await post_text(api, auth, text))

    assert check["status"] == "done", check["error"]
    water, moon = check["claims"]
    assert water["verdict"] == "supported"
    assert moon["verdict"] == "refuted"
    assert moon["quote"] == "The moon is made of cheese."
    assert moon["sources"][0] == {
        "id": 1,
        "url": "https://example.org/a",
        "title": "Source A",
        "quotes": ["The moon is made of cheese."],
        "stance": "contradicts",
    }
    # Each claim takes one search request and one judging request.
    assert len(claude.requests) == 1 + 2 * 2
    research = next(r for r in claude.requests if r.get("tools"))
    assert research["tools"][0]["name"] == "web_search"
    assert research["fallbacks"] == "default"


async def test_audio_is_transcribed_then_checked(api, auth, transcriber):
    check = await finish(api, auth, await post_audio(api, auth, make_wav(2)))
    assert check["status"] == "done", check["error"]
    assert check["text"] == transcriber.text
    assert check["filename"] == "talk.wav"
    assert check["claims"][0]["verdict"] == "refuted"
    # 2 s of 44.1 kHz stereo became 2 s of 16 kHz mono.
    assert transcriber.samples.shape == (32_000,)


async def test_verdict_without_backing_source_is_downgraded(api, auth, claude):
    claude.judge = lambda _: json_message(
        {
            "verdict": "supported",
            "explanation": "True [1], says a page nobody found [7].",
            "sources": [{"id": 1, "stance": "context"}, {"id": 7, "stance": "supports"}],
        }
    )
    [claim] = (await finish(api, auth, await post_text(api, auth)))["claims"]
    assert claim["verdict"] == "unverified"
    assert claim["explanation"] == "True [1], says a page nobody found."
    assert [s["id"] for s in claim["sources"]] == [1, 2]


async def test_no_citations_means_unverified_without_asking_the_judge(api, auth, claude):
    claude.research = lambda _: message([cited("I just know this is true.")])
    claude.judge = lambda _: pytest.fail("judge was asked")
    [claim] = (await finish(api, auth, await post_text(api, auth)))["claims"]
    assert (claim["verdict"], claim["sources"]) == ("unverified", [])


async def test_unsafe_source_links_are_dropped(api, auth, claude):
    bad = citation("javascript:alert(1)", "Bad", "x")
    claude.research = lambda _: message([cited("Something.", bad)])
    [claim] = (await finish(api, auth, await post_text(api, auth)))["claims"]
    assert claim["sources"] == []


async def test_paused_search_is_resumed(api, auth, claude):
    def research(body):
        if len(body["messages"]) == 1:
            block = {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search"}
            return message([{**block, "input": {"query": "q"}}], "pause_turn")
        assert body["messages"][1]["content"][0]["id"] == "srvtoolu_1"
        return message([cited("Found.", citation("https://example.org/a", "A", "Quote"))])

    claude.research = research
    [claim] = (await finish(api, auth, await post_text(api, auth)))["claims"]
    assert claim["verdict"] == "supported"
    assert claim["sources"][0]["quotes"] == ["Quote"]


async def test_reply_that_misses_the_schema_is_retried(api, auth, claude):
    extract, calls = claude.extract, []

    def flaky(body):
        calls.append(1)
        return message([], "schema_enforcement_failed") if len(calls) == 1 else extract(body)

    claude.extract = flaky
    assert (await finish(api, auth, await post_text(api, auth)))["status"] == "done"
    assert len(calls) == 2


async def test_claims_over_the_cap_are_reported(api, auth, claude):
    text = "A is one. B is two. C is three. D is four. E is five."
    check = await finish(api, auth, await post_text(api, auth, text))
    assert len(check["claims"]) == 3
    assert check["omitted_claims"] == 2


async def test_text_without_claims_is_fine(api, auth, claude):
    claude.extract = lambda _: json_message({"claims": [], "omitted_claims": 0})
    check = await finish(api, auth, await post_text(api, auth, "What a day!"))
    assert (check["status"], check["claims"]) == ("done", [])


async def test_one_failed_claim_does_not_sink_the_others(api, auth, claude):
    judge = claude.judge
    claude.judge = lambda body: 500 if "moon" in str(body["messages"]) else judge(body)
    text = "Water is wet. The moon is made of cheese."
    check = await finish(api, auth, await post_text(api, auth, text))
    assert check["status"] == "done"
    assert [c["status"] for c in check["claims"]] == ["done", "failed"]
    assert check["claims"][1]["verdict"] is None


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_failure_on_our_side_is_not_counted(api, auth, claude, status):
    claude.extract = lambda _: status
    check = await finish(api, auth, await post_text(api, auth))
    assert check["status"] == "failed"
    assert "scripted" not in check["error"]
    await asyncio.sleep(0.05)
    assert await remaining(api, auth) == 3


async def test_search_outage_is_an_error_not_a_verdict(api, auth, claude):
    error = {"type": "web_search_tool_result_error", "error_code": "unavailable"}
    claude.research = lambda _: message(
        [
            {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": error},
            cited("I could not search."),
        ]
    )
    check = await finish(api, auth, await post_text(api, auth))
    assert check["status"] == "failed"
    assert "Web search is unavailable" in check["error"]


async def test_refusal_is_reported(api, auth, claude):
    claude.extract = lambda _: message([], "refusal")
    check = await finish(api, auth, await post_text(api, auth))
    assert check["error"] == "The AI model declined to check this."


async def test_text_limit_is_per_user(api, auth):
    assert await remaining(api, auth) == 3
    for _ in range(3):
        assert (await post_text(api, auth)).status_code == 202
    blocked = await post_text(api, auth)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 3601
    assert await remaining(api, auth) == 0

    # The other endpoint and other users have their own allowance.
    assert (await post_audio(api, auth, make_wav(1))).status_code == 202
    assert (await post_text(api, await sign_up(api, "bob@example.com"))).status_code == 202


async def test_parallel_requests_cannot_exceed_the_limit(api, auth):
    responses = await asyncio.gather(*(post_text(api, auth) for _ in range(12)))
    codes = sorted(r.status_code for r in responses)
    assert codes == [202] * 3 + [429] * 9


async def test_audio_limit(api, auth):
    codes = [(await post_audio(api, auth, make_wav(1))).status_code for _ in range(3)]
    assert codes == [202, 202, 429]


@pytest.mark.parametrize(
    ("data", "status", "words"),
    [
        (b"this is not audio", 422, "could not be read as audio"),
        (b"", 422, "could not be read as audio"),
        (make_wav(0), 422, "empty"),
        (make_wav(6, rate=8000), 422, "longer than"),
        (bytes(1_100_000), 413, "too large"),
    ],
)
async def test_bad_audio_is_explained(api, auth, data, status, words):
    response = await post_audio(api, auth, data)
    assert (response.status_code, words in response.json()["detail"]) == (status, True)


async def test_oversized_upload_without_content_length_is_stopped(api, auth):
    sent = 0

    async def endless():
        nonlocal sent
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\n'
        while sent < 50_000_000:
            sent += 100_000
            yield bytes(100_000)

    headers = {**auth, "Content-Type": "multipart/form-data; boundary=b"}
    response = await api.post("/v1/checks/audio", content=endless(), headers=headers)
    assert response.status_code == 413
    assert sent < 2_000_000


async def test_bad_text_is_refused_and_not_counted(api, auth):
    assert (await post_text(api, auth, "   ")).status_code == 422
    assert (await post_text(api, auth, "x" * 501)).status_code == 413
    assert (await post_text(api, auth, "x" * 50_000)).status_code == 413
    assert await remaining(api, auth) == 3


async def test_checks_are_private(api, auth):
    check = await finish(api, auth, await post_text(api, auth))
    bob = await sign_up(api, "bob@example.com")
    assert (await api.get(f"/v1/checks/{check['id']}", headers=bob)).status_code == 404
    assert (await api.get("/v1/checks", headers=bob)).json() == []
    [mine] = (await api.get("/v1/checks", headers=auth)).json()
    assert mine["title"] == "Water boils at 100 C at sea level."


async def test_checks_cut_off_by_a_restart_are_marked_failed(app, api, auth):
    check = await finish(api, auth, await post_text(api, auth))
    async with app.state.sessions.begin() as db:
        await db.execute(update(Check).values(status="verifying"))
    await app.state.runner.recover()
    check = (await api.get(f"/v1/checks/{check['id']}", headers=auth)).json()
    assert check["status"] == "failed"
    assert "restarted" in check["error"]
