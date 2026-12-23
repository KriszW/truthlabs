"""Add a user, give them a new password, or delete them.

    python -m truthlabs.users ada@example.com
    python -m truthlabs.users ada@example.com --delete

A new password signs the user out everywhere. Deleting them also deletes their checks.
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import delete, select

from .auth import hash_password
from .config import Settings
from .db import AuthSession, Base, User, delete_user, make_engine, make_sessionmaker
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


async def remove(settings: Settings, email: str) -> bool:
    """Delete the user. Returns whether there was one."""
    engine = make_engine(settings.database_url)
    try:
        async with make_sessionmaker(engine).begin() as db:
            user_id = await db.scalar(select(User.id).where(User.email == email.lower()))
            if user_id:
                await delete_user(db, user_id)
            return user_id is not None
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m truthlabs.users",
        description="Add a user, or set a new password for one who exists.",
    )
    parser.add_argument("email")
    parser.add_argument("--delete", action="store_true", help="delete the user and their checks")
    args = parser.parse_args()

    if args.delete:
        question = f"Delete {args.email} and all their checks? This cannot be undone. [y/N] "
        if input(question).strip().lower() != "y":
            sys.exit("Nothing was deleted.")
        if not asyncio.run(remove(Settings(), args.email)):
            sys.exit(f"There is no user {args.email}.")
        print(f"Deleted {args.email}.")
        return

    password = getpass.getpass("New password (at least 10 characters): ")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords do not match.")
    try:
        account = SignUp(email=args.email, password=password)
    except ValidationError as exc:
        sys.exit("\n".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors()))
    added = asyncio.run(set_password(Settings(), account))
    print(f"{'Added' if added else 'Changed the password of'} {account.email.lower()}.")


if __name__ == "__main__":
    main()
