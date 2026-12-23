"""Add a user, or give an existing user a new password.

    python -m truthlabs.users ada@example.com

A new password signs the user out everywhere.
"""

import asyncio
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import delete, select

from .auth import hash_password
from .config import Settings
from .db import AuthSession, Base, User, make_engine, make_sessionmaker
from .schemas import SignUp


async def set_password(settings: Settings, account: SignUp) -> bool:
    """Save the password. Returns whether the user is new."""
    engine = make_engine(settings.database_url)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        email = account.email.lower()
        password_hash = hash_password(account.password)
        async with make_sessionmaker(engine).begin() as db:
            user = await db.scalar(select(User).where(User.email == email))
            if user is None:
                db.add(User(email=email, password_hash=password_hash))
                return True
            user.password_hash = password_hash
            await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
            return False
    finally:
        await engine.dispose()


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m truthlabs.users EMAIL")
    password = getpass.getpass("New password (at least 10 characters): ")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords do not match.")
    try:
        account = SignUp(email=sys.argv[1], password=password)
    except ValidationError as exc:
        sys.exit("\n".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors()))
    added = asyncio.run(set_password(Settings(), account))
    print(f"{'Added' if added else 'Changed the password of'} {account.email.lower()}.")


if __name__ == "__main__":
    main()
