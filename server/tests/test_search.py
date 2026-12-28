import asyncio
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from app.core.database import DATABASE_NAME, Database, upgrade_database
from app.core.records import (
    Conversation,
    Message,
    Moment,
    Note,
    Priority,
    Project,
    Record,
    Role,
    Task,
    TaskStatus,
)
from app.repositories.records import Found, Page, Query, RecordStore, Sort
from tests.conftest import undo_until

ME = Role.USER


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    upgrade_database(tmp_path)
    return tmp_path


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


def titles(page: Page) -> list[str]:
    return [getattr(found.record, "title", "") for found in page.items]


def marked(found: Found) -> list[str]:
    return [part.text for part in found.title + found.extract if part.is_match]


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("cutover", ["Cutover plan", "Train notes"]),  # A match in the title comes first.
        ("CUTOV", ["Cutover plan", "Train notes"]),
        ("cutover ahmed", ["Train notes"]),
        ("cafe zurich", ["Café in Zürich"]),
        ("मीटिंग", ["कल की मीटिंग"]),
        ("मीट alpha", ["कल की मीटिंग"]),
        ("logistics", ["Cutover plan"]),  # A tag
        ("rohan@example.com", ["Café in Zürich"]),
        ('"cutover', ["Cutover plan", "Train notes"]),
        ("cutover --", ["Cutover plan", "Train notes"]),
        ("cutover\0", ["Cutover plan", "Train notes"]),
        ("cutover NOT ahmed", ["Train notes"]),  # NOT is the start of "notes", not a command.
        ("title:cutover", []),
        ("' OR 1=1 --", []),
        ("*", []),
        ("🎉", []),
        ("missing", []),
    ],
)
def test_search_finds_words_and_never_fails(folder: Path, typed: str, expected: list[str]) -> None:
    async def work(records: RecordStore) -> None:
        await save(
            records,
            Note(title="Train notes", text="Remember to ask Ahmed about cutover testing 🎉"),
            Note(title="Cutover plan", text="Saturday night", tags=("logistics",)),
            Note(title="Café in Zürich", text="Write to rohan@example.com"),
            Task(title="कल की मीटिंग", notes="Alpha के बारे में"),
        )
        page = await records.find(Query(words=typed, sort=Sort.BEST))
        assert titles(page) == expected
        assert page.total == len(expected)

    with_records(folder, work)


def test_matches_are_marked_in_an_extract(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        text = "First words. " * 30 + "The cutover window is Saturday. " + "Last words. " * 30
        await save(records, Note(title="Cutover plan", text=text))
        [found] = (await records.find(Query(words="cut"))).items
        assert marked(found) == ["Cutover", "cutover"]
        extract = "".join(part.text for part in found.extract)
        assert extract.startswith("…") and "window is Saturday" in extract and len(extract) < 250

        [listed] = (await records.find(Query())).items
        assert (marked(listed), listed.title[0].text, listed.extract) == ([], "Cutover plan", [])

    with_records(folder, work)


def test_words_from_an_old_version_can_be_found_on_request(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        note = Note(title="Ideas", text="The useful sentence")
        await save(records, note)
        await records.update(note.id, 1, {"text": "The useful sentence, longer"}, ME, "a")
        await records.update(note.id, 2, {"text": "Something else"}, ME, "b")

        assert (await records.find(Query(words="useful"))).items == []
        page = await records.find(Query(words="useful", old_versions=True))
        assert page.total == 1
        assert page.items[0].old_version == 2  # The newest version that has the word
        assert page.items[0].record == await records.get(note.id)

        [current] = (await records.find(Query(words="ideas", old_versions=True))).items
        assert current.old_version is None

    with_records(folder, work)


def test_deleted_items_and_messages_of_deleted_chats_are_not_found(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        note, chat = Note(title="Budget"), Conversation(title="Money")
        message = Message(conversation_id=chat.id, role=ME, text="What is the budget?")
        await save(records, note, chat, message)
        words = Query(words="budget", old_versions=True)
        assert (await records.find(words)).total == 2

        await records.delete(note.id)
        assert [found.record for found in (await records.find(words)).items] == [message]
        await records.delete(chat.id)
        assert (await records.find(words)).total == 0
        await records.restore(chat.id)
        assert (await records.find(words)).total == 1

        await records.empty_trash(datetime.now(UTC) + timedelta(days=1))
        assert (await records.find(words)).total == 1

    with_records(folder, work)


def test_tasks_can_be_filtered_and_sorted(folder: Path) -> None:
    india = "Asia/Kolkata"

    def at(text: str) -> Moment:
        return Moment(at=datetime.fromisoformat(text), zone="UTC")

    async def work(records: RecordStore) -> None:
        alpha = Project(title="Alpha")
        # In India, 3 March starts at 18:30 on 2 March in UTC.
        await save(
            records,
            alpha,
            Task(title="b early", due=at("2026-03-02T18:30:00Z"), priority=Priority.HIGH),
            Task(title="A whole day", due=date(2026, 3, 3), project_id=alpha.id),
            Task(title="late", due=at("2026-03-03T18:29:59Z"), status=TaskStatus.DONE),
            Task(title="before", due=at("2026-03-02T18:29:59Z"), priority=Priority.LOW),
            Task(title="after", due=at("2026-03-03T18:30:00Z")),
            Task(title="never"),
            Note(title="Not a task"),
        )

        async def find(**parts: object) -> list[str]:
            return titles(await records.find(Query(kinds=("task",), **parts)))  # type: ignore[arg-type]

        today = (date(2026, 3, 3), india)
        assert await find(due=today, sort=Sort.TITLE, descending=False) == [
            "A whole day",
            "b early",
            "late",
        ]
        assert await find(due=today, status=TaskStatus.DONE) == ["late"]
        assert await find(project_id=alpha.id) == ["A whole day"]
        assert await find(project_id=alpha.id, words="late") == []
        by_date = ["before", "b early", "A whole day", "late", "after", "never"]
        assert await find(sort=Sort.DUE, descending=False) == by_date
        assert (await find(sort=Sort.DUE))[-1] == "never"  # No date is always last.
        assert (await find(sort=Sort.PRIORITY))[0] == "b early"
        assert (await find(sort=Sort.PRIORITY))[-1] == "before"

    with_records(folder, work)


def test_pages_show_every_item_once(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        same = datetime(2026, 3, 2, tzinfo=UTC)
        await save(
            records,
            *(Note(title="Same", updated_at=same, pinned=number < 3) for number in range(25)),
        )
        for words in ("", "same"):
            seen: list[UUID] = []
            for offset in (0, 10, 20, 30):
                page = await records.find(Query(words=words, offset=offset, limit=10))
                assert page.total == 25
                seen += [found.record.id for found in page.items]
            assert len(seen) == len(set(seen)) == 25
        assert (await records.find(Query(pinned=True, limit=0))).total == 3

    with_records(folder, work)


def test_what_was_saved_before_the_search_existed_is_found(folder: Path) -> None:
    async def work(records: RecordStore) -> None:
        await save(records, Note(title="Older than the search", tags=("history",)))

    async def look(records: RecordStore) -> None:
        assert (await records.find(Query(words="older history"))).total == 1

    with_records(folder, work)
    undo_until(folder, "0002")
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection:
        assert connection.execute("SELECT count(*) FROM search").fetchone() == (0,)
    upgrade_database(folder)
    with_records(folder, look)
