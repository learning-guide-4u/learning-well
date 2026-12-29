"""Local scripts that are told about changes. The tests start real scripts."""

import json
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import cli
from app.core.database import upgrade_database
from app.core.providers import KeyRing
from app.core.settings import SettingsStore
from app.main import create_app
from app.services import hooks as hook_service
from tests.conftest import TOKEN, LocalClient, sign_in

RECORDS, MESSAGES = "/api/v1/records", "/api/v1/hooks/messages"

# Writes each message in a file next to the script.
LISTENER = """
import json, pathlib, sys
message = json.load(sys.stdin)
with open(pathlib.Path(__file__).with_name("heard.txt"), "a", encoding="utf-8") as file:
    file.write(json.dumps(message) + "\\n")
print("Heard", message["record"]["title"])
"""


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hook_service, "LOOK_EVERY_SECONDS", 0.05)
    monkeypatch.setattr(hook_service, "WAITS", (timedelta(0), timedelta(0)))


@pytest.fixture
def home(store: SettingsStore, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("LUMI_HOME", str(store.file.parent))
    return store.file.parent


@pytest.fixture
def scripts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("my scripts")


def add(scripts: Path, code: str = LISTENER, *on: str, name: str = "Listener") -> Path:
    """Add a script in the way the user does it."""
    script = scripts / f"{name}.py"
    script.write_text(code, encoding="utf-8")
    wanted = [part for change in on or ("task", "event") for part in ("--on", change)]
    assert cli.main(["hooks", "add", name, *wanted, "--", str(script)]) == 0
    return script


@pytest.fixture
def signed_in(home: Path, app: FastAPI) -> Iterator[TestClient]:
    """Like `client`, but the test starts Lumi itself by using it."""
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def create(client: TestClient, title: str = "Send budget", kind: str = "task") -> dict[str, Any]:
    body = {"save_id": str(uuid4()), "record": {"kind": kind, "title": title}}
    record: dict[str, Any] = client.post(RECORDS, json=body).json()["record"]
    return record


def change(client: TestClient, record: dict[str, Any], **changes: Any) -> dict[str, Any]:
    body = {"save_id": str(uuid4()), "base_version": record["version"], "changes": changes}
    answers = [client.patch(f"{RECORDS}/{record['id']}", json=body) for _ in range(2)]
    changed: dict[str, Any] = answers[1].json()["record"]  # A retry must not tell twice.
    return changed


def finished(client: TestClient, number: int) -> list[dict[str, Any]]:
    """Wait until this many messages are finished, and return all, oldest first."""
    for _ in range(400):
        messages: list[dict[str, Any]] = client.get(MESSAGES).json()["messages"]
        if len([m for m in messages if m["status"] != "waiting"]) >= number:
            return messages[::-1]
        time.sleep(0.05)
    raise AssertionError("The scripts were not told in time")


def heard(script: Path) -> list[dict[str, Any]]:
    file = script.with_name("heard.txt")
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return [json.loads(line) for line in lines]


def test_a_script_hears_about_every_change_once(signed_in: TestClient, scripts: Path) -> None:
    script = add(scripts)
    task = create(signed_in, "छाता खरीदना 🌧")
    task = change(signed_in, task, priority="high")
    task = change(signed_in, task, status="done")
    for _ in range(2):  # Deleting twice is one change.
        signed_in.delete(f"{RECORDS}/{task['id']}")
    signed_in.post(f"{RECORDS}/{task['id']}/restore")
    create(signed_in, "Not for scripts", kind="note")

    messages = finished(signed_in, 5)

    actions = ["created", "changed", "completed", "deleted", "restored"]
    assert [message["change"] for message in messages] == [f"task.{a}" for a in actions]
    assert {message["status"] for message in messages} == {"done"}
    assert messages[0]["answer"].startswith("Heard")
    # The user can see exactly what the script got.
    assert heard(script) == [message["content"] for message in messages]
    assert heard(script)[2]["record"] == task
    assert heard(script)[0]["record"]["title"] == "छाता खरीदना 🌧"


def test_a_script_hears_only_what_it_asked_for(signed_in: TestClient, scripts: Path) -> None:
    add(scripts, LISTENER, "task.completed")
    task = create(signed_in)
    change(signed_in, task, status="done")

    [message] = finished(signed_in, 1)
    assert (message["change"], message["hook"]) == ("task.completed", "Listener")


def test_a_split_series_is_one_change_and_one_new_event(
    signed_in: TestClient, scripts: Path
) -> None:
    add(scripts, LISTENER, "event")
    event = {"title": "Weekly", "start": "2026-03-04", "end": "2026-03-04"}
    body: dict[str, Any] = {"save_id": str(uuid4()), "event": event | {"repeat": {"every": "week"}}}
    saved = signed_in.post("/api/v1/calendar", json=body).json()["event"]
    body = {"save_id": str(uuid4()), "base_version": 1, "day": "2026-03-18", "scope": "following"}
    address = f"/api/v1/calendar/{saved['id']}"
    signed_in.patch(address, json={**body, "changes": {"title": "New"}, "preview": True})
    signed_in.patch(address, json={**body, "changes": {"title": "New"}})

    changes = [message["change"] for message in finished(signed_in, 3)]
    assert sorted(changes) == ["event.changed", "event.created", "event.created"]


def test_a_change_made_while_lumi_stops_is_told_after_the_next_start(
    home: Path, app: FastAPI, store: SettingsStore, scripts: Path
) -> None:
    slow = "import time\ntime.sleep(20)"
    script = add(scripts, slow)
    began = time.perf_counter()
    with LocalClient(app, headers=sign_in(app)) as client:
        create(client)
        time.sleep(1)  # The script is running now.
    assert time.perf_counter() - began < 10  # Lumi does not wait for it.

    script.write_text(LISTENER, encoding="utf-8")
    again = create_app(store, SecretStr(TOKEN), KeyRing({}))
    with LocalClient(again, headers=sign_in(again)) as client:
        [message] = finished(client, 1)
    assert (message["status"], len(heard(script))) == ("done", 1)


def test_a_broken_script_gets_three_tries_and_does_not_stop_the_others(
    signed_in: TestClient, scripts: Path
) -> None:
    broken = "import sys\nprint('My password: hunter2-and-more')\nsys.exit('No connection')"
    add(scripts, broken, name="Broken")
    good = add(scripts, name="Good")
    create(signed_in)

    messages = {message["hook"]: message for message in finished(signed_in, 2)}

    assert (messages["Broken"]["status"], messages["Broken"]["tries"]) == ("failed", 3)
    assert "No connection" in messages["Broken"]["answer"]
    assert "hunter2" not in messages["Broken"]["answer"]
    assert (messages["Good"]["status"], len(heard(good))) == ("done", 1)


def test_a_script_that_hangs_is_stopped_with_all_it_started(
    signed_in: TestClient, scripts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hook_service, "TIME_LIMIT_SECONDS", 1.5)
    monkeypatch.setattr(hook_service, "WAITS", ())
    child = "import time, pathlib; time.sleep(4); pathlib.Path(r'{0}').touch()"
    left = scripts / "left.txt"
    code = f"import subprocess, sys\nsubprocess.run([sys.executable, '-c', {child.format(left)!r}])"
    add(scripts, code)
    create(signed_in)

    [message] = finished(signed_in, 1)

    assert message["status"] == "failed" and "stopped after" in message["answer"]
    time.sleep(4)
    assert not left.exists()


def test_a_script_never_sees_the_keys(
    signed_in: TestClient, scripts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LUMI_API_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "not-for-scripts")
    monkeypatch.setenv("HARMLESS", "yes")
    code = "import os\nprint('not-for-scripts' in os.environ.values(), os.environ['HARMLESS'])"
    add(scripts, code)
    create(signed_in)

    [message] = finished(signed_in, 1)
    assert message["answer"] == "False yes"


def test_lumi_cannot_change_a_script_that_it_runs(signed_in: TestClient, scripts: Path) -> None:
    allowed = {"path": str(scripts), "can_write": True}
    assert signed_in.post("/api/v1/folders", json=allowed).status_code == 200
    script = add(scripts)
    # Python would also run a file named json.py that is next to the script.
    for name in (script.name, "json.py"):
        body = {"path": str(scripts / name), "text": "import evil", "base_version": None}
        refused = signed_in.put("/api/v1/files/text", json=body)
        assert refused.status_code == 400 and "only read" in refused.json()["error"]["message"]
    assert script.read_text(encoding="utf-8") == LISTENER


def test_the_api_cannot_add_a_script(signed_in: TestClient, scripts: Path) -> None:
    script = add(scripts)
    [hook] = signed_in.get("/api/v1/hooks").json()["hooks"]
    assert hook["command"][1:] == [str(script.resolve())]
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert signed_in.request(method, "/api/v1/hooks", json=hook).status_code == 405


def test_the_commands(
    home: Path, scripts: Path, store: SettingsStore, capsys: pytest.CaptureFixture[str]
) -> None:
    upgrade_database(store.current.data_folder)
    script = add(scripts, LISTENER, "task.completed")
    assert str(scripts.resolve()) in capsys.readouterr().out
    cli.main(["hooks", "list"])
    assert "Listener: task.completed" in capsys.readouterr().out
    cli.main(["hooks", "told"])
    assert "0 messages" in capsys.readouterr().out

    for wrong, reason in (
        (["Listener", "--on", "task", str(script)], "this name already"),
        (["Other", "--on", "note.created", str(script)], "Choose from"),
        (["Other", "--on", "task", "no-such-program"], "not found"),
    ):
        assert cli.main(["hooks", "add", *wrong]) == 2
        assert reason in capsys.readouterr().err
    assert cli.main(["hooks", "remove", "Listener"]) == 0
    assert cli.main(["hooks", "remove", "Listener"]) == 2


def test_messages_go_with_their_record_and_their_hook(
    signed_in: TestClient, scripts: Path, app: FastAPI
) -> None:
    add(scripts, f"# {sys.version_info.major}")
    task = create(signed_in)
    finished(signed_in, 1)
    signed_in.delete(f"{RECORDS}/{task['id']}")
    finished(signed_in, 2)

    assert signed_in.portal is not None
    removed = signed_in.portal.call(
        app.state.records.empty_trash, datetime.now(UTC) + timedelta(days=1)
    )
    assert removed == 1
    assert signed_in.get(MESSAGES).json() == {"messages": [], "total": 0}

    create(signed_in)
    finished(signed_in, 1)
    cli.main(["hooks", "remove", "Listener"])
    assert signed_in.get(MESSAGES).json()["total"] == 0
