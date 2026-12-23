import time
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import async_sessionmaker

from .db import RateWindow


@dataclass(frozen=True)
class Limit:
    name: str
    max_uses: int
    window_seconds: int


@dataclass(frozen=True)
class Usage:
    limit: int
    remaining: int
    resets_at: float


@dataclass(frozen=True)
class Ticket:
    """One counted use. Pass it to `refund` if the work failed through no fault of the user."""

    key: str
    window_start: int
    amount: int = 1


class RateLimiter:
    """Fixed-window counters kept in the database, so they survive restarts.

    Counting is a single conditional upsert. Parallel requests therefore cannot slip past the
    limit between a read and a write.
    """

    def __init__(self, sessions: async_sessionmaker):
        self._sessions = sessions

    async def consume(self, limit: Limit, subject: str, message: str, amount: int = 1) -> Ticket:
        """Count a use, or refuse it with a 429 if `amount` more would pass the limit."""
        now = time.time()
        start = int(now // limit.window_seconds) * limit.window_seconds
        key = f"{limit.name}:{subject}"
        async with self._sessions.begin() as db:
            dialect = {"sqlite": sqlite, "postgresql": postgresql}[db.bind.dialect.name]
            counted = amount <= limit.max_uses and await db.scalar(
                dialect.insert(RateWindow)
                .values(key=key, window_start=start, count=amount)
                .on_conflict_do_update(
                    index_elements=[RateWindow.key, RateWindow.window_start],
                    set_={"count": RateWindow.count + amount},
                    where=RateWindow.count <= limit.max_uses - amount,
                )
                .returning(RateWindow.count)
            )
            await db.execute(
                # Everyone's old windows, so that no IP address is kept longer than needed.
                delete(RateWindow).where(
                    RateWindow.key.startswith(f"{limit.name}:"), RateWindow.window_start < start
                )
            )
        if not counted:
            retry_after = max(1, int(start + limit.window_seconds - now) + 1)
            raise HTTPException(429, message, headers={"Retry-After": str(retry_after)})
        return Ticket(key, start, amount)

    async def refund(self, ticket: Ticket) -> None:
        async with self._sessions.begin() as db:
            await db.execute(
                update(RateWindow)
                .where(
                    RateWindow.key == ticket.key,
                    RateWindow.window_start == ticket.window_start,
                    RateWindow.count >= ticket.amount,
                )
                .values(count=RateWindow.count - ticket.amount)
            )

    async def usage(self, limit: Limit, subject: str) -> Usage:
        start = int(time.time() // limit.window_seconds) * limit.window_seconds
        async with self._sessions() as db:
            count = await db.scalar(
                select(RateWindow.count).where(
                    RateWindow.key == f"{limit.name}:{subject}", RateWindow.window_start == start
                )
            )
        return Usage(
            limit.max_uses, max(0, limit.max_uses - (count or 0)), start + limit.window_seconds
        )
