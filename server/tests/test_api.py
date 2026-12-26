import asyncio
import json
import logging
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.data_folder import create_data_folder
from app.core.observability import latest_runs, read_run, recorder
from app.core.redaction import Redactor
from app.core.settings import SettingsStore, has_llm_key
from app.main import create_app

TOKEN = "a-token-only-for-tests"
CLIENT = "http://127.0.0.1:5173"


@pytest.fixture
def app(store: SettingsStore, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setattr(recorder, "_folder", None)
    recorder.configure(store.current.data_folder, Redactor([TOKEN]))
    return create_app(store, SecretStr(TOKEN), llm_key_present=False)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, headers=sign_in(app)) as client:
        yield client


def sign_in(app: FastAPI) -> dict[str, str]:
    """Return the header that each request needs."""
    response = TestClient(app).post("/api/v1/session", json={"api_token": TOKEN})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def saved_file(store: SettingsStore) -> dict[str, object]:
    content: dict[str, object] = json.loads(store.file.read_text(encoding="utf-8"))
    return content


def test_health_needs_no_token(app: FastAPI) -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "header",
    # The API token itself is for signing in only.
    [None, "Bearer wrong", "Bearer ", TOKEN, f"Basic {TOKEN}", f"Bearer {TOKEN}", "Bearer पास"],
)
@pytest.mark.parametrize("path", ["/api/v1/status", "/api/v1/settings"])
def test_request_without_a_session_is_refused(app: FastAPI, path: str, header: str | None) -> None:
    headers = {b"Authorization": header.encode()} if header else {}
    response = TestClient(app).get(path, headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_rejected"
    assert TOKEN not in response.text


def test_every_api_route_except_signing_in_needs_a_session(app: FastAPI) -> None:
    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]
    every = {(path, method) for path in paths for method in paths[path]}
    open_to_all = {
        ("/health", "get"),
        ("/api/v1/session", "post"),
        ("/api/v1/session/link", "post"),
    }
    api = every - open_to_all

    assert open_to_all < every and len(api) >= 4
    for path, method in api:
        assert client.request(method, path, json={"changes": {}}).status_code == 401


def test_status_reports_a_missing_key(client: TestClient) -> None:
    assert client.get("/api/v1/status").json() == {
        "version": "0.1.0",
        "llm_key_present": False,
        "settings_problem": None,
        "waiting_for_restart": [],
    }


def test_llm_key_is_found_by_its_name() -> None:
    assert has_llm_key({"OPENAI_API_KEY": "x"})
    assert not has_llm_key({"OPENAI_API_KEY": "", "OTHER": "x"})


def test_settings_show_source_and_when_they_apply(client: TestClient) -> None:
    settings = {item["name"]: item for item in client.get("/api/v1/settings").json()["settings"]}

    assert settings["request_timeout_seconds"] == {
        "name": "request_timeout_seconds",
        "value": 30,
        "source": "default",
        "applies": "now",
        "locked": False,
        "waiting_for_restart": False,
    }
    assert settings["log_level"]["source"] == "environment"
    assert settings["log_level"]["locked"] is True
    assert settings["api_port"]["applies"] == "after_restart"
    assert settings["allowed_origins"]["value"] == [CLIENT, "http://localhost:5173"]


def test_change_applies_now_or_waits_for_a_restart(
    client: TestClient, store: SettingsStore
) -> None:
    changes = {"request_timeout_seconds": 5, "api_port": 8100}
    response = client.patch("/api/v1/settings", json={"changes": changes})

    assert response.status_code == 200
    settings = {item["name"]: item for item in response.json()["settings"]}
    assert settings["api_port"]["value"] == 8100
    assert settings["api_port"]["waiting_for_restart"] is True
    assert store.current.request_timeout_seconds == 5
    assert store.current.api_port == 8000
    assert client.get("/api/v1/status").json()["waiting_for_restart"] == ["api_port"]


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"api_port": "sk-FAKE-abc"}, "api_port", "integer"),
        ({"request_timeout_seconds": 0}, "request_timeout_seconds", "greater than"),
        ({"log_level": "debug"}, "log_level", "fixed by the environment"),
        ({"log_levl": "debug"}, "log_levl", "Did you mean log_level"),
        ({"api_token": "my-new-token"}, "api_token", "Secrets belong in the .env file"),
        ({"allowed_origins": ["https://example.com"]}, "allowed_origins", "on this computer"),
        ({"allowed_origins": ["*"]}, "allowed_origins", "on this computer"),
    ],
)
def test_wrong_change_saves_nothing(
    client: TestClient, store: SettingsStore, changes: dict[str, object], field: str, message: str
) -> None:
    body = {"changes": {"request_timeout_seconds": 9, **changes}}
    response = client.patch("/api/v1/settings", json=body)

    assert response.status_code == 422
    [problem] = response.json()["error"]["fields"]
    assert problem["field"] == field
    assert message in problem["message"]
    assert "sk-FAKE" not in response.text and "my-new-token" not in response.text
    assert not store.file.exists()
    assert store.current.request_timeout_seconds == 30


def test_data_folder_must_be_ready_before_it_is_chosen(
    client: TestClient, store: SettingsStore, tmp_path: Path
) -> None:
    new = tmp_path / "new"
    body = {"changes": {"data_folder": str(new)}}

    refused = client.patch("/api/v1/settings", json=body)
    assert refused.status_code == 422
    assert "was not found" in refused.json()["error"]["fields"][0]["message"]
    assert not store.file.exists() and not new.exists()

    create_data_folder(new)
    assert client.patch("/api/v1/settings", json=body).status_code == 200
    assert saved_file(store) == {"data_folder": str(new)}


@pytest.mark.parametrize("body", ["{", "[]", '{"changes": {}, "other": "private words"}'])
def test_malformed_request_is_explained_without_its_content(client: TestClient, body: str) -> None:
    response = client.patch(
        "/api/v1/settings", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"
    assert "private words" not in response.text


def test_edited_file_is_followed_while_running(
    app: FastAPI, store: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.settings.CHECK_FILE_EVERY_SECONDS", 0.01)

    def wait_until(field: str, expected: object) -> None:
        for _ in range(300):
            if getattr(store.current, field) == expected:
                return
            time.sleep(0.01)
        raise AssertionError(f"{field} did not change")

    with TestClient(app, headers=sign_in(app)) as client:
        store.file.write_text('{"request_timeout_seconds": 7}', encoding="utf-8")
        wait_until("request_timeout_seconds", 7)

        store.file.write_text('{"request_timeout_seconds": "wrong"}', encoding="utf-8")
        for _ in range(300):
            if client.get("/api/v1/status").json()["settings_problem"]:
                break
            time.sleep(0.01)
        problem = client.get("/api/v1/status").json()["settings_problem"]
        assert "request_timeout_seconds" in problem
        assert store.current.request_timeout_seconds == 7

    folder = store.current.data_folder
    runs = [read_run(folder, run_id)[0] for run_id in latest_runs(folder, 1000)]
    applied = [run.details["applied"] for run in runs if run.name == "settings file"]
    assert applied == [False, True]  # The newest first


def test_unknown_address_and_action_use_the_same_error_shape(client: TestClient) -> None:
    missing = client.get("/api/v1/nothing")
    wrong_action = client.delete("/api/v1/settings")

    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")
    assert wrong_action.status_code == 405
    assert wrong_action.json()["error"]["code"] == "method_not_allowed"


def test_each_request_is_one_run_without_private_text(
    client: TestClient, store: SettingsStore
) -> None:
    response = client.get("/api/v1/status?search=private-words")
    client.get("/api/v1/private-words")

    folder = store.current.data_folder
    [run] = read_run(folder, response.headers["X-Run-Id"])
    assert run.name == "request"
    assert run.status == "ok"
    assert run.details == {
        "method": "GET",
        "action": "v1.system.read_status",
        "http_status": 200,
    }
    assert len(latest_runs(folder, 10)) == 3  # Signing in is a request too.
    text = "".join(file.read_text() for file in (folder / "activity").rglob("*.jsonl"))
    assert "private-words" not in text and TOKEN not in text
    assert client.headers["Authorization"].removeprefix("Bearer ") not in text


def test_crash_gives_a_safe_answer_that_leads_to_its_record(
    app: FastAPI, client: TestClient, store: SettingsStore, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/v1/crash")
    async def crash() -> None:
        raise ValueError("private words")

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/v1/crash", headers={"Origin": CLIENT})

    assert response.status_code == 500
    assert "private words" not in response.text
    # Without this header, the browser would report the server as unreachable.
    assert response.headers["access-control-allow-origin"] == CLIENT
    run_id = response.json()["error"]["run_id"]
    assert run_id == response.headers["X-Run-Id"]
    [run] = read_run(store.current.data_folder, run_id)
    assert (run.status, run.error) == ("error", "ValueError")
    assert "A request failed" in caplog.text


def test_slow_request_is_stopped(app: FastAPI, client: TestClient, store: SettingsStore) -> None:
    finished = []

    @app.get("/api/v1/slow")
    async def slow() -> None:
        await asyncio.sleep(5)
        finished.append(True)

    store.update({"request_timeout_seconds": 1})
    started = time.perf_counter()
    response = client.get("/api/v1/slow")

    assert time.perf_counter() - started < 3
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "timed_out"
    assert finished == []


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [(CLIENT, True), ("https://example.com", False), ("http://127.0.0.1:9999", False)],
)
def test_only_the_client_may_call_from_a_browser(app: FastAPI, origin: str, allowed: bool) -> None:
    response = TestClient(app).options(
        "/api/v1/settings",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert (response.status_code == 200) is allowed
    assert ("access-control-allow-origin" in response.headers) is allowed


def test_documentation_page_loads_nothing_from_the_internet(app: FastAPI) -> None:
    client = TestClient(app)
    page = client.get("/docs")

    assert page.status_code == 200
    assert "http://" not in page.text and "https://" not in page.text
    assert client.get("/static-offline-docs/swagger-ui-bundle.js").status_code == 200
    assert client.get("/redoc").status_code == 404
