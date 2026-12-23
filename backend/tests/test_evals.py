from collections import Counter

import pytest

from evals import run as evals
from truthlabs.claude import ClaudeModel
from truthlabs.schemas import Verdict

from .conftest import claude_client

STATEMENTS = evals.load(evals.STATEMENTS)
VERDICTS = Verdict.__args__


@pytest.fixture
def fake(monkeypatch, claude, settings):
    """Run the evaluation against the stand-in for Claude."""
    monkeypatch.setattr(evals, "make_model", lambda s: ClaudeModel(s, claude_client(claude)))
    return settings


def test_statements_are_well_formed():
    assert len({s["id"] for s in STATEMENTS}) == len({s["claim"] for s in STATEMENTS})
    for s in STATEMENTS:
        assert set(s) == {"id", "claim", "expected", "why"}
        assert s["expected"] and set(s["expected"]) <= set(VERDICTS), s["id"]
        assert s["why"], s["id"]


def test_the_same_answer_every_time_does_not_score_well():
    for verdict in VERDICTS:
        right = sum(evals.grade(verdict, s["expected"]) == "right" for s in STATEMENTS)
        assert right <= len(STATEMENTS) / 2, verdict


def test_grades():
    assert all(evals.grade(s["expected"][0], s["expected"]) == "right" for s in STATEMENTS)
    assert evals.grade("unverified", ["refuted"]) == "unsure"
    assert evals.grade("supported", ["unverified"]) == "wrong"


def test_sample_is_spread_over_the_categories():
    chosen = evals.sample(STATEMENTS, 10)
    assert len(chosen) == 10
    assert len({s["id"].rpartition("-")[0] for s in chosen}) >= 8
    assert evals.sample(STATEMENTS, 999) == STATEMENTS


def test_likely_range():
    assert evals.likely_range(8, 10) == pytest.approx((0.490, 0.943), abs=0.001)
    assert evals.likely_range(0, 80)[0] == 0


def test_cost():
    usage = {"input_tokens": 100_000, "output_tokens": 10_000, "searches": 4}
    assert evals.cost("claude-opus-5-6", usage) == pytest.approx(0.40 + 0.20 + 0.04)
    assert evals.cost("qwen3:8b", usage) is None


async def test_results_are_saved_and_outages_are_not(fake, claude, tmp_path, capsys):
    judge, out = claude.judge, tmp_path / "results" / "out.jsonl"
    todo = [
        {"id": "a-1", "claim": "Water is wet.", "expected": ["supported"], "why": "It is"},
        {"id": "a-2", "claim": "The moon is cheese.", "expected": ["supported"], "why": "No"},
        {"id": "b-1", "claim": "A secret.", "expected": ["refuted"], "why": "Unknown"},
        {"id": "b-2", "claim": "Broken.", "expected": ["supported"], "why": "Fails"},
    ]
    claude.judge = lambda body: 500 if "Broken" in str(body["messages"]) else judge(body)
    assert await evals.run(todo, fake, out) == 1

    results = {r["id"]: r for r in evals.load(out)}
    assert {i: r["grade"] for i, r in results.items()} == {
        "a-1": "right",
        "a-2": "wrong",
        "b-1": "unsure",
    }
    assert results["a-1"]["usage"]["requests"] == 2
    evals.show(list(results.values()), todo)
    evals.compare(list(results.values()), [{**results["a-1"], "grade": "wrong"}])
    evals.compare(list(results.values()), [])
    shown = capsys.readouterr().out
    assert "WRONG: The moon is cheese." in shown
    assert "wrong -> right: Water is wet." in shown


def test_a_second_run_only_checks_what_is_missing(monkeypatch, tmp_path, capsys):
    out, checked = tmp_path / "out.jsonl", Counter()

    async def check(statement, settings):
        checked[statement["id"]] += 1
        if checked.total() == 3:
            raise evals.ServiceError("Down")
        graded = {"verdict": statement["expected"][0], "grade": "right", "explanation": ""}
        more = {"seconds": 1, "usage": {}, "sources": [], "model": settings.model}
        return {**statement, **graded, **more}

    monkeypatch.setattr(evals, "check", check)
    monkeypatch.setattr("sys.argv", ["run", "--sample", "6", "--yes", "--out", str(out)])
    assert evals.main() == 1
    assert evals.main() == 0
    assert sorted(checked.values()) == [1] * 5 + [2]
    assert len(evals.load(out)) == 6
    assert "6 statements" in capsys.readouterr().out


def test_nothing_is_spent_without_a_yes(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["run", "--out", str(tmp_path / "out.jsonl")])
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr(evals, "check", lambda *_: pytest.fail("checked anyway"))
    assert evals.main() == 1
