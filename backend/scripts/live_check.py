"""Fact-check a few statements with the real model and compare with the known answers.

    uv run --env-file .env python scripts/live_check.py

With Claude, this uses your API key and costs money. Pass your own text to check that instead:

    uv run --env-file .env python scripts/live_check.py "Text to check."
"""

import asyncio
import sys
import time

from truthlabs.config import Settings
from truthlabs.errors import ServiceError
from truthlabs.factcheck import FactChecker
from truthlabs.main import make_model

# Each statement, with the verdicts that a good fact-checker could reach.
KNOWN = [
    ("The Eiffel Tower was completed in 1889.", {"supported"}),
    ("The Great Wall of China is visible to the naked eye from the Moon.", {"refuted"}),
    ("Marie Curie won the Nobel Prize in Physics three times.", {"refuted"}),
    ("In 1997 a baker in Ohio secretly buried nine blue spoons.", {"unverified"}),
]


async def main() -> int:
    custom = " ".join(sys.argv[1:])
    text = custom or " ".join(statement for statement, _ in KNOWN)
    started = time.monotonic()

    async def on_update() -> None:
        print(".", end="", flush=True)

    settings = Settings()
    model = make_model(settings)
    checker = FactChecker(model, settings)
    try:
        claims, omitted = await checker.find_claims(text)
        await checker.verify_all(claims, text, on_update)
    except ServiceError as exc:
        print(f"\nFailed: {exc}\nCause: {exc.__cause__!r}")
        return 1
    finally:
        await model.close()

    expected = {} if custom else dict(KNOWN)
    wrong = 0
    for claim in claims:
        print(f"\n\n{(claim.verdict or claim.status).upper()}: {claim.text}")
        # The quote may leave out the final full stop.
        statement = next((s for s in expected if claim.quote and claim.quote in s), None)
        allowed = expected.pop(statement, None)
        if allowed and claim.verdict not in allowed:
            wrong += 1
            print(f"  >> Expected {' or '.join(allowed)}")
        print(f"  {claim.explanation}")
        for source in claim.sources:
            print(f"  [{source.id}] {source.stance}: {source.title}\n      {source.url}")
            for quote in source.quotes:
                print(f'      "{quote}"')

    print(f"\n{len(claims)} claims, {omitted} left out, {time.monotonic() - started:.0f} seconds")
    for statement in expected:
        wrong += 1
        print(f">> Not picked out as a claim: {statement}")
    if not custom:
        print("Every verdict was as expected." if not wrong else f"{wrong} not as expected.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
