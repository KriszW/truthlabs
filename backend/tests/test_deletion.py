import asyncio

import pytest
from sqlalchemy import func, select

from truthlabs.db import AuthSession, Base, Check, RateWindow, User

from .conftest import PASSWORD, finish, sign_up


async def start_and_finish(api, auth) -> str:
    response = await api.post("/v1/checks/text", json={"text": "Cheese."}, headers=auth)
    return (await finish(api, auth, response))["id"]


async def ids(api, auth) -> list[str]:
    return [c["id"] for c in (await api.get("/v1/checks", headers=auth)).json()]


async def test_delete_one_check(api, auth):
    first, second = await start_and_finish(api, auth), await start_and_finish(api, auth)
    assert (await api.delete(f"/v1/checks/{first}", headers=auth)).status_code == 204
    assert await ids(api, auth) == [second]
    assert (await api.get(f"/v1/checks/{first}", headers=auth)).status_code == 404
    assert (await api.delete(f"/v1/checks/{first}", headers=auth)).status_code == 404


async def test_nobody_can_delete_the_checks_of_others(api, auth):
    check = await start_and_finish(api, auth)
    other = await sign_up(api, "eve@example.com")
    assert (await api.delete(f"/v1/checks/{check}", headers=other)).status_code == 404
    assert (await api.delete("/v1/checks", headers=other)).status_code == 204
    body = {"password": PASSWORD}
    assert (await api.post("/v1/me/delete", json=body, headers=other)).status_code == 204
    assert await ids(api, auth) == [check]


@pytest.mark.parametrize("what", ["check", "checks", "account"])
async def test_deleting_stops_running_checks(app, api, auth, monkeypatch, what):
    started, stopped = asyncio.Event(), asyncio.Event()

    async def find_claims(_):
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()

    monkeypatch.setattr(app.state.runner._checker, "find_claims", find_claims)
    response = await api.post("/v1/checks/text", json={"text": "Cheese."}, headers=auth)
    await asyncio.wait_for(started.wait(), 5)

    if what == "account":
        gone = await api.post("/v1/me/delete", json={"password": PASSWORD}, headers=auth)
    else:
        path = f"/v1/checks/{response.json()['id']}" if what == "check" else "/v1/checks"
        gone = await api.delete(path, headers=auth)
    assert gone.status_code == 204
    assert stopped.is_set()
    async with app.state.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Check)) == 0


async def test_deleting_checks_does_not_give_back_allowance(api, auth):
    await start_and_finish(api, auth)
    await api.delete("/v1/checks", headers=auth)
    limits = (await api.get("/v1/me", headers=auth)).json()["limits"]
    assert limits["text"]["remaining"] == 2


async def test_delete_account_leaves_nothing_behind(app, api, auth):
    await start_and_finish(api, auth)
    body = {"password": PASSWORD}
    assert (await api.post("/v1/me/delete", json=body, headers=auth)).status_code == 204
    assert (await api.get("/v1/me", headers=auth)).status_code == 401
    # A new kind of table must be added to `delete_user` if it holds user data.
    assert set(Base.metadata.tables) == {"users", "auth_sessions", "rate_windows", "checks"}
    async with app.state.sessions() as db:
        for table in (User, AuthSession, Check):
            assert await db.scalar(select(func.count()).select_from(table)) == 0
        assert all(key.startswith("sign") for key in await db.scalars(select(RateWindow.key)))
    await sign_up(api)  # The email is free again.


async def test_delete_account_needs_the_password(api, auth):
    codes = [
        (await api.post("/v1/me/delete", json={"password": "wrong"}, headers=auth)).status_code
        for _ in range(5)
    ]
    assert codes == [403] * 4 + [429]
    assert (await api.get("/v1/me", headers=auth)).status_code == 200


async def test_expired_windows_of_other_addresses_are_removed(app, api):
    async with app.state.sessions.begin() as db:
        db.add(RateWindow(key="signup:203.0.113.9", window_start=0, count=1))
    await sign_up(api)
    async with app.state.sessions() as db:
        assert await db.get(RateWindow, ("signup:203.0.113.9", 0)) is None
