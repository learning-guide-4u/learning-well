import os
import shutil
import socket
from pathlib import Path
from urllib.parse import parse_qs

import pytest
from pydantic import SecretStr

from app import cli
from app.core.database import DATABASE_NAME
from app.core.observability import Recorder, latest_runs
from app.core.providers import KEY_NAMES
from app.core.redaction import Redactor
from app.core.sessions import SessionSigner
from app.core.settings import load_environment
from scripts import demo


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point Lumi at a temporary folder and stop it from starting a real server."""
    for name in ("API_TOKEN", "API_PORT", "LOG_LEVEL", "DATA_FOLDER", "REQUEST_TIMEOUT_SECONDS"):
        monkeypatch.delenv(f"LUMI_{name}", raising=False)
    monkeypatch.setenv("LUMI_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LUMI_API_PORT", str(free_port()))
    monkeypatch.setattr("app.cli.recorder", Recorder())
    monkeypatch.setattr("app.cli.configure_logging", lambda *_: None)
    monkeypatch.setattr("app.cli.LumiServer.run", lambda self: ports.append(self.config.port))
    ports.clear()
    return tmp_path / "home"


ports: list[int] = []


def free_port() -> int:
    with socket.socket() as test:
        test.bind(("127.0.0.1", 0))
        port: int = test.getsockname()[1]
        return port


def test_setup_then_run(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["setup"]) == 0
    token = load_environment(home)["LUMI_API_TOKEN"]

    assert token not in capsys.readouterr().out
    port = free_port()
    assert cli.main(["run", "--set", f"api_port={port}"]) == 0
    assert ports == [port]
    assert (home / "data" / DATABASE_NAME).exists()


def test_stopping_with_ctrl_c_is_not_an_error(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("app.cli.LumiServer.run", stop)
    cli.main(["setup"])
    assert cli.main(["run"]) == 0


def test_setup_again_keeps_the_token_and_other_keys(home: Path) -> None:
    home.mkdir()
    (home / ".env").write_text("OTHER_KEY=kept", encoding="utf-8")
    cli.main(["setup"])
    first = (home / ".env").read_text(encoding="utf-8")
    cli.main(["setup"])

    assert (home / ".env").read_text(encoding="utf-8") == first
    assert first.startswith("OTHER_KEY=kept\nLUMI_API_TOKEN=") and first.endswith(
        "\nLLM_API_KEY=\n"
    )


def test_missing_llm_key_is_reported_at_the_start(
    home: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for name in KEY_NAMES:
        monkeypatch.delenv(name, raising=False)
    cli.main(["setup"])

    assert cli.main(["run"]) == 0
    assert "The LLM key is missing" in caplog.text
    # The rules that hide secrets must leave the instruction readable.
    assert "into the line LLM_API_KEY in" in Redactor().redact(caplog.text)

    caplog.clear()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-FAKE-for-this-test")
    assert cli.main(["run"]) == 0
    assert "LLM key" not in caplog.text


def test_run_before_setup_explains_what_to_do(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["run"]) == 2
    assert "Run the setup command" in capsys.readouterr().err


def test_busy_port_is_explained(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["setup"])
    with socket.socket() as other_program:
        other_program.bind(("127.0.0.1", 0))
        other_program.listen()
        port = other_program.getsockname()[1]

        assert cli.main(["run", "--set", f"api_port={port}"]) == 2
    assert "Lumi may already be running" in capsys.readouterr().err
    assert ports == []


def test_moved_data_folder_keeps_working(home: Path, tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new drive"
    cli.main(["setup", "--data-folder", str(old)])
    (old / "note.txt").write_text("kept", encoding="utf-8")
    shutil.move(old, new)

    assert cli.main(["run"]) == 2
    assert not old.exists()
    assert cli.main(["setup", "--data-folder", str(new)]) == 0
    assert cli.main(["run"]) == 0
    assert (new / "note.txt").read_text(encoding="utf-8") == "kept"


def test_folder_with_other_files_is_refused(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "photos"
    other.mkdir()
    (other / "a.jpg").touch()

    assert cli.main(["setup", "--data-folder", str(other)]) == 2
    assert "Choose an empty folder" in capsys.readouterr().err
    assert [item.name for item in other.iterdir()] == ["a.jpg"]
    assert not (home / "settings.json").exists()


def test_settings_command_shows_sources(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["settings"]) == 0
    assert "log_level = info  (default)" in capsys.readouterr().out


def test_activity_shows_the_start_up(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["setup"])
    cli.main(["run"])
    run_id = latest_runs(home / "data", 1)[0]
    capsys.readouterr()

    assert cli.main(["activity"]) == 0
    assert run_id in capsys.readouterr().out
    assert cli.main(["activity", run_id]) == 0
    assert "start-up" in capsys.readouterr().out
    assert cli.main(["activity", "wrong"]) == 2


def test_open_makes_a_link_that_signs_in(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli.main(["setup"])
    opened: list[str] = []
    monkeypatch.setattr("app.cli.is_answering", lambda _: True)

    def open_browser(link: str) -> bool:
        opened.append(link)
        return True

    monkeypatch.setattr("app.cli.webbrowser.open", open_browser)

    assert cli.main(["open"]) == 0

    [link] = opened
    address, _, fragment = link.partition("#")
    values = parse_qs(fragment)
    assert address == "http://127.0.0.1:5173/connect"
    assert values["backend"] == [f"127.0.0.1:{os.environ['LUMI_API_PORT']}"]
    token = load_environment(home)["LUMI_API_TOKEN"]
    assert token not in link
    SessionSigner(SecretStr(token)).sign_in_with_link(values["code"][0])


def test_open_says_what_to_start_first(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["setup"])
    server_port = int(os.environ["LUMI_API_PORT"])
    monkeypatch.setattr("app.cli.find_web", lambda: None)  # The screens are not built.

    assert cli.main(["open"]) == 2
    assert "Start the server first" in capsys.readouterr().err

    monkeypatch.setattr("app.cli.is_answering", lambda port: port == server_port)
    assert cli.main(["open"]) == 2
    assert "Start the client first" in capsys.readouterr().err


def test_demo_data_is_added_only_once(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = str(tmp_path / "demo")
    assert demo.main([folder]) == 0
    assert "34 new items" in capsys.readouterr().out
    changed = tmp_path / "demo/research/not-mine.txt"
    changed.write_text("mine")

    assert demo.main([folder]) == 0
    assert "0 new items" in capsys.readouterr().out
    assert changed.read_text() == "mine"

    monkeypatch.setattr("scripts.demo.is_answering", lambda _: True)
    assert demo.main([folder]) == 1
    assert "Stop Lumi first" in capsys.readouterr().err
