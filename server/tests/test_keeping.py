"""Links between records, the trash, and the rules for how long data is kept."""

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from app import cli
from app.core.database import (
    BACKUP_FOLDER,
    DATABASE_NAME,
    PREVIOUS_RELEASE,
    Database,
    DatabaseError,
    back_up,
    undo_upgrade,
    upgrade_database,
)
from app.core.observability import FOLDER_NAME, Recorder
from app.core.records import (
    Conversation,
    Event,
    Message,
    Note,
    Project,
    Record,
    RecordError,
    Repeat,
    Role,
    Task,
    TaskStatus,
)
from app.core.settings import SettingsStore
from app.repositories.records import NotFoundError, RecordStore
from app.services import keeping
from app.services.keeping import apply_rules
from tests.conftest import undo_until

ME = Role.USER
NOW = datetime.now(UTC)
DONE = TaskStatus.DONE


def days(number: float) -> timedelta:
    return timedelta(days=number)


@pytest.fixture
def folder(store: SettingsStore) -> Path:
    return store.current.data_folder


def with_records(folder: Path, work: Callable[[RecordStore], Awaitable[None]]) -> None:
    async def run() -> None:
        database = Database(folder)
        try:
            await work(RecordStore(database))
        finally:
            await database.close()

    asyncio.run(run())


async def save(records: RecordStore, *items: Record) -> None:
    for item in items:
        await records.create(item, ME, f"create {item.id}")


def stored_text(folder: Path) -> bytes:
    """Everything on the disk, also what the database no longer shows."""
    return b"".join(file.read_bytes() for file in folder.glob(f"{DATABASE_NAME}*"))


def test_deleted_project_leaves_its_tasks_and_comes_back_with_its_links(
    store: SettingsStore, folder: Path
) -> None:
    async def work(records: RecordStore) -> None:
        project = Project(title="Alpha")
        task = Task(title="Send budget", project_id=project.id)
        await save(records, project, task)
        assert await records.count_linked(project.id) == 1

        await records.delete(project.id)
        with pytest.raises(NotFoundError):
            await records.get(project.id)
        assert await records.get(task.id) == task

        await records.restore(project.id)
        assert await records.get(project.id) == project
        assert await records.count_linked(project.id) == 1

        # Removed for good: the task stays, can be changed, and then has no project.
        await records.delete(project.id)
        await apply_rules(records, store, NOW + days(31))
        with pytest.raises(NotFoundError, match="removed for good"):
            await records.restore(project.id)
        changed = await records.update(task.id, 1, {"priority": "high"}, ME, "change")
        assert isinstance(changed, Task) and changed.project_id is None
        old = await records.restore_version(task.id, 1, 2, ME, "restore")
        assert isinstance(old, Task) and old.project_id is None

    with_records(folder, work)


def test_deleted_conversation_takes_its_messages_with_it(
    store: SettingsStore, folder: Path
) -> None:
    async def work(records: RecordStore) -> None:
        chat = Conversation(title="Plans")
        message = Message(conversation_id=chat.id, role=ME, text="Very private words")
        await save(records, chat, message)

        await records.delete(chat.id)
        with pytest.raises(NotFoundError):
            await records.get(message.id)
        await records.restore(chat.id)
        assert await records.get(message.id) == message

        await records.delete(chat.id)
        await apply_rules(records, store, NOW + days(31))

    with_records(folder, work)
    left = stored_text(folder)
    assert b"Very private words" not in left and b"private" not in left  # Also not in the search


def test_link_must_lead_to_the_right_kind(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        note, task = Note(title="A note"), Task(title="No project")
        await save(records, note, task)
        with pytest.raises(RecordError, match="project does not exist"):
            await save(records, Task(title="Wrong link", project_id=note.id))
        with pytest.raises(RecordError, match="project does not exist"):
            await records.update(task.id, 1, {"project_id": str(note.id)}, ME, "link")
        with pytest.raises(RecordError, match="conversation does not exist"):
            await save(records, Message(conversation_id=note.id, role=ME, text="Hello"))

    with_records(folder, work)


def test_trash_keeps_items_for_its_full_time(store: SettingsStore, folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        kept, removed = Note(title="Old pricing ideas"), Note(title="Secret plan")
        await save(records, kept, removed)
        await records.delete(removed.id)
        [item] = await records.trash()
        assert item.record == removed

        await apply_rules(records, store, NOW + days(29))
        await records.delete(removed.id)  # Deleting again does not start the time again.
        assert await records.trash() == [item]

        await apply_rules(records, store, NOW + days(31))
        assert await records.trash() == []
        assert await records.get(kept.id) == kept

    with_records(folder, work)
    assert b"Secret plan" not in stored_text(folder)


def test_only_forgotten_items_go_to_the_trash_by_themselves(
    store: SettingsStore, folder: Path
) -> None:
    async def work(records: RecordStore) -> None:
        past: dict[str, Any] = {"created_at": NOW - days(400), "updated_at": NOW - days(400)}
        finished = Task(title="Finished", status=DONE, **past)
        quiet, used = Conversation(title="Quiet", **past), Conversation(title="Used", **past)
        await save(
            records,
            finished,
            quiet,
            used,
            Message(conversation_id=used.id, role=ME, text="Yesterday"),
            Task(title="Still open", **past),
            Note(title="Old note", **past),
            Project(title="Old project", **past),
            Task(title="Finished lately", status=DONE),
        )
        assert {item.record.id for item in await records.old_items(NOW - days(365))} == {
            finished.id,
            quiet.id,
        }

        await apply_rules(records, store, NOW)
        assert {item.record.id for item in await records.trash()} == {finished.id, quiet.id}

        # What the user brings back is not thrown away again the next day.
        await records.restore(finished.id)
        await apply_rules(records, store, NOW + days(1))
        assert [item.record.id for item in await records.trash()] == [quiet.id]

    with_records(folder, work)


def test_old_versions_count_from_when_they_were_replaced(
    store: SettingsStore, folder: Path
) -> None:
    async def work(records: RecordStore) -> None:
        old = NOW - days(800)
        note = Note(title="Recipe", text="Original", created_at=old, updated_at=old)
        await save(records, note)
        await records.update(note.id, 1, {"text": "Rewritten"}, ME, "rewrite")

        await apply_rules(records, store, NOW + days(300))
        assert len(await records.history(note.id)) == 2

        await apply_rules(records, store, NOW + days(370))
        assert [version.number for version in await records.history(note.id)] == [2]
        assert (await records.get(note.id)).version == 2

    with_records(folder, work)


def test_quick_saves_are_thinned_out_once_and_only_after_a_day(
    store: SettingsStore, folder: Path
) -> None:
    note = Note(title="Typing")

    async def work(records: RecordStore) -> None:
        await save(records, note)
        for number in range(1, 7):
            await records.update(note.id, number, {"text": f"Text {number}"}, ME, f"save {number}")

    with_records(folder, work)

    # Spread the saves over 14 minutes: two in each five minutes of the clock.
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection, connection:
        for number, minute in enumerate((0, 2, 5, 9, 10, 11, 14), start=1):
            time = f"2026-03-02T09:{minute:02}:00.000000+00:00"
            connection.execute("UPDATE versions SET saved_at = ? WHERE version = ?", (time, number))

    async def tidy(records: RecordStore) -> None:
        shown = await records.history(note.id)
        await apply_rules(records, store, datetime(2026, 3, 2, 20, tzinfo=UTC))
        assert (await records.get_version(note.id, 1)).version == 1
        for _ in range(3):
            await apply_rules(records, store, datetime(2026, 3, 4, tzinfo=UTC))
            assert await records.history(note.id) == shown
        assert [version.number for version in shown] == [7, 4, 2]
        with pytest.raises(NotFoundError):
            await records.get_version(note.id, 1)

    with_records(folder, tidy)


def test_old_backups_and_activity_are_removed(
    store: SettingsStore, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keeping, "recorder", Recorder())
    back_up(folder, "0001")
    day = folder / FOLDER_NAME / NOW.date().isoformat()
    day.mkdir(parents=True)

    with_records(folder, lambda records: apply_rules(records, store, NOW + days(29)))
    assert day.exists() and len(list((folder / BACKUP_FOLDER).iterdir())) == 1

    with_records(folder, lambda records: apply_rules(records, store, NOW + days(92)))
    assert not day.exists() and list((folder / BACKUP_FOLDER).iterdir()) == []


# Changing the structure with data in it


def old_task(number: int, version: int, project: str | None) -> dict[str, object]:
    time = "2026-03-02T09:00:00Z"
    return {
        "format": 1,
        "kind": "task",
        "id": f"019cb0f1-0000-7000-8000-00000000000{number}",
        "version": version,
        "created_at": time,
        "updated_at": time,
        "title": f"Task {number}",
        "status": "open",
        "priority": "high",
        "due": None,
        "project": project,
        "notes": "",
    }


@pytest.fixture
def old_folder(tmp_path: Path) -> Path:
    """A database as the release before projects left it."""
    folder = tmp_path / "old"
    folder.mkdir()
    upgrade_database(folder)
    undo_until(folder, "0001")
    current = [old_task(1, 2, "Alpha"), old_task(2, 1, " alpha "), old_task(3, 1, None)]
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection, connection:
        for task in current:
            connection.execute(
                "INSERT INTO records (id, kind, version, created_at, updated_at, content) "
                "VALUES (?, 'task', ?, '2026', '2026', ?)",
                (task["id"], task["version"], json.dumps(task)),
            )
        for task in [old_task(1, 1, "Beacon"), *current]:
            connection.execute(
                "INSERT INTO versions (record_id, version, saved_at, author, content) "
                "VALUES (?, ?, '2026-03-02T09:00:00+00:00', 'user', ?)",
                (task["id"], task["version"], json.dumps(task)),
            )
    return folder


def read_all(folder: Path, sql_text: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection:
        return connection.execute(sql_text).fetchall()


def test_project_names_become_projects_and_back(old_folder: Path) -> None:
    before = read_all(old_folder, "SELECT id, content FROM versions ORDER BY id")

    assert upgrade_database(old_folder) is True

    titles = "SELECT content ->> 'title' FROM records WHERE kind = 'project' ORDER BY 1"
    assert read_all(old_folder, titles) == [("Alpha",), ("Beacon",)]

    async def work(records: RecordStore) -> None:
        first, second, third = [
            await records.get(UUID(str(old_task(number, 1, None)["id"]))) for number in (1, 2, 3)
        ]
        assert isinstance(first, Task) and isinstance(second, Task) and isinstance(third, Task)
        assert first.project_id is not None and first.project_id == second.project_id
        assert third.project_id is None
        assert (first.title, first.version) == ("Task 1", 2)
        assert await records.count_linked(first.project_id) == 2
        old = await records.restore_version(first.id, 1, 2, ME, "restore")
        assert isinstance(old, Task) and old.project_id
        project = await records.get(old.project_id)
        assert isinstance(project, Project) and project.title == "Beacon"

    with_records(old_folder, work)
    undo_until(old_folder, "0001")

    after = read_all(old_folder, "SELECT id, content FROM versions ORDER BY id")
    changed_back = [json.loads(str(content)) for _, content in after]
    expected = [json.loads(str(content)) for _, content in before]
    expected[2]["project"] = "Alpha"  # " alpha " and "Alpha" were the same project.
    assert changed_back[:4] == expected
    assert read_all(old_folder, titles) == []


def test_event_goes_back_to_the_previous_release_and_forward_again(folder: Path) -> None:
    project = Project(title="Alpha")
    day = date(2026, 3, 2)
    meeting = Event(
        title="Alpha weekly",
        start=day,
        end=day,
        location="Room 4B",
        project_id=project.id,
        repeat=Repeat(every="week"),
    )

    async def work(records: RecordStore) -> None:
        await save(records, project, meeting)
        assert await records.count_linked(project.id) == 1

    async def look(records: RecordStore) -> None:
        loaded = await records.get(meeting.id)
        assert isinstance(loaded, Event)
        assert (loaded.title, loaded.start, loaded.repeat) == ("Alpha weekly", day, None)
        assert await records.count_linked(project.id) == 0

    with_records(folder, work)
    undo_until(folder, "0003")
    [content] = read_all(folder, "SELECT content FROM versions WHERE content ->> 'kind' = 'event'")
    old = json.loads(str(content[0]))
    assert (old["format"], old["start"]) == (1, "2026-03-02")
    assert not {"repeat", "exceptions", "location", "project_id"} & old.keys()
    upgrade_database(folder)
    with_records(folder, look)


def test_undo_upgrade_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LUMI_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("app.cli.is_answering", lambda _: False)
    cli.main(["setup"])
    folder = tmp_path / "home" / "data"
    upgrade_database(folder)

    assert cli.main(["undo-upgrade"]) == 2
    assert "--confirm" in capsys.readouterr().err
    assert upgrade_database(folder) is False

    assert cli.main(["undo-upgrade", "--confirm"]) == 0
    assert len(list((folder / BACKUP_FOLDER).iterdir())) == 1
    assert read_all(folder, "SELECT version_num FROM alembic_version") == [(PREVIOUS_RELEASE,)]
    with pytest.raises(DatabaseError, match="no earlier structure"):
        for _ in range(20):
            undo_upgrade(folder)
    assert upgrade_database(folder) is True
