import pytest

from truthlabs.factcheck import FactChecker, _agree, _Case, _Judgement
from truthlabs.schemas import Claim, Source

from .conftest import finish
from .fake_claude import citation, cited, json_message, message, note, tag


@pytest.fixture
def settings(settings):
    settings.workflow = "full"
    return settings


def found(*pages: str) -> dict:
    """Research that turns up these pages. Each has a quote of its own."""
    quotes = [citation(f"https://{p}", p, f"Quote from {p}") for p in pages]
    return message([cited(f"Found {p}.", quote) for p, quote in zip(pages, quotes, strict=True)])


def verdict(verdict: str, *notes: tuple[int, str], explanation="Because [1].") -> dict:
    sources = [note(*n) for n in notes]
    return json_message({"verdict": verdict, "explanation": explanation, "sources": sources})


def review(claim_is: str, finding="The page is about another tower.", question="") -> dict:
    return json_message({"finding": finding, "claim_is": claim_is, "question": question})


def steps(claude) -> list[str]:
    """What the models were asked to do, in order."""
    names = {"You pick out": "extract", "You plan how": "plan", "Someone chec": "review"}
    names |= {"You research": "research", "You decide w": "judge"}
    return [names[r["system"][:12]] for r in claude.requests]


async def check(api, auth, text="The tower opened in 1889.") -> dict:
    response = await api.post("/v1/checks/text", json={"text": text}, headers=auth)
    check = await finish(api, auth, response)
    assert check["status"] == "done", check["error"]
    [claim] = check["claims"]
    return claim


async def test_full_workflow_researches_both_sides(api, auth, claude):
    def research(body):
        prompt = body["messages"][0]["content"]
        supporting = "evidence that the claim is true" in prompt
        assert ("- for it" in prompt) == supporting
        assert ("- against it" in prompt) != supporting
        assert body["tools"][0]["max_uses"] == 2
        return found("a.example") if supporting else found("b.example", "a.example")

    claude.research = research
    claude.judge = lambda _: verdict("supported", (1, "true"), (2, "true"), explanation="[1] [2]")
    claim = await check(api, auth)
    assert steps(claude) == ["extract", "plan", "research", "research", "judge", "review"]
    assert claim["verdict"] == "supported"
    # A page that both found is one source.
    assert sorted(s["title"] for s in claim["sources"]) == ["a.example", "b.example"]


async def test_reviewer_can_only_lower_a_verdict(api, auth, claude):
    claude.review = lambda _: review("false")
    claim = await check(api, auth)
    assert claim["verdict"] == "unverified"
    assert "The page is about another tower." in claim["explanation"]

    claude.requests.clear()
    claude.judge = lambda _: verdict("unverified", (1, "unclear"))
    assert (await check(api, auth))["verdict"] == "unverified"
    assert "review" not in steps(claude)


async def test_missing_evidence_is_looked_for_once(api, auth, claude):
    def research(body):
        prompt = body["messages"][0]["content"]
        return found("late.example" if "exactly this: opening day" in prompt else "a.example")

    def judge(body):
        # The new page comes after the ones that were known, under a number of its own.
        if "late.example" in tag("sources", body):
            return verdict("refuted", (1, "unclear"), (2, "false"), explanation="No [2].")
        return verdict("supported", (1, "true"))

    def second_look(body):
        return review(
            "false" if "late.example" in tag("sources", body) else "unclear", "", question
        )

    question = "opening day"
    claude.research, claude.judge, claude.review = research, judge, second_look
    claim = await check(api, auth)
    assert steps(claude)[4:] == ["judge", "review", "research", "judge", "review"]
    assert claim["verdict"] == "refuted"
    assert claim["explanation"] == "No [2]."
    assert [(s["id"], s["title"], s["stance"]) for s in claim["sources"]] == [
        (1, "a.example", "context"),
        (2, "late.example", "contradicts"),
    ]

    # A reviewer who is never satisfied does not keep the search going.
    claude.requests.clear()
    claude.review = lambda _: review("unclear", question="opening day")
    assert (await check(api, auth))["verdict"] == "unverified"
    assert steps(claude).count("review") == 2


@pytest.mark.parametrize(
    ("verdict", "agreeing"),
    [
        ("supported", {"true", "partly"}),
        ("refuted", {"false", "partly"}),
        ("mixed", {"true", "false", "partly"}),
    ],
)
def test_which_reviews_leave_a_verdict_standing(verdict, agreeing):
    answers = {"true", "false", "partly", "unclear"}
    assert {a for a in answers if _agree(verdict, a)} == agreeing


async def test_one_failed_side_does_not_stop_the_other(api, auth, claude):
    def research(body):
        return 500 if "claim is false" in body["messages"][0]["content"] else found("a.example")

    claude.research = research
    claude.judge = lambda _: verdict("supported", (1, "true"))
    assert (await check(api, auth))["verdict"] == "supported"


async def test_auto_takes_a_closer_look_only_when_in_doubt(api, auth, claude, settings):
    settings.workflow = "auto"
    claude.research = lambda _: found("a.example", "b.example")
    claude.judge = lambda _: verdict("supported", (1, "true"), (2, "true"))
    await check(api, auth)
    assert steps(claude) == ["extract", "research", "judge"]

    claude.requests.clear()
    claude.judge = lambda _: verdict("supported", (1, "true"), (2, "false"))
    await check(api, auth)
    assert steps(claude)[:4] == ["extract", "research", "judge", "plan"]


def case(*urls: str) -> _Case:
    case = _Case(Claim(text="X", quote=None), "X")
    pages = [Source(id=n, url=u, title=u, quotes=[f"Q {u}"]) for n, u in enumerate(urls, 1)]
    case.add("", pages)
    return case


@pytest.mark.parametrize(
    ("verdict", "answers", "doubtful"),
    [
        ("supported", ["true", "true", "unclear"], False),
        ("refuted", ["false", "false", "unclear"], False),
        ("supported", ["true", "unclear", "true"], True),  # Two pages of one site
        ("refuted", ["false", "false", "true"], True),
        ("mixed", ["true", "false", "unclear"], True),
        ("unverified", ["unclear", "unclear", "unclear"], True),
        ("supported", ["unclear", "unclear", "unclear"], True),
    ],
)
def test_doubt(verdict, answers, doubtful):
    c = case("https://www.a.example/1", "https://b.example", "https://a.example/2")
    c.judgement = _Judgement(
        verdict=verdict,
        explanation="",
        sources=[note(n, answer) for n, answer in enumerate(answers, 1)],
    )
    assert c.is_doubtful() == doubtful


def test_copies_of_one_text_count_once():
    c = _Case(Claim(text="X", quote=None), "X")
    c.add("As reported [1].", [Source(id=1, url="https://a.x", title="A", quotes=["It is so."])])
    c.add("Again [1].", [Source(id=1, url="https://b.x", title="B", quotes=["It is so"])])
    c.add("New [1].", [Source(id=1, url="https://a.x", title="A", quotes=["It is so.", "More."])])
    assert [(s.url, s.quotes) for s in c.sources] == [("https://a.x", ["It is so.", "More."])]
    assert "Again [1]." in c.for_judge() and "New [1]." in c.for_judge()


async def test_small_models_read_one_source_at_a_time(settings):
    class Small:
        reads_one_by_one = True

        def __init__(self):
            self.read = []

        async def research(self, claim, prompt, *, queries, searches):
            pages = [Source(id=n, url=f"https://{n}.x", title=f"P{n}", quotes=["Q"]) for n in (1,)]
            more = Source(id=2, url="https://2.x", title="P2", quotes=["Other"])
            return "", [*pages, more]

        async def ask(self, system, prompt, schema):
            if schema.__name__ == "_Reading":
                self.read.append(prompt)
                return schema(says="", claim_is="true" if "P2" in prompt else "unclear")
            assert "[1] P1" in prompt and "true" not in prompt  # Not told what was read
            return schema(explanation="Yes [2].", verdict="supported")

    settings.workflow = "simple"
    model, claim = Small(), Claim(text="X", quote=None)

    async def ignore():
        pass

    await FactChecker(model, settings).verify_all([claim], "X", ignore)
    assert len(model.read) == 2
    assert not any("P1" in prompt and "P2" in prompt for prompt in model.read)
    assert (claim.verdict, claim.explanation) == ("supported", "Yes [1].")
    assert [(s.title, s.stance) for s in claim.sources] == [("P2", "supports")]
