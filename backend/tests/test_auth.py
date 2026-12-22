import pytest
from sqlalchemy import select, update

from truthlabs.db import AuthSession, User

from .conftest import PASSWORD, sign_up


async def test_sign_in_and_out(api, auth):
    # Emails are not case sensitive.
    response = await api.post(
        "/v1/auth/signin", json={"email": "ADA@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    second = {"Authorization": f"Bearer {response.json()['token']}"}
    assert (await api.get("/v1/me", headers=second)).json()["email"] == "ada@example.com"

    assert (await api.post("/v1/auth/signout", headers=second)).status_code == 204
    assert (await api.get("/v1/me", headers=second)).status_code == 401
    # Other devices stay signed in.
    assert (await api.get("/v1/me", headers=auth)).status_code == 200


@pytest.mark.parametrize("email", ["ada@example.com", "nobody@example.com"])
async def test_wrong_password_and_unknown_email_look_the_same(api, auth, email):
    response = await api.post("/v1/auth/signin", json={"email": email, "password": "wrong"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Email or password is incorrect."


async def test_email_can_only_be_used_once(api, auth):
    response = await api.post(
        "/v1/auth/signup", json={"email": "Ada@Example.com", "password": PASSWORD}
    )
    assert response.status_code == 409


async def test_short_password_is_refused(api):
    response = await api.post("/v1/auth/signup", json={"email": "a@example.com", "password": "abc"})
    assert response.status_code == 422


async def test_secrets_are_stored_hashed(app, api, auth):
    token = auth["Authorization"].removeprefix("Bearer ")
    async with app.state.sessions() as db:
        assert (await db.scalar(select(User.password_hash))).startswith("$argon2id$")
        assert await db.scalar(select(AuthSession.token_hash)) != token


async def test_expired_session_is_refused(app, api, auth):
    async with app.state.sessions.begin() as db:
        await db.execute(update(AuthSession).values(expires_at=1))
    assert (await api.get("/v1/me", headers=auth)).status_code == 401


async def test_password_guessing_is_limited(api, auth):
    body = {"email": "ada@example.com", "password": "wrong"}
    codes = [(await api.post("/v1/auth/signin", json=body)).status_code for _ in range(6)]
    assert codes == [401] * 4 + [429] * 2


async def test_sign_ups_are_limited(api):
    for n in range(3):
        await sign_up(api, f"user{n}@example.com")
    response = await api.post(
        "/v1/auth/signup", json={"email": "more@example.com", "password": PASSWORD}
    )
    assert response.status_code == 429


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v1/me"),
        ("GET", "/v1/checks"),
        ("GET", "/v1/checks/abc"),
        ("POST", "/v1/checks/text"),
        ("POST", "/v1/checks/audio"),
        ("POST", "/v1/auth/signout"),
    ],
)
async def test_everything_else_needs_sign_in(api, method, path):
    for headers in ({}, {"Authorization": "Bearer nope"}):
        body = {"files": {"file": b"x"}} if path.endswith("audio") else {"json": {"text": "x"}}
        response = await api.request(
            method, path, headers=headers, **(body if method == "POST" else {})
        )
        assert response.status_code == 401
