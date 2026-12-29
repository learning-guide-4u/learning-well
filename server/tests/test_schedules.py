"""When reminders and the briefing are due, also after a weekend off, a trip and a clock change."""

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.core.database import DATABASE_NAME, Database, upgrade_database
from app.core.records import Conversation, Event, Message, Moment, Reminder, Role, Task
from app.repositories.records import RecordStore
from app.repositories.work import Job, WorkStore
from app.services.schedules import make_plan, plan_due, write_briefing
from tests.conftest import undo_until

INDIA, ZURICH = "Asia/Kolkata", "Europe/Zurich"


def at(text: str, zone: str = INDIA) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone)).astimezone(UTC)


def reminder(start: str, zone: str = INDIA, **values: Any) -> Reminder:
    made = at("2026-01-01T00:00")
    return Reminder.model_validate(
        {
            "title": "Status to Rahul",
            "start": Moment(at=at(start, zone), zone=zone),
            "created_at": made,
            "updated_at": made,
            **values,
        }
    )


def due(item: Reminder, now: datetime, since: datetime | None = None) -> list[Job]:
    """Plan at one moment, and then again later, as if Lumi was off in between."""
    if since:
        item = item.model_copy(update={"updated_at": since})
    return make_plan(item, False, None, now)[1]


def test_a_reminder_rings_once_at_its_time() -> None:
    item = reminder("2026-03-02T09:00")
    plan, jobs = make_plan(item, False, None, at("2026-03-02T08:59"))
    assert jobs == [] and plan.next_at == at("2026-03-02T09:00")

    plan, jobs = make_plan(item, False, plan, at("2026-03-02T09:00"))

    assert [(job.due_at, job.missed) for job in jobs] == [(at("2026-03-02T09:00"), "")]
    assert plan.next_at is None
    assert make_plan(item, False, plan, at("2026-03-02T09:01"))[1] == []


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("late", [("late", 1), ("late", 1), ("late", 1)]),
        ("merge", [("merged", 3)]),
        ("drop", [("dropped", 3)]),
    ],
)
def test_each_rule_for_missed_times(rule: str, expected: list[tuple[str, int]]) -> None:
    item = reminder("2026-03-06T09:00", repeat={"every": "day"}, missed=rule)
    jobs = due(item, at("2026-03-08T10:00"))
    assert [(job.missed, job.times) for job in jobs] == expected
    assert all(job.status == ("dropped" if rule == "drop" else "waiting") for job in jobs)


def test_a_missed_time_joins_the_one_that_is_due_now() -> None:
    item = reminder("2026-03-06T09:00", repeat={"every": "day"}, missed="merge")
    [job] = due(item, at("2026-03-08T09:00"))
    assert (job.due_at, job.times) == (at("2026-03-08T09:00"), 3)


def test_a_long_time_off_does_not_ring_a_hundred_times() -> None:
    item = reminder("2026-01-01T09:00", repeat={"every": "day"})
    jobs = due(item, at("2026-04-10T10:00"))
    assert [job.missed for job in jobs] == ["late"] * 10 + ["dropped"]
    assert jobs[-1].times == 90


def test_a_repeating_reminder_follows_the_clock_of_its_zone() -> None:
    # Europe changes its clocks on 29 March 2026.
    item = reminder("2026-03-28T09:00", ZURICH, repeat={"every": "day"})
    plan, _ = make_plan(item, False, None, at("2026-03-28T10:00", ZURICH))
    assert plan.next_at == at("2026-03-29T09:00", ZURICH)
    assert plan.next_at - at("2026-03-28T09:00", ZURICH) == timedelta(hours=23)


def test_a_clock_time_that_does_not_exist_rings_an_hour_later() -> None:
    item = reminder("2026-03-28T02:30", ZURICH, repeat={"every": "day"})
    plan, _ = make_plan(item, False, None, at("2026-03-28T10:00", ZURICH))
    assert plan.next_at == at("2026-03-29T03:30", ZURICH)


@pytest.mark.parametrize(
    ("start", "repeat", "after", "expected"),
    [
        ("2024-02-29T08:00", {"every": "year"}, "2026-03-01T00:00", "2028-02-29T08:00"),
        ("2026-01-31T08:00", {"every": "month"}, "2026-02-01T00:00", "2026-03-31T08:00"),
        ("2026-03-02T08:00", {"every": "day", "count": 2}, "2026-03-04T00:00", None),
    ],
)
def test_the_next_time_may_be_far_away(
    start: str, repeat: dict[str, Any], after: str, expected: str | None
) -> None:
    now = at(after)
    item = reminder(start, repeat=repeat).model_copy(update={"updated_at": now})
    assert make_plan(item, False, None, now)[0].next_at == (at(expected) if expected else None)


def test_a_new_title_does_not_skip_a_time() -> None:
    item = reminder("2026-03-02T09:00")
    plan, _ = make_plan(item, False, None, at("2026-03-02T08:00"))
    saved = at("2026-03-02T09:00") + timedelta(milliseconds=200)
    changed = item.model_copy(update={"title": "New", "version": 2, "updated_at": saved})
    assert len(make_plan(changed, False, plan, saved)[1]) == 1


def test_a_reminder_that_is_off_or_in_the_trash_does_not_ring_later() -> None:
    item = reminder("2026-03-02T09:00", repeat={"every": "day"})
    plan, _ = make_plan(item, False, None, at("2026-03-02T08:00"))
    gone, jobs = make_plan(item, True, plan, at("2026-03-05T08:00"))
    assert jobs == [] and gone.next_at is None and gone.version == 0
    back, jobs = make_plan(item, False, gone, at("2026-03-08T08:00"))
    assert jobs == [] and back.next_at == at("2026-03-08T09:00")

    off = item.model_copy(update={"is_on": False, "version": 2})
    assert make_plan(off, False, plan, at("2026-03-05T08:00"))[1] == []


def briefing(**values: Any) -> Reminder:
    return reminder("2026-03-02T07:30", what="briefing", repeat={"every": "day"}, **values)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-03-09T09:12", ["late", "dropped"]),
        ("2026-03-09T11:59", ["late", "dropped"]),
        ("2026-03-09T12:00", ["dropped"]),
    ],
)
def test_only_the_briefing_of_this_morning_comes_late(now: str, expected: list[str]) -> None:
    jobs = due(briefing(), at(now), since=at("2026-03-06T08:00"))
    assert [job.missed for job in jobs] == expected
    assert sum(job.times for job in jobs) == 3


with_store = Callable[[Callable[[WorkStore, RecordStore], Awaitable[None]]], None]


@pytest.fixture
def run(tmp_path: Path) -> with_store:
    upgrade_database(tmp_path)

    def start(work: Callable[[WorkStore, RecordStore], Awaitable[None]]) -> None:
        async def with_database() -> None:
            database = Database(tmp_path)
            try:
                await work(WorkStore(database), RecordStore(database))
            finally:
                await database.close()

        asyncio.run(with_database())

    return start


async def all_jobs(store: WorkStore) -> list[Job]:
    jobs, _ = await store.jobs([], 0, 100)
    return sorted(jobs, key=lambda job: job.due_at)


def test_the_briefing_travels_with_the_user(run: with_store) -> None:
    async def work(store: WorkStore, records: RecordStore) -> None:
        saved = at("2026-03-26T08:00")
        item = briefing().model_copy(update={"updated_at": saved})
        await records.create(item, Role.USER, "briefing")
        await plan_due(store, saved)
        await plan_due(store, at("2026-03-27T07:30"))  # Friday in India, on time.

        # Monday 09:12 in Zurich, the day after the clocks changed there. It is past noon in India.
        monday = at("2026-03-30T09:12", ZURICH)
        await plan_due(store, monday)
        assert await store.move_briefings(ZURICH) is True
        await plan_due(store, monday)
        assert await store.move_briefings(ZURICH) is False

        given = [job for job in await all_jobs(store) if job.status != "dropped"]
        assert [job.due_at for job in given] == [
            at("2026-03-27T07:30"),
            at("2026-03-30T07:30", ZURICH),
        ]
        assert given[1].missed == "late" and given[1].content == {"zone": ZURICH}
        [(_, next_at, _)] = await store.reminders()
        assert next_at == at("2026-03-31T07:30", ZURICH)

        # Farther west it is early in the same morning again. One briefing a day is enough.
        await store.move_briefings("America/New_York")
        await plan_due(store, at("2026-03-30T07:31", "America/New_York"))
        [(_, next_at, _)] = await store.reminders()
        assert next_at == at("2026-03-31T07:30", "America/New_York")

    run(work)


def test_two_planners_at_once_make_one_job(run: with_store) -> None:
    async def work(store: WorkStore, records: RecordStore) -> None:
        await records.create(reminder("2026-03-02T09:00"), Role.USER, "one")
        now = at("2026-03-02T09:00")
        await asyncio.gather(*(plan_due(store, now) for _ in range(5)))
        assert len(await all_jobs(store)) == 1

    run(work)


def test_the_briefing_names_what_the_day_brings(run: with_store) -> None:
    async def work(store: WorkStore, records: RecordStore) -> None:
        start = Moment(at=at("2026-03-02T10:00"), zone=INDIA)
        end = Moment(at=at("2026-03-02T11:00"), zone=INDIA)
        for record in (
            Event(title="Alpha sync", start=start, end=end),
            Event(title="Holi", start=date(2026, 3, 2), end=date(2026, 3, 2)),
            Event(title="Not today", start=date(2026, 3, 4), end=date(2026, 3, 4)),
            Task(title="Send budget", due=date(2026, 3, 2)),
            Task(title="Renew passport", due=date(2026, 2, 1)),
            Task(title="Some day"),
        ):
            await records.create(record, Role.USER, str(uuid4()))
        text = await write_briefing(records, at("2026-03-02T07:30"), INDIA)
        assert text.splitlines() == [
            "Today's calendar: 2",
            "All day  Holi",
            "10:00  Alpha sync",
            "",
            "Due today: 1",
            "Send budget",
            "",
            "Late: 1",
            "Renew passport",
        ]

    run(work)


def test_going_back_to_the_release_before(tmp_path: Path, run: with_store) -> None:
    chat = Conversation(title="Alpha")
    said = Message(conversation_id=chat.id, role=Role.ASSISTANT, text="Half", state="stopped")

    async def work(store: WorkStore, records: RecordStore) -> None:
        for record in (chat, said, reminder("2026-03-02T09:00")):
            await records.create(record, Role.USER, str(record.id))
        await plan_due(store, at("2026-03-02T09:00"))

    run(work)
    undo_until(tmp_path, "0006")
    with closing(sqlite3.connect(tmp_path / DATABASE_NAME)) as connection:
        for table in ("records", "versions"):
            rows = connection.execute(f"SELECT content FROM {table}").fetchall()
            contents = {json.loads(content)["kind"]: json.loads(content) for (content,) in rows}
            assert contents.keys() == {"conversation", "message"}
            assert contents["message"]["format"] == 1 and "state" not in contents["message"]
    upgrade_database(tmp_path)

    async def look(_: WorkStore, records: RecordStore) -> None:
        loaded = await records.get(said.id)
        assert isinstance(loaded, Message) and loaded.text == "Half"

    run(look)
