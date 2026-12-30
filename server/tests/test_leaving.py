"""Taking all data along, going on from it elsewhere, and erasing everything for good."""

import csv
import io
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.cli import main
from app.core.data_folder import create_data_folder
from app.core.database import back_up
from app.core.providers import KeyRing
from app.core.settings import SettingsStore
from app.main import create_app
from app.services import leaving
from app.services.calendar_files import read_file
from app.services.leaving import MARK_NAME, finish_erasing
from tests.conftest import TOKEN, LocalClient, sign_in
from tests.fake_models import FakeModels, use
from tests.test_assistants import OPUS, add_event, client, fakes, records, say

__all__ = ["client", "fakes"]

API = "/api/v1"
SECRET = "Zanzibar honeymoon with Priyamvada"


def fill(client: TestClient, fakes: FakeModels) -> str:
    """Leave traces in as many places as possible. Return the id of the note."""
    note = {"kind": "note", "title": "Trip: plan/2027?", "text": f"{SECRET} is a surprise."}
    body: dict[str, Any] = {"save_id": str(uuid4()), "record": note}
    note_id = str(client.post(f"{API}/records", json=body).json()["record"]["id"])
    change = {"text": f"{SECRET} is a surprise. Do not tell."}
    body = {"save_id": str(uuid4()), "base_version": 1, "changes": change}
    assert client.patch(f"{API}/records/{note_id}", json=body).status_code == 200
    task = {"kind": "task", "title": "=2+3 Book it", "notes": SECRET}
    client.post(f"{API}/records", json={"save_id": str(uuid4()), "record": task})
    add_event(client, "Flight, early; Rome", 10, repeat={"every": "week", "count": 3})
    fakes.answers[OPUS] = [
        [use("search", words="Zanzibar")],
        [use("add_task", title=f"Ask about {SECRET}")],
        [f"I found the {SECRET}."],
    ]
    say(client, f"Find my {SECRET}, mail me at sofia@example.com")
    return note_id


def events(client: TestClient) -> list[dict[str, Any]]:
    query = {"first": "2026-03-01", "last": "2026-03-31", "zone": "Asia/Kolkata"}
    found: list[dict[str, Any]] = client.get(f"{API}/calendar", params=query).json()["events"]
    return found


def read_when_free(file: Path) -> bytes:
    """SQLite removes its side files at any time. Windows then locks them until they are gone."""
    for _ in range(100):
        try:
            return file.read_bytes()
        except FileNotFoundError:
            return b""
        except PermissionError:
            time.sleep(0.05)
    raise AssertionError(f"{file} stays locked")


def files_with(folders: list[Path], word: str) -> list[str]:
    wanted = [word.encode(), word.encode("utf-16-le")]
    found = []
    for file in [file for folder in folders for file in folder.rglob("*")]:
        # Windows locks the last one while the database is open. It holds only page numbers.
        if not file.is_file() or file.suffix == ".db-shm":
            continue
        content = read_when_free(file)
        if any(form in content for form in wanted):
            found.append(file.name)
    return found


def test_the_export_holds_everything_and_another_lumi_goes_on_with_it(
    client: TestClient,
    fakes: FakeModels,
    store: SettingsStore,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fill(client, fakes)
    client.patch(f"{API}/settings", json={"changes": {"approval_minutes": 90}})
    answer = client.get(f"{API}/export")
    assert answer.status_code == 200 and "lumi-export-" in answer.headers["content-disposition"]
    assert [*(store.current.data_folder / "exports").iterdir()] == []  # Lumi keeps no copy.
    assert b"FAKE-key" not in answer.content

    with ZipFile(io.BytesIO(answer.content)) as archive:
        texts = {name: archive.read(name) for name in archive.namelist()}
    assert SECRET in texts["notes/Trip plan 2027.md"].decode()
    [chat] = [name for name in texts if name.startswith("chats/")]
    assert "**You**" in texts[chat].decode() and SECRET in texts[chat].decode()
    rows = [*csv.reader(io.StringIO(texts["tasks.csv"].decode("utf-8-sig")))]
    assert "'=2+3 Book it" in [row[0] for row in rows]  # Excel must not work it out.
    kinds = {item["kind"] for item in json.loads(texts["everything.json"])}
    assert {"note", "task", "event", "conversation", "message"} <= kinds
    calendar = read_file(texts["calendar.ics"].decode(), "Asia/Kolkata")
    [event] = calendar.events
    assert "Flight, early; Rome" in str(event)

    # Another Lumi, in another place.
    home = tmp_path_factory.mktemp("another")
    monkeypatch.setenv("LUMI_HOME", str(home))
    monkeypatch.setenv("LUMI_API_TOKEN", TOKEN)
    monkeypatch.setenv("LUMI_API_PORT", "8399")
    create_data_folder(home / "data")
    file = home / "export.zip"
    file.write_bytes(answer.content)
    (home / "log.json").write_bytes(texts["audit-log.json"])
    assert main(["verify-log", str(home / "log.json")]) == 0
    assert main(["restore", str(file)]) == 0, capsys.readouterr().err
    assert main(["restore", str(file)]) == 2 and "--confirm" in capsys.readouterr().err
    assert main(["restore", str(file), "--confirm"]) == 0
    assert "before-restore" in capsys.readouterr().out
    assert main(["restore", str(home / "log.json")]) == 2

    new_store = SettingsStore(home, {})
    assert new_store.current.approval_minutes == 90
    new = create_app(new_store, SecretStr(TOKEN), KeyRing({}))
    with LocalClient(new, headers=sign_in(new)) as other:
        for kind in ("note", "task"):
            assert records(other, kind) == records(client, kind)
        assert events(other) == events(client) != []
        assert other.post(f"{API}/audit/verify").json()["is_whole"]


def test_after_erasing_nothing_can_be_found_in_any_file(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    fill(client, fakes)
    home, folder = store.file.parent, store.current.data_folder
    back_up(folder, "test")
    (folder / "backups" / "note.txt").write_text(SECRET, "utf-8")
    client.patch(f"{API}/settings", json={"changes": {"approval_minutes": 90}})
    assert len(files_with([home, folder], "Zanzibar")) >= 2

    asked = client.get(f"{API}/erase").json()
    assert asked["word"] == "ERASE" and asked["counts"]["notes"] == 1
    assert client.post(f"{API}/erase", json={"word": "erase"}).status_code == 400
    assert len(records(client, "note")) == 1
    result = client.post(f"{API}/erase", json={"word": "ERASE"}).json()
    assert result["left"] == [] and result["samples"] >= 5 and result["files"] >= 3

    for word in ("Zanzibar", "Priyamvada", "sofia@example.com", "Flight, early"):
        assert files_with([home, folder], word) == []
    assert not (home / MARK_NAME).exists()
    assert store.current.approval_minutes != 90 and store.current.data_folder == folder
    # Lumi goes on, empty, and keeps working.
    for kind in ("note", "task"):
        assert records(client, kind) == []
    assert events(client) == []
    counts = client.get(f"{API}/erase").json()["counts"]
    # The new, empty database gets its daily copy again.
    assert {name for name, count in counts.items() if count} <= {"log_entries", "backups"}
    assert files_with([home, folder], "Zanzibar") == []
    log = client.get(f"{API}/audit").json()["items"]
    assert [line["deed"] for line in log] == ["erase"]
    assert client.post(f"{API}/audit/verify").json()["is_whole"]
    fakes.answers[OPUS] = [[use("add_task", title="A new start")], ["Added."]]
    say(client, "Add a task")
    assert [task["title"] for task in records(client, "task")] == ["A new start"]


def test_a_file_that_is_left_is_reported(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    fill(client, fakes)
    folder = store.current.data_folder
    copy = folder / "my own copy.txt"
    with closing(sqlite3.connect(folder / "lumi.db")) as database:
        copy.write_text("\n".join(database.iterdump()), "utf-8")
    result = client.post(f"{API}/erase", json={"word": "ERASE"}).json()
    assert result["left"] == [str(copy)] and copy.exists()  # It is not Lumi's file.


def test_erasing_that_was_cut_off_is_finished_at_the_next_start(
    client: TestClient, fakes: FakeModels, app: FastAPI, store: SettingsStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    fill(client, fakes)
    home, folder = store.file.parent, store.current.data_folder

    def power_cut(*_: Any) -> Any:
        raise OSError("The power is gone")

    with monkeypatch.context() as patch:
        patch.setattr(leaving, "erase_files", power_cut)
        assert client.post(f"{API}/erase", json={"word": "ERASE"}).status_code == 500
    assert (home / MARK_NAME).exists() and files_with([folder], "Zanzibar")
    client.__exit__(None, None, None)  # The program ends.
    assert finish_erasing(home)
    assert files_with([home, folder], "Zanzibar") == [] and not (home / MARK_NAME).exists()
    assert not finish_erasing(home)  # Once is enough.


def test_what_leaves_the_trash_for_good_is_nowhere_any_more(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    note = {"kind": "note", "title": "Quagga", "text": "A quagga is no zebra."}
    body = {"save_id": str(uuid4()), "record": note}
    note_id = client.post(f"{API}/records", json=body).json()["record"]["id"]
    back_up(store.current.data_folder, "test")
    client.delete(f"{API}/records/{note_id}")
    assert files_with([store.current.data_folder], "quagga")
    assert client.delete(f"{API}/trash").status_code == 204
    client.__exit__(None, None, None)
    assert files_with([store.current.data_folder], "quagga") == []
    assert files_with([store.current.data_folder], "Quagga") == []
