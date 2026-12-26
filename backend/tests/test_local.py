import json
import re

import httpx2
import pytest
from pydantic import ValidationError

from truthlabs.config import Settings
from truthlabs.local import MAX_SOURCES, LocalModel, _Queries
from truthlabs.main import create_app, make_model

from .conftest import FakeTranscriber, finish
from .fake_claude import default_extract, default_judge, note

LOCAL = {
    "local_llm_url": "http://llm.test/v1/",
    "search_url": "http://search.test",
    "model": "some-model",
}


def result(n: int, **changes) -> dict:
    return {
        "url": f"https://example.org/{n}",
        "title": f"Page {n}",
        "content": f"Snippet  {n}",
    } | changes


class FakeLocal:
    """Stands in for both the model server and SearXNG."""

    def __init__(self):
        self.requests = []
        self.searches = []
        self.queries = ["first search", "second search"]
        self.results = {
            "first search": [result(1), result(2)],
            "second search": [result(1), result(3)],
        }
        self.unresponsive = []
        self.wrap = lambda answer: answer
        self.judge = lambda body: json.loads(default_judge(body)["content"][0]["text"])

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "search.test":
            assert (request.url.path, request.url.params["format"]) == ("/search", "json")
            query = request.url.params["q"]
            self.searches.append(query)
            if isinstance(self.results, int):
                return httpx2.Response(self.results)
            found = {
                "results": self.results.get(query, []),
                "unresponsive_engines": self.unresponsive,
            }
            return httpx2.Response(200, json=found)

        assert str(request.url) == "http://llm.test/v1/chat/completions"
        body = json.loads(request.content)
        self.requests.append(body)
        assert body["model"] == "some-model"
        as_claude = {"messages": body["messages"][1:]}
        match body["response_format"]["json_schema"]["name"]:
            case "Extraction":
                answer = json.loads(default_extract(as_claude)["content"][0]["text"])
            case "Queries":
                answer = {"queries": self.queries}
            case "Reading":
                # `judge` answers for all sources at once. Pick this one by its title.
                prompt = body["messages"][1]["content"]
                number = int(re.search(r"Page \D*(\d+)", prompt)[1])
                judged = self.judge(as_claude)
                if isinstance(judged, int):
                    answer = judged
                else:
                    notes = {n["id"]: n for n in judged["sources"]}
                    reading = notes.get(number, note(number, "unclear"))
                    answer = {k: v for k, v in reading.items() if k != "id"}
            case "Conclusion":
                answer = self.judge(as_claude)
                if isinstance(answer, dict):
                    answer = {k: v for k, v in answer.items() if k != "sources"}
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"error": "scripted"})
        message = {"role": "assistant", "content": self.wrap(json.dumps(answer))}
        return httpx2.Response(200, json={"choices": [{"message": message}]})


@pytest.fixture
def local():
    return FakeLocal()


@pytest.fixture
def app(settings, local):
    settings = settings.model_copy(update=LOCAL)
    return create_app(
        settings, LocalModel(settings, httpx2.MockTransport(local)), FakeTranscriber()
    )


async def check(api, auth, text="Water boils at 100 C at sea level.") -> dict:
    return await finish(
        api, auth, await api.post("/v1/checks/text", json={"text": text}, headers=auth)
    )


async def test_claims_are_searched_and_judged(api, auth, local):
    [claim] = (await check(api, auth))["claims"]
    assert local.searches == ["first search", "second search"]
    judged = local.requests[-1]["messages"][1]["content"]
    # Each page is listed once, the best result of each search first.
    positions = [judged.index(f"Snippet {n}") for n in (1, 2, 3)]
    assert positions == sorted(positions)
    assert claim["verdict"] == "supported"
    # The judge made no use of the other two pages.
    assert claim["sources"] == [
        {
            "id": 1,
            "url": "https://example.org/1",
            "title": "Page 1",
            "quotes": ["Snippet 1"],
            "stance": "supports",
        }
    ]


async def test_sources_that_are_kept_are_numbered_again(api, auth, local):
    local.judge = lambda _: {
        "verdict": "refuted",
        "explanation": "No [3], and nobody says so [9]. See also [2].",
        "sources": [note(3, "false"), note(1, "unclear")],
    }
    [claim] = (await check(api, auth))["claims"]
    assert claim["explanation"] == "No [2], and nobody says so. See also [1]."
    assert [(s["id"], s["title"]) for s in claim["sources"]] == [(1, "Page 2"), (2, "Page 3")]


async def test_unusable_results_are_skipped(api, auth, local):
    local.queries = ["first search"]
    local.results["first search"] = [
        result(1, url="javascript:alert(1)"),
        result(2, content=""),
        result(3, content=None),
    ]
    [claim] = (await check(api, auth))["claims"]
    assert (claim["verdict"], claim["sources"]) == ("unverified", [])


async def test_searches_and_sources_are_capped(api, auth, local, settings):
    local.queries = [f"search {n}" for n in range(9)]
    local.results = {q: [result(f"{q}-{n}") for n in range(9)] for q in local.queries}
    await check(api, auth)
    assert len(local.searches) == settings.max_searches_per_claim
    assert local.requests[-1]["messages"][1]["content"].count("Snippet") == MAX_SOURCES


async def test_thoughts_before_the_answer_are_ignored(api, auth, local):
    local.wrap = lambda answer: f"<think>Is {{this}} true?</think>\n{answer}"
    assert (await check(api, auth))["status"] == "done"


async def test_unusable_answer_is_asked_for_again(api, auth, local):
    local.wrap = lambda answer: answer[:5] if len(local.requests) == 1 else answer
    assert (await check(api, auth))["status"] == "done"

    local.wrap = lambda answer: answer[:5]
    assert "unusable answer" in (await check(api, auth))["error"]


@pytest.mark.parametrize(
    ("results", "unresponsive"), [(403, []), (500, []), ({}, [["duckduckgo", "CAPTCHA"]])]
)
async def test_search_outage_is_an_error_not_a_verdict(api, auth, local, results, unresponsive):
    local.results, local.unresponsive = results, unresponsive
    result = await check(api, auth)
    assert result["status"] == "failed"
    assert "Web search is unavailable" in result["error"]


async def test_one_refused_search_does_not_waste_the_others(api, auth, local):
    # The stand-in reports the refusal for every search, but only the second finds nothing.
    local.results["second search"], local.unresponsive = [], [["duckduckgo", "CAPTCHA"]]
    [claim] = (await check(api, auth))["claims"]
    assert claim["sources"][0]["url"] == "https://example.org/1"


@pytest.mark.parametrize(("status", "words"), [(404, "not set up correctly"), (500, "unavailable")])
async def test_model_server_errors_are_explained(api, auth, local, status, words):
    local.judge = lambda _: status
    assert words in (await check(api, auth))["error"]


async def test_settings_choose_the_model():
    assert isinstance(make_model(Settings(**LOCAL)), LocalModel)
    for missing in ("search_url", "model"):
        with pytest.raises(ValidationError, match="also needs"):
            Settings(**{k: v for k, v in LOCAL.items() if k != missing})


async def test_key_and_reasoning_are_sent_only_if_set(settings):
    seen = []

    def answer(request):
        seen.append((request.headers.get("authorization"), json.loads(request.content)))
        return httpx2.Response(
            200, json={"choices": [{"message": {"content": '{"queries": ["q"]}'}}]}
        )

    for extra in ({}, {"local_llm_key": "secret", "local_llm_reasoning": "none"}):
        model = LocalModel(settings.model_copy(update=LOCAL | extra), httpx2.MockTransport(answer))
        await model.ask("system", "prompt", _Queries)
        await model.close()
    assert (seen[0][0], seen[0][1].get("reasoning_effort")) == (None, None)
    assert (seen[1][0], seen[1][1]["reasoning_effort"]) == ("Bearer secret", "none")
