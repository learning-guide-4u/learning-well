import socket
from datetime import UTC, date, datetime, timedelta
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

import pytest
import uvicorn
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app import cli
from app.api import protection
from app.api.protection import MOST_BODY_BYTES, ApiVersion
from app.core.observability import latest_runs
from app.core.settings import SettingsStore
from tests.conftest import LocalClient, sign_in

RECORDS = "/api/v1/records"
TODAY = datetime.now(UTC).date()


def task(number: int) -> dict[str, object]:
    record = {"kind": "task", "title": f"Task {number}"}
    return {"save_id": str(uuid5(NAMESPACE_URL, str(number))), "record": record}


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Stops the time, so that no new requests are allowed until a test moves it."""
    now = [monotonic() + 1]
    monkeypatch.setattr(protection, "monotonic", lambda: now[0])
    return now


def ending(ends_on: date) -> list[ApiVersion]:
    return [ApiVersion("v1", "v2", ends_on - timedelta(days=200), ends_on), ApiVersion("v2")]


@pytest.mark.parametrize(
    "host",
    ["evil.example", "192.168.1.20:8000", "127.0.0.1.evil.example", "localhost.evil.example:80"],
)
@pytest.mark.parametrize("path", ["/health", "/docs", "/api/versions", "/api/v1/status"])
def test_request_for_another_address_is_refused(client: TestClient, host: str, path: str) -> None:
    response = client.get(path, headers={"Host": host})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "wrong_address"
    assert host not in response.text


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "LOCALHOST", "[::1]:8000"])
def test_request_for_this_computer_is_answered(client: TestClient, host: str) -> None:
    assert client.get("/api/v1/status", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("http://127.0.0.1:5173", 201),  # The client.
        ("http://127.0.0.1:8000", 201),  # Lumi's own documentation page.
        ("https://evil.example", 403),
        ("http://127.0.0.1:9999", 403),
        ("null", 403),
    ],
)
def test_other_websites_cannot_change_anything(
    client: TestClient, origin: str, status: int
) -> None:
    response = client.post(RECORDS, json=task(1), headers={"Origin": origin})

    assert response.status_code == status
    saved = client.get(RECORDS, params={"kind": "task"}).json()["items"]
    assert len(saved) == (status == 201)


def test_program_listens_on_this_computer_only(
    store: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli.HOST == "127.0.0.1"
    config = uvicorn.Config(FastAPI(), host=cli.HOST, port=0)
    listening = config.bind_socket()
    listening.listen()
    port = listening.getsockname()[1]
    try:
        with socket.socket() as same:
            same.settimeout(2)
            assert same.connect_ex(("127.0.0.1", port)) == 0
        # Another address of this same computer, as a neighbour on the network would use.
        with socket.socket() as other:
            other.settimeout(1)
            assert other.connect_ex(("127.0.0.2", port)) != 0
    finally:
        listening.close()


def test_too_large_request_is_refused_and_not_saved(client: TestClient) -> None:
    body = task(1) | {"padding": "x" * MOST_BODY_BYTES}

    response = client.post(RECORDS, json=body)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_large"
    assert "5 MB" in response.json()["error"]["message"]
    assert client.get(RECORDS, params={"kind": "task"}).json()["items"] == []


@pytest.mark.parametrize("length", ["-1", "5e3", "²", "9" * 5000, ""])
def test_strange_length_is_refused(client: TestClient, length: str) -> None:
    headers = {b"Content-Length": length.encode()}

    assert client.post(RECORDS, content=b"{}", headers=headers).status_code == 413


def test_request_without_its_length_is_refused(client: TestClient) -> None:
    response = client.post(RECORDS, content=iter([b"{", b"}"]))

    assert response.status_code == 411


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"null",
        b"[]",
        b'{"save_id": NaN}',
        b"\xff\xfe",
        b"[" * 100_000,
        b'{"a":' * 50_000,
    ],
)
def test_malformed_body_is_refused_politely(client: TestClient, body: bytes) -> None:
    headers = {"Content-Type": "application/json"}
    response = client.post(RECORDS, content=body, headers=headers)

    assert response.status_code in (400, 422)
    assert response.json()["error"]["code"] in ("refused", "invalid_input")


def test_flood_is_slowed_down_and_continues_later(client: TestClient, clock: list[float]) -> None:
    answers = [client.get("/api/v1/status") for _ in range(205)]

    assert [answer.status_code for answer in answers] == [200] * 200 + [429] * 5
    refused = answers[-1]
    assert refused.headers["Retry-After"] == "1"
    assert refused.json()["error"]["code"] == "too_many_requests"
    clock[0] += 1
    assert [client.get("/api/v1/status").status_code for _ in range(21)] == [200] * 20 + [429]


def test_refused_requests_do_not_fill_the_record(
    client: TestClient, store: SettingsStore, clock: list[float]
) -> None:
    folder = store.current.data_folder
    for _ in range(200):
        client.get("/api/v1/status")
    before = len(latest_runs(folder, 1000))
    for _ in range(50):
        client.get("/api/v1/status")

    assert len(latest_runs(folder, 1000)) == before


def test_busy_script_does_not_block_the_browser(
    app: FastAPI, client: TestClient, clock: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    earlier = datetime.now(UTC) - timedelta(minutes=1)
    monkeypatch.setattr("app.core.sessions._now", lambda: earlier)
    script = LocalClient(app, headers=sign_in(app))
    while script.get("/api/v1/status").status_code == 200:
        pass

    assert client.get("/api/v1/status").status_code == 200


def test_guessing_tokens_is_slowed_down(
    app: FastAPI, client: TestClient, clock: list[float]
) -> None:
    stranger = LocalClient(app)
    guesses = [
        stranger.post("/api/v1/session", json={"api_token": f"guess {number}"}).status_code
        for number in range(70)
    ]

    assert 401 in guesses and guesses[-1] == 429
    assert client.get("/api/v1/status").status_code == 200


def test_thousand_requests_restarted_halfway_save_each_task_once(
    client: TestClient, clock: list[float]
) -> None:
    """A script sends 500 tasks, some broken, waits when told to, and is started again halfway."""
    numbers = [*range(250), *range(500)]
    for number in numbers:
        body = task(number) if number % 10 else {"save_id": number}
        while (response := client.post(RECORDS, json=body)).status_code == 429:
            clock[0] += int(response.headers["Retry-After"])
        assert response.status_code == (201 if number % 10 else 422)

    clock[0] += 60
    titles: list[str] = []
    for offset in (0, 200, 400):
        page: dict[str, str | int] = {"kind": "task", "limit": 200, "offset": offset}
        items = client.get(RECORDS, params=page).json()["items"]
        titles += [item["record"]["title"] for item in items]
    assert sorted(titles) == sorted(f"Task {number}" for number in range(500) if number % 10)


def test_current_version_is_listed_and_says_nothing_about_an_end(app: FastAPI) -> None:
    client = LocalClient(app, headers=sign_in(app))

    response = client.get("/api/versions")

    assert [version["name"] for version in response.json()["versions"]] == ["v1"]
    assert "Sunset" not in client.get("/api/v1/status").headers


def test_old_version_keeps_working_and_says_when_it_ends(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    second = APIRouter(prefix="/api/v2")
    second.add_api_route("/status", lambda: {"state": "new shape"})
    app.include_router(second)
    monkeypatch.setattr(protection, "VERSIONS", ending(TODAY + timedelta(days=30)))

    old, new = client.get("/api/v1/status"), client.get("/api/v2/status")

    assert old.status_code == new.status_code == 200
    assert "llm_key_present" in old.json() and new.json() == {"state": "new shape"}
    assert old.headers["Sunset"].endswith("00:00:00 GMT")
    assert old.headers["Deprecation"].startswith("@")
    assert old.headers["Link"] == '</api/v2>; rel="successor-version"'
    assert "Sunset" not in new.headers


def test_ended_version_names_the_new_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(protection, "VERSIONS", ending(TODAY))

    response = client.get("/api/v1/status")

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "version_ended"
    assert "Use v2" in response.json()["error"]["message"]


def test_unknown_version_names_those_that_exist(client: TestClient) -> None:
    response = client.get("/api/v9/status")

    assert response.status_code == 404
    assert "Use v1" in response.json()["error"]["message"]


def test_old_version_cannot_end_too_soon() -> None:
    with pytest.raises(ValueError, match="six months"):
        ApiVersion("v1", "v2", TODAY, TODAY + timedelta(days=30))
