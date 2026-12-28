import asyncio
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from itertools import count
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest

from app.core.database import Database, upgrade_database
from app.core.records import Event, Note, Priority, Record, RecordError, Role, Task
from app.repositories.records import (
    ChangedElsewhereError,
    NotFoundError,
    RecordStore,
    Version,
    combine_text,
    last_of_each_sitting,
)

ME, LUMI = Role.USER, Role.ASSISTANT
SERVER = Path(__file__).parent.parent
_numbers = count()


def new_id() -> str:
    return f"save-{next(_numbers)}"


@asynccontextmanager
async def open_store(folder: Path) -> AsyncIterator[RecordStore]:
    upgrade_database(folder)
    database = Database(folder)
    try:
        yield RecordStore(database)
    finally:
        await database.close()


def with_store(folder: Path, work: Callable[[RecordStore], Awaitable[None]]) -> None:
    async def run() -> None:
        async with open_store(folder) as store:
            await work(store)

    asyncio.run(run())


def test_every_change_is_kept_and_can_be_restored(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        note = Note(title="Plan", text="Useful words", tags=("Alpha",))
        await store.create(note, ME, new_id())
        await store.update(note.id, 1, {"text": "Rewritten"}, LUMI, new_id())

        restored = await store.restore_version(note.id, 1, 2, ME, new_id())

        assert restored == await store.get(note.id)
        assert isinstance(restored, Note)
        assert (restored.version, restored.text, restored.tags) == (3, "Useful words", ("Alpha",))
        assert restored.created_at == note.created_at
        rewritten = await store.get_version(note.id, 2)
        assert isinstance(rewritten, Note) and rewritten.text == "Rewritten"
        assert [(v.number, v.author, v.remark) for v in await store.history(note.id)] == [
            (3, ME, "Restored version 1"),
            (2, LUMI, None),
            (1, ME, None),
        ]

    with_store(tmp_path, work)


def test_changes_to_different_fields_are_both_kept(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        task = Task(title="Send budget")
        await store.create(task, ME, new_id())
        await asyncio.gather(
            store.update(task.id, 1, {"priority": "high"}, ME, new_id()),
            store.update(task.id, 1, {"due": "2026-03-06"}, LUMI, new_id()),
        )

        saved = await store.get(task.id)
        assert isinstance(saved, Task)
        assert (saved.version, saved.priority, saved.due) == (3, Priority.HIGH, date(2026, 3, 6))

    with_store(tmp_path, work)


def test_changes_to_the_same_field_are_left_to_the_user(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        note = Note(title="Cutover", text="22:00–02:00")
        await store.create(note, ME, new_id())
        await store.update(note.id, 1, {"text": "22:00–03:00", "pinned": True}, LUMI, new_id())

        with pytest.raises(ChangedElsewhereError) as caught:
            await store.update(note.id, 1, {"text": "21:00–02:00"}, ME, new_id())

        conflict = caught.value
        texts = [getattr(item, "text", "") for item in (conflict.mine, conflict.theirs)]
        assert (conflict.fields, texts) == (["text"], ["21:00–02:00", "22:00–03:00"])
        assert conflict.base == note
        assert "21:00" not in str(conflict)
        assert (await store.get(note.id)).version == 2

        # Keeping mine is a normal save that starts from their version.
        kept = await store.update(note.id, 2, {"text": "21:00–02:00"}, ME, new_id())
        assert kept.version == 3

    with_store(tmp_path, work)


def test_same_change_on_both_sides_is_no_conflict_and_no_new_version(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        task = Task(title="Call dentist")
        await store.create(task, ME, new_id())
        await store.update(task.id, 1, {"status": "done"}, ME, new_id())

        assert (await store.update(task.id, 1, {"status": "done"}, LUMI, new_id())).version == 2

    with_store(tmp_path, work)


def test_changes_that_do_not_fit_together_are_left_to_the_user(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        event = Event(title="Offsite", start=date(2026, 3, 12), end=date(2026, 3, 20))
        await store.create(event, ME, new_id())
        await store.update(event.id, 1, {"end": "2026-03-13"}, LUMI, new_id())

        with pytest.raises(ChangedElsewhereError) as caught:
            await store.update(event.id, 1, {"start": "2026-03-18"}, ME, new_id())
        assert caught.value.fields == ["start"]

    with_store(tmp_path, work)


def test_repeated_save_is_done_once(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        note = Note(title="Train notes")
        first, second = new_id(), new_id()
        for _ in range(3):
            assert await store.create(note, ME, first) == note
        saves = [store.update(note.id, 1, {"text": "Typed once"}, ME, second) for _ in range(3)]
        assert [saved.version for saved in await asyncio.gather(*saves)] == [2, 2, 2]

        # The answer stays the same, even if someone saved something newer in between.
        await store.update(note.id, 2, {"text": "Newer"}, LUMI, new_id())
        repeated = await store.update(note.id, 1, {"text": "Typed once"}, ME, second)
        assert (repeated.version, (await store.get(note.id)).version) == (2, 3)

        with pytest.raises(RecordError, match="another record"):
            await store.create(Note(title="Other"), ME, first)
        with pytest.raises(RecordError, match="exists already"):
            await store.create(note, ME, new_id())

    with_store(tmp_path, work)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"title": ""}, "Check: title"),
        ({"due": "31 Feb"}, "Check: due"),
        ({"colour": "red"}, "Check: colour"),
        ({"version": 9}, "cannot be changed: version"),
        ({"id": str(uuid7())}, "cannot be changed: id"),
    ],
)
def test_wrong_change_saves_nothing(tmp_path: Path, changes: dict[str, Any], message: str) -> None:
    async def work(store: RecordStore) -> None:
        task = Task(title="Unchanged")
        await store.create(task, ME, new_id())
        with pytest.raises(RecordError, match=message):
            await store.update(task.id, 1, changes, ME, new_id())
        assert await store.get(task.id) == task

    with_store(tmp_path, work)


def test_missing_records_and_versions_are_explained(tmp_path: Path) -> None:
    async def work(store: RecordStore) -> None:
        with pytest.raises(NotFoundError):
            await store.get(uuid7())
        note = Note(title="One version")
        await store.create(note, ME, new_id())
        with pytest.raises(NotFoundError, match="no longer kept"):
            await store.get_version(note.id, 5)

    with_store(tmp_path, work)


def make_versions(*steps: tuple[float, Role, str | None]) -> list[Version]:
    start = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    return [
        Version(number, start + timedelta(minutes=minutes), author, remark)
        for number, (minutes, author, remark) in enumerate(steps, start=1)
    ]


def test_quick_saves_are_shown_as_one_version() -> None:
    versions = make_versions(
        (0, ME, None),
        (2, ME, None),
        (4, ME, None),  # The last save of the first five minutes
        (6, ME, None),
        (7, LUMI, None),  # Another author
        (8, ME, None),
        (9, ME, "Restored version 1"),  # A step of its own
        (9.5, ME, None),
    )

    shown = [version.number for version in last_of_each_sitting(versions)]

    assert shown == [3, 4, 5, 6, 7, 8]
    assert last_of_each_sitting([]) == []


BASE = "Window\n22:00\nFreeze\nRollback\n"


@pytest.mark.parametrize(
    ("mine", "theirs", "expected", "to_check"),
    [
        (BASE, "Window\n23:00\nFreeze\nRollback\n", "Window\n23:00\nFreeze\nRollback\n", []),
        (
            "Window\n22:00\nFreeze\nRollback: old platform\n",
            "Window\n23:00\nFreeze\nRollback\n",
            "Window\n23:00\nFreeze\nRollback: old platform\n",
            [],
        ),
        (
            "Window\n21:00\nFreeze\nRollback\n",
            "Window\n23:00\nFreeze\nRollback\n",
            "Window\n21:00\n23:00\nFreeze\nRollback\n",
            [2, 3],
        ),
        ("Window\n22:00\nRollback\n", BASE + "Tests", "Window\n22:00\nRollback\nTests", []),
        (BASE + "Mine", BASE + "Theirs", BASE + "Mine\nTheirs", [5, 6]),
        ("", BASE, "", []),
        (BASE + "Same", BASE + "Same", BASE + "Same", []),
    ],
)
def test_texts_are_combined_line_by_line(
    mine: str, theirs: str, expected: str, to_check: list[int]
) -> None:
    assert combine_text(BASE, mine, theirs) == (expected, to_check)


SAVE_FOREVER = """
import asyncio, sys
from pathlib import Path
from app.core.database import Database
from app.core.records import Note, Role
from app.repositories.records import RecordStore

async def main():
    store = RecordStore(Database(Path(sys.argv[1])))
    note = await store.create(Note(title="Battery"), Role.USER, "0")
    print(note.id, flush=True)
    while True:
        text = f"text {note.version} " * 2000
        note = await store.update(note.id, note.version, {"text": text}, Role.USER, text[:20])
        print(note.version, flush=True)

asyncio.run(main())
"""


def test_nothing_saved_is_lost_when_lumi_is_killed(tmp_path: Path) -> None:
    upgrade_database(tmp_path)
    command = [sys.executable, "-c", SAVE_FOREVER, str(tmp_path)]
    with subprocess.Popen(command, cwd=SERVER, stdout=subprocess.PIPE, text=True) as process:
        assert process.stdout
        note_id = UUID(process.stdout.readline().strip())
        reported = [int(process.stdout.readline()) for _ in range(20)]
        process.kill()  # Stops it at once, in the middle of whatever it does.
        reported += [int(line) for line in process.stdout if re.fullmatch(r"\d+\n", line)]

    async def work(store: RecordStore) -> None:
        saved: Record = await store.get(note_id)
        assert saved.version >= reported[-1]
        assert await store.get_version(note_id, saved.version) == saved
        await store.update(note_id, saved.version, {"text": "Still works"}, ME, new_id())

    with_store(tmp_path, work)
