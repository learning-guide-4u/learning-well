import socket
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.data_folder import create_data_folder
from app.core.database import DATABASE_NAME, undo_upgrade, upgrade_database
from app.core.observability import recorder
from app.core.providers import KeyRing
from app.core.redaction import Redactor
from app.core.settings import SettingsStore
from app.main import create_app

TOKEN = "a-token-only-for-tests"
LOCAL = ("127.0.0.1", "::1", "localhost")


class LocalClient(TestClient):
    """Uses the address of Lumi. The usual one of the tests, "testserver", is refused."""

    def __init__(self, app: FastAPI, headers: dict[str, str] | None = None) -> None:
        super().__init__(app, base_url="http://127.0.0.1:8000", headers=headers)


@pytest.fixture(autouse=True)
def local_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test in which the server tries to reach another computer."""
    connect = socket.socket.connect
    look_up = socket.getaddrinfo

    def guarded_connect(self: socket.socket, address: Any) -> None:
        assert address[0] in LOCAL, "The server tried to reach another computer"
        connect(self, address)

    def guarded_look_up(host: Any, *arguments: Any, **options: Any) -> Any:
        assert host in LOCAL, "The server tried to look up another computer"
        return look_up(host, *arguments, **options)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_look_up)


@pytest.fixture
def store(tmp_path: Path) -> SettingsStore:
    """Settings in a temporary folder, never the real one."""
    create_data_folder(tmp_path / "data")
    upgrade_database(tmp_path / "data")
    return SettingsStore(tmp_path, {"LUMI_LOG_LEVEL": "info"})


@pytest.fixture
def app(store: SettingsStore, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setattr(recorder, "_folder", None)
    recorder.configure(store.current.data_folder, Redactor([TOKEN]))
    return create_app(store, SecretStr(TOKEN), KeyRing({}))


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def undo_until(folder: Path, revision: str) -> None:
    """Change the database back until it has this structure."""
    while True:
        with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection:
            if (
                connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
                == revision
            ):
                return
        undo_upgrade(folder)


def approve(client: TestClient) -> list[dict[str, Any]]:
    """Say yes to everything that waits for the user."""
    waiting = client.get("/api/v1/approvals").json()["items"]
    if not waiting:
        return []
    body = {"ids": [item["id"] for item in waiting], "decision": "approve"}
    items: list[dict[str, Any]] = client.post("/api/v1/approvals", json=body).json()["items"]
    return items


def sign_in(app: FastAPI) -> dict[str, str]:
    """Return the header that each request needs."""
    response = LocalClient(app).post("/api/v1/session", json={"api_token": TOKEN})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
