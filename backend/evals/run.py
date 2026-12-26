"""Measure how often verdicts are right, on statements with known answers.

    uv run --env-file .env python -m evals.run --sample 8     # a quick, cheap look
    uv run --env-file .env python -m evals.run                # all of them
    uv run python -m evals.run --show NEW.jsonl --compare OLD.jsonl

With Claude this uses your API key and costs money. Every result is saved as soon as it is there. If
a run stops, the same command goes on where it left off. On another day, name the file with --out.
"""

import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from math import sqrt
from pathlib import Path

from truthlabs.config import Settings
from truthlabs.errors import ServiceError
from truthlabs.factcheck import FactChecker
from truthlabs.main import make_model
from truthlabs.schemas import Claim

HERE = Path(__file__).parent
STATEMENTS = HERE / "statements.jsonl"
RESULTS = HERE / "results"
TIMEOUT = 30 * 60

# US dollars per million tokens: input, output, cache read. Writing to the cache costs 1.25 x input.
# As of December 2026: https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-6": (4, 20, 0.20),
    "claude-sonnet-5-6": (2, 10, 0.10),
}
PRICE_PER_SEARCH = 0.01


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def grade(verdict: str, expected: list[str]) -> str:
    """`unsure` is a safe answer that could have been better. `wrong` misleads people."""
    if verdict in expected:
        return "right"
    return "unsure" if verdict == "unverified" else "wrong"


def sample(statements: list[dict], count: int) -> list[dict]:
    """Take `count` statements, spread evenly over the file and so over the categories."""
    count = min(count, len(statements))
    return [statements[i * len(statements) // count] for i in range(count)]


def likely_range(hits: int, total: int) -> tuple[float, float]:
    """The 95% Wilson interval of a share: where it would likely be with endless statements."""
    z, p = 1.96, hits / total
    middle = p + z * z / (2 * total)
    spread = z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0, (middle - spread) / scale), min(1, (middle + spread) / scale)


def cost(model: str, usage: dict) -> float | None:
    if model not in PRICES:
        return None
    paid_in, paid_out, paid_read = PRICES[model]
    tokens = (
        usage.get("input_tokens", 0) * paid_in
        + usage.get("cache_write_tokens", 0) * paid_in * 1.25
        + usage.get("cache_read_tokens", 0) * paid_read
        + usage.get("output_tokens", 0) * paid_out
    )
    return tokens / 1_000_000 + usage.get("searches", 0) * PRICE_PER_SEARCH


async def check(statement: dict, settings: Settings) -> dict:
    """Run one statement through the same code as the server. Raises ServiceError."""
    model = make_model(settings)  # One each, to know what every statement used
    claim = Claim(text=statement["claim"], quote=statement["claim"])
    started = time.monotonic()

    async def ignore() -> None: ...

    try:
        async with asyncio.timeout(TIMEOUT):
            await FactChecker(model, settings).verify_all([claim], claim.text, ignore)
    except TimeoutError as exc:
        raise ServiceError(f"No verdict after {TIMEOUT // 60} minutes") from exc
    finally:
        await model.close()
    return {
        "id": statement["id"],
        "claim": claim.text,
        "expected": statement["expected"],
        "verdict": claim.verdict,
        "grade": grade(claim.verdict, statement["expected"]),
        "explanation": claim.explanation,
        "sources": [s.model_dump() for s in claim.sources],
        "seconds": round(time.monotonic() - started, 1),
        "usage": dict(model.usage),
        "model": settings.model,
    }


async def run(todo: list[dict], settings: Settings, out: Path) -> int:
    """Check the statements, and save each result at once. Returns how many failed."""
    slots = asyncio.Semaphore(settings.max_parallel_claims)
    failed = finished = 0

    async def one(statement: dict) -> None:
        nonlocal failed, finished
        async with slots:
            try:
                result = await check(statement, settings)
            except ServiceError as exc:
                # An outage says nothing about the verdicts, so it is not saved as one.
                failed += 1
                text = f"FAILED  {exc}"
            else:
                with out.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(result, ensure_ascii=False) + "\n")
                text = f"{result['grade']:<7} {result['verdict']}"
        finished += 1
        print(f"[{finished}/{len(todo)}] {text}: {statement['claim'][:70]}", flush=True)

    out.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.gather(*(one(statement) for statement in todo))
    return failed


def show(results: list[dict], statements: list[dict]) -> None:
    total = len(results)
    if not total:
        return print("No results yet.")
    order = [s["id"] for s in statements]
    results = sorted(results, key=lambda r: order.index(r["id"]) if r["id"] in order else -1)
    grades = Counter(r["grade"] for r in results)
    print(f"\n{results[0]['model']}, {total} statements")
    for name, meaning in (
        ("right", "an accepted verdict"),
        ("wrong", "a misleading verdict"),
        ("unsure", '"unverified", although there is an answer'),
    ):
        low, high = likely_range(grades[name], total)
        share = f"{grades[name] / total:.0%}"
        print(
            f"  {name:<7}{grades[name]:>3}  {share:>4}  likely {low:.0%} to {high:.0%}  {meaning}"
        )

    print(f"\n  {'':<14}right  wrong  unsure")
    for category in dict.fromkeys(s["id"].rpartition("-")[0] for s in statements):
        count = Counter(r["grade"] for r in results if r["id"].rpartition("-")[0] == category)
        if count:
            print(f"  {category:<14}{count['right']:>5}{count['wrong']:>7}{count['unsure']:>8}")

    why = {s["id"]: s["why"] for s in statements}
    for name in ("wrong", "unsure"):
        for r in (r for r in results if r["grade"] == name):
            print(f"\n{name.upper()}: {r['claim']}  ({r['id']})")
            print(f"  Verdict {r['verdict']}, expected {' or '.join(r['expected'])}")
            print(f"  Known: {why.get(r['id'], '')}")
            print(f"  Explanation: {r['explanation']}")

    used = sum((Counter(r["usage"]) for r in results), Counter())
    seconds = statistics.median(r["seconds"] for r in results)
    print(f"\n{seconds:.0f} seconds per statement (median), {used['searches']} searches,")
    print(f"{used['input_tokens']:,} tokens in and {used['output_tokens']:,} out")
    dollars = cost(results[0]["model"], used)
    if dollars is not None:
        print(f"About ${dollars:.2f}", end="")
        everything = len(statements)
        if total < everything:
            print(
                f". All {everything} statements: about ${dollars / total * everything:.2f}", end=""
            )
        print()


def compare(new: list[dict], old: list[dict]) -> None:
    before = {r["id"]: r for r in old}
    both = [(before[r["id"]], r) for r in new if r["id"] in before]
    if not both:
        return print("\nNo statement is in both files, so there is nothing to compare.")
    print(f"\nCompared with {old[0]['model']}: {len(both)} statements in both")
    for name in ("right", "wrong", "unsure"):
        was, now = (sum(r["grade"] == name for r in side) for side in zip(*both, strict=True))
        print(f"  {name:<7}{was:>3} -> {now}")
    for was, now in both:
        if was["grade"] != now["grade"]:
            print(f"  {was['grade']} -> {now['grade']}: {now['claim'][:80]}")
    print("Verdicts vary from run to run. A difference of a few statements can be chance.")


def version() -> str:
    """The commit that is measured, so that results of different code are never mixed."""

    def git(*args: str) -> str:
        command = ["git", "-C", str(HERE), *args]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()

    try:
        return git("rev-parse", "--short", "HEAD") + (
            "-changed"
            if git("status", "--porcelain", "--", "../truthlabs", STATEMENTS.name)
            else ""
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=int, metavar="N", help="check only N, spread evenly")
    parser.add_argument("--category", help="check only one category, such as quotes")
    parser.add_argument("--part", metavar="K/N", help="check only part K of N, to share the work")
    parser.add_argument("--out", type=Path, help="file to save the results in, or to go on with")
    parser.add_argument("--show", type=Path, metavar="FILE", help="show saved results, run nothing")
    parser.add_argument("--compare", type=Path, metavar="FILE", help="compare with saved results")
    parser.add_argument("--yes", action="store_true", help="do not ask before spending money")
    args = parser.parse_args()
    if args.sample is not None and args.sample < 1:
        parser.error("--sample must be at least 1")

    statements = load(STATEMENTS)
    failed = 0
    if args.show:
        results = load(args.show)
    else:
        chosen = [
            s for s in statements if args.category in (None, s["id"].rpartition("-")[0])
        ] or parser.error(f"there is no category {args.category}")
        chosen = sample(chosen, args.sample) if args.sample else chosen
        if args.part:
            k, n = map(int, args.part.split("/"))
            chosen = chosen[k - 1 :: n]
        settings = Settings()
        name = settings.model.replace("/", "_").replace(":", "_")
        out = args.out or RESULTS / f"{datetime.now(UTC):%Y-%m-%d}-{name}-{version()}.jsonl"
        results = load(out) if out.exists() else []
        if any(r["model"] != settings.model for r in results):
            parser.error(f"{out} has results of another model")
        done = {r["id"] for r in results}
        todo = [s for s in chosen if s["id"] not in done]
        print(f"{len(todo)} statements to check with {settings.model}. Results: {out}")
        if todo and not settings.local_llm_url and not args.yes:
            print("This uses your Claude API key and costs money. Try --sample 8 first.")
            if input("Go on? [y/N] ").strip().lower() != "y":
                return 1
        failed = asyncio.run(run(todo, settings, out))
        results = load(out) if out.exists() else []

    show(results, statements)
    if args.compare:
        compare(results, load(args.compare))
    if failed:
        print(
            f"\n{failed} could not be checked. They are not counted. Run this again to retry them."
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
