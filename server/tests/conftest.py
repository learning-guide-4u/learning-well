import socket
from pathlib import Path
from typing import Any

import pytest

from app.core.data_folder import create_data_folder
from app.core.settings import SettingsStore

LOCAL = ("127.0.0.1", "::1", "localhost")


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
    return SettingsStore(tmp_path, {"LUMI_LOG_LEVEL": "info"})
