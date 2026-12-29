from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core import sessions
from app.core.providers import KeyRing
from app.core.sessions import (
    LINK_LENGTH,
    LONGEST_SESSION,
    SESSION_LENGTH,
    SessionRejectedError,
    SessionSigner,
)
from app.core.settings import SettingsStore
from app.main import create_app
from tests.conftest import LocalClient

TOKEN = "a-token-only-for-tests"
START = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


class Clock:
    """Moves the time that new sessions start from."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = datetime.now(UTC)
        monkeypatch.setattr(sessions, "_now", lambda: self.now)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


@pytest.fixture
def signer() -> SessionSigner:
    return SessionSigner(SecretStr(TOKEN))


@pytest.fixture
def client(store: SettingsStore) -> TestClient:
    return LocalClient(make_app(store, TOKEN))


def make_app(store: SettingsStore, api_token: str) -> FastAPI:
    return create_app(store, SecretStr(api_token), KeyRing({}))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def error_code(client: TestClient, token: str) -> str:
    response = client.get("/api/v1/status", headers=bearer(token))
    assert response.status_code == 401
    code: str = response.json()["error"]["code"]
    return code


def test_sign_in_gives_a_session_that_opens_the_api(client: TestClient) -> None:
    response = client.post("/api/v1/session", json={"api_token": TOKEN})

    assert response.status_code == 200
    session = response.json()
    assert session["token_type"] == "bearer"
    assert 86_390 <= session["expires_in"] <= 86_400
    opened = client.get("/api/v1/status", headers=bearer(session["access_token"]))
    assert opened.status_code == 200


@pytest.mark.parametrize("typed", ["wrong", "", TOKEN + " ", TOKEN.upper(), "पास"])
def test_wrong_api_token_cannot_sign_in(client: TestClient, typed: str) -> None:
    response = client.post("/api/v1/session", json={"api_token": typed})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_rejected"


def test_malformed_sign_in_does_not_repeat_the_token(client: TestClient) -> None:
    for body in ({"token": TOKEN}, {"api_token": [TOKEN]}, {"api_token": TOKEN * 100}):
        response = client.post("/api/v1/session", json=body)

        assert response.status_code == 422
        assert TOKEN not in response.text


def test_session_holds_no_secret(signer: SessionSigner) -> None:
    session = signer.sign_in(TOKEN)
    claims = jwt.decode(session.token.get_secret_value(), options={"verify_signature": False})

    assert set(claims) == {"iss", "iat", "exp", "auth_time"}
    assert session.token.get_secret_value() not in repr(session)


def test_changed_or_forged_session_is_refused(client: TestClient, signer: SessionSigner) -> None:
    real = signer.sign_in(TOKEN).token.get_secret_value()
    head, body, signature = real.split(".")
    claims = jwt.decode(real, options={"verify_signature": False})
    longer = {**claims, "exp": claims["exp"] + 999_999}
    other_key = "another-key-that-is-long-enough-to-use"
    forged = [
        f"{head}.{body}.{signature[::-1]}",
        f"{head}.{jwt.encode(longer, other_key).split('.')[1]}.{signature}",
        jwt.encode(longer, other_key, algorithm="HS256"),
        jwt.encode(longer, None, algorithm="none"),
        jwt.encode(longer, TOKEN * 2, algorithm="HS256"),
    ]

    assert [error_code(client, token) for token in forged] == ["token_rejected"] * len(forged)


@pytest.mark.parametrize("change", [{"iss": "other"}, {"exp": None}, {"auth_time": None}])
def test_session_needs_every_claim(signer: SessionSigner, change: dict[str, object]) -> None:
    real = signer.sign_in(TOKEN).token.get_secret_value()
    claims = {**jwt.decode(real, options={"verify_signature": False}), **change}
    claims = {name: value for name, value in claims.items() if value is not None}

    with pytest.raises(SessionRejectedError):
        signer.check(jwt.encode(claims, signer._key, algorithm="HS256"))


def test_session_ends_and_says_so(client: TestClient, signer: SessionSigner, clock: Clock) -> None:
    clock.now -= SESSION_LENGTH + timedelta(seconds=5)
    ended = signer.sign_in(TOKEN).token.get_secret_value()

    assert error_code(client, ended) == "session_expired"
    assert client.post("/api/v1/session/renew", headers=bearer(ended)).status_code == 401


def test_session_survives_a_restart_but_not_a_new_api_token(store: SettingsStore) -> None:
    before = SessionSigner(SecretStr(TOKEN)).sign_in(TOKEN).token.get_secret_value()

    restarted = LocalClient(make_app(store, TOKEN))
    assert restarted.get("/api/v1/status", headers=bearer(before)).status_code == 200
    assert error_code(LocalClient(make_app(store, "a-new-api-token-for-tests")), before) == (
        "token_rejected"
    )


def test_renewing_extends_the_session_up_to_a_limit(signer: SessionSigner, clock: Clock) -> None:
    clock.now = START
    session = signer.sign_in(TOKEN)

    clock.now = START + timedelta(hours=12)
    assert signer.renew(session).expires_at == START + timedelta(hours=36)

    clock.now = START + timedelta(days=6, hours=20)
    renewed = signer.renew(session)
    assert renewed.expires_at == START + LONGEST_SESSION
    assert renewed.signed_in_at == START


def test_renew_route_gives_a_working_session(client: TestClient, signer: SessionSigner) -> None:
    old = signer.sign_in(TOKEN).token.get_secret_value()
    response = client.post("/api/v1/session/renew", headers=bearer(old))

    assert response.status_code == 200
    new = response.json()["access_token"]
    assert client.get("/api/v1/status", headers=bearer(new)).status_code == 200


def use_link(client: TestClient, code: str) -> tuple[int, str]:
    response = client.post("/api/v1/session/link", json={"code": code})
    answer = response.json()
    token: str = answer["error"]["code"] if "error" in answer else answer["access_token"]
    return response.status_code, token


def test_link_signs_in_once(client: TestClient, signer: SessionSigner) -> None:
    # The command and the server are two programs, so each has its own signer.
    code = signer.create_link_code()

    status, session = use_link(client, code)
    assert status == 200
    assert client.get("/api/v1/status", headers=bearer(session)).status_code == 200
    assert use_link(client, code) == (401, "link_rejected")
    assert use_link(client, signer.create_link_code())[0] == 200


def test_link_ends_after_a_minute(client: TestClient, signer: SessionSigner, clock: Clock) -> None:
    clock.now -= LINK_LENGTH + timedelta(seconds=5)

    assert use_link(client, signer.create_link_code()) == (401, "link_rejected")


def test_link_codes_and_sessions_cannot_be_swapped(
    client: TestClient, signer: SessionSigner
) -> None:
    session = signer.sign_in(TOKEN).token.get_secret_value()
    other = SessionSigner(SecretStr("another-api-token-for-tests"))

    assert error_code(client, signer.create_link_code()) == "token_rejected"
    for wrong in (session, TOKEN, "", other.create_link_code()):
        assert use_link(client, wrong) == (401, "link_rejected")
