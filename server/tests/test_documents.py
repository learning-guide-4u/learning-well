"""Keeping the index in step with the files, through changes, crashes and damage."""

import os
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.repositories.index import VECTOR_SIZE, Index, Vectors
from app.services import knowledge
from app.services.knowledge import Knowledge
from app.services.meaning import Meaning
from app.services.retrieval import content_words, stem
from tests.conftest import LocalClient, sign_in
from tests.sample_documents import write, write_folder

API = "/api/v1/documents"
SAME = {"money": "budget", "cash": "budget", "cost": "budget"}


class WordMeaning(Meaning):
    """Stands in for the real model: texts are close if they share words, or words of SAME."""

    read_texts = 0

    @property
    def is_ready(self) -> bool:
        return True

    def read(self, texts: Sequence[str]) -> Vectors:
        self.read_texts += len(texts)
        found = np.zeros((len(texts), VECTOR_SIZE), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in content_words(text):
                name = SAME.get(stem(word), stem(word))
                found[row, sum(map(ord, name)) * 7 % VECTOR_SIZE] += 1
        return cast(Vectors, found / np.maximum(np.linalg.norm(found, axis=1, keepdims=True), 1))


@pytest.fixture
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_folder(tmp_path_factory.mktemp("files"))


@pytest.fixture
def client(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(knowledge, "LOOK_EVERY_SECONDS", 1000)
    monkeypatch.setattr(knowledge, "HEAVY_KINDS", ())  # Another process takes long to start.
    app.state.knowledge.meaning = WordMeaning(Path())
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def state(client: TestClient) -> dict[str, Any]:
    """Wait until no folder is being indexed, and return the state."""
    for _ in range(600):
        found: dict[str, Any] = client.get(API).json()
        if all(folder["state"] != "indexing" for folder in found["folders"]):
            return found
        time.sleep(0.05)
    raise AssertionError("The job did not end")


def index(client: TestClient, folder: Path, allowed: Path | None = None) -> dict[str, Any]:
    body = {"path": str(allowed or folder), "can_write": False}
    allow = client.post("/api/v1/folders", json=body)
    assert allow.status_code == 200, allow.text
    answer = client.post(f"{API}/folders", json={"path": str(folder)})
    assert answer.status_code == 200, answer.text
    return state(client)


def again(client: TestClient, repair: bool = False) -> dict[str, Any]:
    [folder] = client.get(API).json()["folders"]
    client.post(f"{API}/folders/{folder['id']}/runs", json={"repair": repair})
    run: dict[str, Any] = state(client)["folders"][0]["run"]
    return run


def ask(client: TestClient, question: str, **more: Any) -> dict[str, Any]:
    answer = client.post(f"{API}/ask", json={"question": question, **more})
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


def files(answer: dict[str, Any]) -> list[str]:
    return [source["passage"]["name"] for source in answer["sources"]]


def counts(run: dict[str, Any]) -> dict[str, int]:
    names = ("changed", "unchanged", "moved", "removed", "failed")
    return {name: run[name] for name in names if run[name]}


def test_a_folder_with_every_kind_of_document(client: TestClient, folder: Path) -> None:
    found = index(client, folder)
    [item] = found["folders"]
    assert item["state"] == "ready" and item["files"] == 16 and item["without_meaning"] == 0
    assert counts(item["run"]) == {"changed": 14, "failed": 2}
    problems = {problem["name"]: problem["problem"] for problem in found["problems"]}
    assert problems["old-scan.pdf"] == "scanned image, no text"
    assert problems["budget_backup.xlsx"] == "file is damaged"
    [job] = client.get("/api/v1/jobs").json()["jobs"]
    assert job["kind"] == "index" and job["note"] == "14 changed, 2 could not be read"


def test_only_what_has_changed_is_read_again(
    app: FastAPI, client: TestClient, folder: Path
) -> None:
    index(client, folder)
    meaning = app.state.knowledge.meaning
    before = meaning.read_texts
    assert counts(again(client)) == {"unchanged": 16}
    assert meaning.read_texts == before

    write(folder / "projects/beacon/notes.txt", b"The lamps are green.", 25)
    (folder / "projects/alpha/charter.md").rename(folder / "charter FINAL.md")
    (folder / "papers/sleep-study-v1.md").unlink()
    os.utime(folder / "papers/sleep-study-v2.md")  # Saved again without any change.
    assert counts(again(client)) == {"changed": 1, "unchanged": 13, "moved": 1, "removed": 1}
    assert meaning.read_texts == before + 1
    assert "charter FINAL.md" in files(ask(client, "What is the total budget for Alpha?"))
    assert "notes.txt" in files(ask(client, "Are the lamps green?"))
    assert "sleep-study-v1.md" not in files(ask(client, "How long do nurses sleep?"))


def test_an_answer_never_uses_an_old_version(client: TestClient, folder: Path) -> None:
    """The file changes after it was indexed, and no job has seen it yet."""
    index(client, folder)
    question = "How long do nurses sleep after a night shift?"
    assert "sleep-study-v1.md" in files(ask(client, question))
    (folder / "papers/sleep-study-v1.md").unlink()
    write(folder / "papers/sleep-study-v2.md", b"Nurses sleep 9 hours after a night shift.", 27)
    [source, *_] = ask(client, question)["sources"]
    assert source["passage"]["name"] == "sleep-study-v2.md"
    assert "9 hours" in "".join(part["text"] for part in source["quote"])
    assert "sleep-study-v1.md" not in files(ask(client, question))


def test_nothing_from_outside_is_ever_shown(client: TestClient, folder: Path) -> None:
    """The folder of the accountant is next to the allowed one."""
    index(client, folder)
    closed = folder.parent / "accountant"
    assert client.post(f"{API}/folders", json={"path": str(closed)}).status_code == 403
    assert client.post(f"{API}/folders", json={"path": str(folder.parent)}).status_code == 403
    dotted = str(folder / ".." / "accountant")
    assert client.post(f"{API}/folders", json={"path": dotted}).status_code == 403
    assert "tax-summary.txt" not in files(ask(client, "What is the tax for Alpha?"))
    try:
        (folder / "link").symlink_to(closed, target_is_directory=True)
    except OSError:
        import _winapi

        _winapi.CreateJunction(str(closed), str(folder / "link"))
    again(client)
    assert "7,777" not in client.post(f"{API}/ask", json={"question": "tax for Alpha"}).text


def test_closing_a_folder_forgets_what_was_in_it(
    app: FastAPI, client: TestClient, folder: Path
) -> None:
    index(client, folder)
    [source, *_] = ask(client, "What is the total budget for Alpha?")["sources"]
    key = source["passage"]["key"]
    assert client.get(f"{API}/passages/{key}").status_code == 200
    assert client.get(f"{API}/contradictions").json()["contradictions"]
    [allowed] = client.get("/api/v1/folders").json()["folders"]
    client.delete(f"/api/v1/folders/{allowed['id']}")
    assert client.get(API).json()["folders"] == []
    assert ask(client, "What is the total budget for Alpha?")["status"] == "not_found"
    assert client.get(f"{API}/passages/{key}").status_code == 404
    assert client.get(f"{API}/contradictions").json()["contradictions"] == []
    assert b"interviews began" not in app.state.knowledge.index.file.read_bytes()


def test_an_old_index_gives_nothing_away(app: FastAPI, client: TestClient, folder: Path) -> None:
    """Even if passages of a closed folder are still in the index, the gate stops them."""
    index(client, folder)
    app.state.knowledge.files._folders.all = _nothing
    assert ask(client, "What is the total budget for Alpha?")["sources"] == []
    assert client.get(f"{API}/contradictions").json()["contradictions"] == []


async def _nothing() -> list[Any]:
    return []


def test_a_crash_in_the_middle_loses_and_doubles_nothing(
    app: FastAPI, client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, seen = Knowledge._read, list[str]()

    async def crash_once(self: Knowledge, *values: Any) -> int:
        if len(seen) == 6:
            seen.append("crash")
            raise OSError("The power is gone")
        seen.append(values[1].name)
        return await real(self, *values)

    monkeypatch.setattr(Knowledge, "_read", crash_once)
    monkeypatch.setattr("app.services.jobs.FIRST_WAIT", timedelta())
    [item] = index(client, folder)["folders"]
    assert item["run"]["resumed_from"] == 6
    assert counts(item["run"]) == {"changed": 14, "failed": 2}
    names = [name for name in seen if name != "crash"]
    assert len(names) == len(set(names)) == 16
    assert not app.state.knowledge.index.check()


def test_files_that_disappear_or_are_locked_do_not_stop_the_others(
    client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index(client, folder)
    real = knowledge.read_file

    def read(gate: Any, item: Any) -> Any:
        if item.name == "notes.txt":
            raise PermissionError
        if item.name == "risk-review.txt":
            Path(item.path).unlink()
        return real(gate, item)

    monkeypatch.setattr(knowledge, "read_file", read)
    for name in ("beacon/notes.txt", "alpha/risk-review.txt"):
        with (folder / "projects" / name).open("a") as file:
            file.write("\nOne more line")
    assert counts(again(client)) == {"unchanged": 14, "removed": 1, "failed": 1}
    [problem] = [p for p in client.get(API).json()["problems"] if p["name"] == "notes.txt"]
    assert problem["is_partly"] and "open in another program" in problem["problem"]
    assert "notes.txt" in files(ask(client, "Who lent the lamps, the city library?"))
    monkeypatch.undo()
    assert counts(again(client)) == {"changed": 1, "unchanged": 14}
    assert "notes.txt" not in [p["name"] for p in client.get(API).json()["problems"]]


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE passages SET text = 'Wrong' WHERE id = 3",
        "DELETE FROM passages WHERE id = 5",
        "DELETE FROM words WHERE rowid < 9",
        "UPDATE passages SET vector = x'00' WHERE id = 2",
    ],
)
def test_damage_is_noticed_and_only_that_is_repaired(
    app: FastAPI, client: TestClient, folder: Path, damage: str
) -> None:
    index(client, folder)
    store: Index = app.state.knowledge.index
    before = [(p.text, p.key) for d in store.documents() for p in store.of_document(d.id)]
    with closing(sqlite3.connect(store.file)) as database, database:
        database.execute(damage)
    app.state.knowledge.damage = store.check()
    assert client.get(API).json()["folders"][0]["state"] == "damaged"
    run = again(client, repair=True)
    assert run["is_repair"] and run["changed"] <= 1
    assert state(client)["folders"][0]["state"] == "ready"
    after = [(p.text, p.key) for d in store.documents() for p in store.of_document(d.id)]
    assert sorted(after) == sorted(before) and not store.check()


def test_a_destroyed_index_is_built_anew(app: FastAPI, client: TestClient, folder: Path) -> None:
    index(client, folder)
    file = app.state.knowledge.index.file
    with closing(sqlite3.connect(file)) as database:
        database.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    file.write_bytes(b"not a database at all" * 1000)
    assert client.get(API).json()["folders"][0]["state"] == "damaged"
    answer = client.post(f"{API}/ask", json={"question": "budget"})
    assert answer.status_code == 400 and "Repair it" in answer.json()["error"]["message"]
    assert client.get("/api/v1/jobs").status_code == 200  # Nothing else is touched.
    assert counts(again(client, repair=True)) == {"changed": 14, "failed": 2}
    assert ask(client, "What is the total budget for Alpha?")["sources"]


def test_folders_inside_each_other(client: TestClient, folder: Path) -> None:
    index(client, folder / "projects", allowed=folder)
    inner = client.post(f"{API}/folders", json={"path": str(folder / "projects/alpha")})
    assert inner.status_code == 400 and "as a part of" in inner.json()["error"]["message"]
    client.post(f"{API}/folders", json={"path": str(folder)})
    [outer] = state(client)["folders"]
    assert outer["path"] == str(folder) and counts(outer["run"])["unchanged"] == 6


def test_changes_are_noticed_without_asking(
    app: FastAPI, client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index(client, folder)
    store: Knowledge = app.state.knowledge
    portal = cast(Any, client).portal
    portal.call(store._start_where_needed)
    assert portal.call(store.store.open_jobs) == {}
    write(folder / "new.txt", b"The parrot is called Kiki.", 28)
    portal.call(store._start_where_needed)
    assert counts(state(client)["folders"][0]["run"]) == {"changed": 1, "unchanged": 16}
    folder.rename(folder.with_name("unplugged"))
    portal.call(store._start_where_needed)
    [item] = client.get(API).json()["folders"]
    assert item["state"] == "missing" and item["files"] == 17


def test_a_heavy_document_is_read_in_another_process(
    client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knowledge, "HEAVY_KINDS", (".pdf",))
    found = index(client, folder / "papers", allowed=folder)
    assert counts(found["folders"][0]["run"]) == {"changed": 3, "failed": 1}
    monkeypatch.setattr(knowledge, "LONGEST_READING_SECONDS", 0)
    write(folder / "papers/endless.pdf", b"%PDF-1.4", 9)
    assert counts(again(client)) == {"unchanged": 4, "failed": 1}


def test_the_same_text_is_shown_once_with_its_copies(client: TestClient, folder: Path) -> None:
    text = (folder / "projects/beacon/notes.txt").read_bytes()
    write(folder / "drafts/notes copy.txt", text, 26)
    index(client, folder)
    sources = ask(client, "Who has lent the lamps, the library?")["sources"]
    [found] = [source for source in sources if "notes" in source["passage"]["name"]]
    assert found["passage"]["name"] == "notes copy.txt"
    assert [Path(path).name for path in found["copies"]] == ["notes.txt"]


def test_filters_by_kind_and_date(client: TestClient, folder: Path) -> None:
    index(client, folder)
    question = "What is the budget for Alpha?"

    def kinds(**more: Any) -> set[str]:
        return {source["passage"]["kind"] for source in ask(client, question, **more)["sources"]}

    assert kinds(kinds=["word"]) == {"word"}
    assert kinds(since="2026-03-20T00:00:00Z") <= {"word", "table"}


def test_it_works_without_the_model(app: FastAPI, client: TestClient, folder: Path) -> None:
    app.state.knowledge.meaning = Meaning(folder)
    found = index(client, folder)
    assert not found["has_meaning"] and found["folders"][0]["without_meaning"] == 18
    assert "charter.md" in files(ask(client, "total budget for Alpha"))
    assert "केरल सूची.txt" in files(ask(client, "केरल सूची"))
    # Later the model is there. The next run adds only what is missing.
    app.state.knowledge.meaning = WordMeaning(Path())
    assert counts(again(client)) == {"unchanged": 16}
    assert state(client)["folders"][0]["without_meaning"] == 0
