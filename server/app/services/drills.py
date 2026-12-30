"""Breaks a practice copy of Lumi on purpose, and measures how it recovers.

Each drill works in a new temporary folder with invented data. The user's data is never touched,
and nothing leaves this computer. `python -m app drill` runs them all.
"""

import asyncio
import json
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from pydantic import SecretStr

from app.core.data_folder import create_data_folder
from app.core.database import (
    DATABASE_NAME,
    Database,
    back_up,
    find_damage,
    fingerprint,
    repair_database,
    upgrade_database,
)
from app.core.errors import LumiError
from app.core.providers import KeyRing, Provider
from app.core.records import Message, Note, Role, Task
from app.core.settings import SettingsStore
from app.repositories.records import RecordStore
from app.services.leaving import restore

HALF = 500


class DrillFailedError(LumiError):
    """Lumi did not recover as it should."""


@dataclass(frozen=True)
class Drill:
    name: str
    target: str
    """What must be true afterwards."""
    seconds: float
    """How long the recovery may take."""
    run: Callable[[Path], Awaitable[tuple[float, str]]]
    """Break something. Return the seconds of the recovery, and what was found."""


@dataclass(frozen=True)
class Outcome:
    drill: Drill
    is_passed: bool
    seconds: float
    says: str


def _require(is_true: bool, problem: str) -> None:
    if not is_true:
        raise DrillFailedError(problem)


def _new_home(home: Path, **settings: Any) -> SettingsStore:
    home.mkdir(parents=True, exist_ok=True)
    create_data_folder(home / "data")
    upgrade_database(home / "data")
    (home / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return SettingsStore(home, {})


async def _add_notes(folder: Path, count: int) -> None:
    database = Database(folder)
    records = RecordStore(database)
    try:
        for number in range(count):
            note = Note(title=f"Note {number}", text="Something worth keeping.")
            await records.create(note, Role.USER, str(uuid4()))
    finally:
        await database.close()


def _count(folder: Path) -> int:
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as database:
        [number] = database.execute("SELECT count(*) FROM records").fetchone()
        return int(number)


# Saving


async def _killed_while_saving(home: Path) -> tuple[float, str]:
    folder = _new_home(home).current.data_folder
    await _add_notes(folder, 20)

    def kill() -> None:
        child = subprocess.Popen(
            [sys.executable, "-m", "app.services.drills", str(folder)],
            stdout=subprocess.PIPE,
            text=True,
            cwd=Path(__file__).parent.parent.parent,
        )
        assert child.stdout
        said = child.stdout.readline().strip()  # It is in the middle of a save now.
        child.kill()
        child.wait()
        child.stdout.close()
        _require(said == "half", "The practice program did not start.")

    await asyncio.to_thread(kill)
    started = monotonic()
    upgrade_database(folder)
    damage, count = find_damage(folder / DATABASE_NAME), _count(folder)
    await _add_notes(folder, 1)
    seconds = monotonic() - started
    _require(not damage, f"The database is damaged: {damage}.")
    _require(count == 20, f"There are {count} notes instead of 20.")
    return seconds, f"All 20 saved notes are there, and none of the {HALF} half-saved ones."


def _save_half(folder: Path) -> None:
    """What the killed program does: begin a save, and never come to its end."""
    database = sqlite3.connect(folder / DATABASE_NAME, isolation_level=None)
    database.execute("PRAGMA cache_size = 10")  # So that much of it is on the disk already.
    database.execute("BEGIN IMMEDIATE")
    query = "SELECT sql FROM sqlite_master WHERE name = 'records'"
    assert database.execute(query).fetchone()
    names = [row[1] for row in database.execute("PRAGMA table_info(records)")]
    row = dict(zip(names, database.execute("SELECT * FROM records").fetchone(), strict=True))
    marks = ", ".join("?" * len(names))
    for number in range(HALF):
        values = row | {"id": f"half-{number}"}
        database.execute(f"INSERT INTO records VALUES ({marks})", [*values.values()])
    print("half", flush=True)
    sys.stdin.read()


async def _disk_full(home: Path) -> tuple[float, str]:
    folder = _new_home(home).current.data_folder
    await _add_notes(folder, 5)
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as database:
        [pages] = database.execute("PRAGMA page_count").fetchone()
        database.execute(f"PRAGMA max_page_count = {pages + 2}")
        problem = ""
        try:
            with database:
                database.execute("CREATE TABLE filling (text TEXT)")
                for _ in range(100):
                    database.execute("INSERT INTO filling VALUES (?)", ["x" * 10_000])
        except sqlite3.OperationalError as error:
            problem = str(error)
    _require("full" in problem, "The disk did not count as full.")
    started = monotonic()
    damage = find_damage(folder / DATABASE_NAME)
    await _add_notes(folder, 1)
    _require(not damage and _count(folder) == 6, "Something was lost.")
    return monotonic() - started, "Nothing was half saved. With free space, saving works again."


# Damaged files


async def _database_damaged(home: Path) -> tuple[float, str]:
    folder = _new_home(home).current.data_folder
    await _add_notes(folder, 30)
    copy = back_up(folder, "daily")
    before = fingerprint(copy).code
    file = folder / DATABASE_NAME
    with file.open("r+b") as opened:
        opened.seek(100)
        opened.write(b"\xff" * (file.stat().st_size // 2))
    _require(bool(find_damage(file)), "The damage was not noticed.")
    started = monotonic()
    _, kept = repair_database(folder)
    seconds = monotonic() - started
    after = fingerprint(folder / DATABASE_NAME).code
    _require(after == before, "The content is not the same as in the copy.")
    _require(kept is not None and kept.exists(), "The damaged file was thrown away.")
    return seconds, "The damage was noticed. All 30 notes are back, the damaged file was kept."


async def _settings_damaged(home: Path) -> tuple[float, str]:
    store = _new_home(home, trash_days=12)
    store.file.write_text('{"trash_days": 1', encoding="utf-8")
    started = monotonic()
    store.reload_if_changed()
    _require(store.current.trash_days == 12, "The settings from before were lost.")
    _require("line" in (store.problem or ""), "The user was not told what is wrong.")
    store.file.write_text('{"trash_days": 13}', encoding="utf-8")
    store.reload_if_changed()
    _require(store.current.trash_days == 13 and not store.problem, "The mended file did not count.")
    return monotonic() - started, "Lumi went on with the last good settings and named the line."


async def _index_damaged(home: Path) -> tuple[float, str]:
    files = home / "documents"
    files.mkdir(parents=True)
    (files / "garden.md").write_text("The apple tree was planted in 1987.", encoding="utf-8")
    async with _lumi(_new_home(home / "lumi")) as app:
        await app.state.files.allow(str(files), False)
        knowledge = app.state.knowledge
        folder = await knowledge.add(str(files))

        async def wait() -> None:
            async with asyncio.timeout(60):
                while await knowledge.store.open_jobs():
                    await asyncio.sleep(0.02)

        await wait()
        await asyncio.to_thread(knowledge.index.delete)
        file = home / "lumi" / "data" / "index.db"
        _require(len(knowledge.index.counts()) == 0, f"{file.name} is still there.")
        started = monotonic()
        await knowledge.start(folder.id, repair=True)
        await wait()
        seconds = monotonic() - started
        [found] = await knowledge.folders()
        _require(found.passages > 0, "The index is still empty.")
    return seconds, "The index was made anew from the files. Nothing of the user was in danger."


# Language models


class _BadModel(BaseChatModel):
    """Stands in for a model that is slow or broken. Nothing goes over the network."""

    does: str

    @property
    def _llm_type(self) -> str:
        return "drill"

    def bind_tools(self, tools: Any, **options: Any) -> Any:
        return self

    def _generate(self, *arguments: Any, **options: Any) -> ChatResult:
        raise NotImplementedError

    async def _astream(self, *arguments: Any, **options: Any) -> AsyncIterator[Any]:
        if self.does == "sleep":
            await asyncio.sleep(600)
        if self.does == "fail":
            raise ConnectionError
        yield ChatGenerationChunk(message=AIMessageChunk(content="Here I am."))


async def _ask(home: Path, first: str, others: str) -> tuple[float, Message, Message]:
    settings = {"model_tries": 1, "model_timeout_seconds": 5, "learn_from_chats": False}
    store = _new_home(home, **settings)
    keys = KeyRing({"ANTHROPIC_API_KEY": "only-for-a-drill"})
    asked: list[str] = []

    def make(_: Provider, __: str, name: str) -> BaseChatModel:
        asked.append(name)
        return _BadModel(does=first if len(asked) == 1 else others)

    async with _lumi(store, keys) as app:
        app.state.gateway.maker = make
        started = monotonic()
        said, reply = await app.state.chat.send("Are you there?", None, uuid4(), "general")
        async for line in app.state.chat.read(reply.id, 0):
            if line.end:
                break
        seconds = monotonic() - started
        records = app.state.records
        return seconds, await records.get(said.id), await records.get(reply.id)


async def _model_slow(home: Path) -> tuple[float, str]:
    seconds, _, reply = await _ask(home, "sleep", "answer")
    _require(reply.text == "Here I am.", "No other model answered.")
    return seconds, "After 5 s of silence, another model was asked and answered."


async def _models_down(home: Path) -> tuple[float, str]:
    seconds, said, reply = await _ask(home, "fail", "fail")
    _require(said.text == "Are you there?", "The question was lost.")
    _require("no connection" in reply.problem, "The user was not told what is wrong.")
    return seconds, "The question was kept, and the chat says which model failed and why."


# A new computer


async def _new_computer(home: Path) -> tuple[float, str]:
    async with _lumi(_new_home(home / "old")) as app:
        await app.state.records.create(Task(title="Water the plants"), Role.USER, str(uuid4()))
        file = await app.state.leaving.export()
        moved = home / "export.zip"
        moved.write_bytes(file.read_bytes())
    new = _new_home(home / "new")
    started = monotonic()
    done = await asyncio.to_thread(restore, home / "new", new, moved, False)
    seconds = monotonic() - started
    _require(done.is_same is True, "The content is not the same.")
    _require(_count(new.current.data_folder) == 1, "The task is not there.")
    return seconds, f"The content is exactly the same. Fingerprint: {done.content.code}"


@asynccontextmanager
async def _lumi(store: SettingsStore, keys: KeyRing | None = None) -> AsyncIterator[FastAPI]:
    from app.main import create_app

    app = create_app(store, SecretStr("only-for-a-drill"), keys or KeyRing({}))
    async with app.router.lifespan_context(app):
        yield app


DRILLS = (
    Drill("Lumi dies in the middle of a save", "Everything that was saved is there, and nothing "
          "is half there", 5, _killed_while_saving),
    Drill("The disk is full", "The save fails as a whole, and works later", 5, _disk_full),
    Drill("The database is damaged", "Back to the last daily copy with one command", 30,
          _database_damaged),
    Drill("The settings file is damaged", "Lumi goes on with the settings from before", 2,
          _settings_damaged),
    Drill("The search index is lost", "It is made anew from the files", 30, _index_damaged),
    Drill("A model does not answer", "Another model answers", 10, _model_slow),
    Drill("No model can be reached", "A clear message, and the question is kept", 10,
          _models_down),
    Drill("The computer is lost", "An export brings back exactly the same content", 30,
          _new_computer),
)  # fmt: skip


async def run_drill(drill: Drill) -> Outcome:
    with tempfile.TemporaryDirectory(prefix="lumi-drill-", ignore_cleanup_errors=True) as name:
        try:
            seconds, says = await drill.run(Path(name).resolve())
        except DrillFailedError as error:
            return Outcome(drill, False, 0, str(error))
        except Exception as error:
            return Outcome(drill, False, 0, f"Something else went wrong ({type(error).__name__}).")
    if seconds > drill.seconds:
        return Outcome(drill, False, seconds, f"Too slow. {says}")
    return Outcome(drill, True, seconds, says)


if __name__ == "__main__":
    _save_half(Path(sys.argv[1]))
