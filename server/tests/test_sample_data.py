import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app import cli
from app.core.database import Database, upgrade_database
from app.core.errors import LumiError
from app.core.records import Conversation, Event, Message, Moment, Note, Role, Task
from app.repositories.records import Page, Query, RecordStore
from app.services.sample_data import Report, load_sample_data

NOTE = {
    "id": "nt-1",
    "title": "Week plan",
    "body": "Meetings in the morning.",
    "tags": ["routine"],
    "created_at": "2026-01-14T10:05:00+05:30",
    "updated_at": "2026-01-15T10:05:00+05:30",
}
TASK = {
    "id": "tk-1",
    "title": "Weekly summary",
    "description": "One screen.",
    "status": "open",
    "priority": "high",
    "due": "2026-03-06T16:00:00+05:30",
    "created_at": "2026-02-23T21:30:00+05:30",
    "updated_at": "2026-02-27T16:20:00+05:30",
    "tags": ["beacon", "weekly"],
    "project": "Beacon",
    "recurrence": "FREQ=WEEKLY;BYDAY=FR",
}
MEETING = {
    "id": "ev-1",
    "title": "Standup",
    "start": "2026-01-05T10:15:00",
    "end": "2026-01-05T10:30:00",
    "timezone": "Europe/Zurich",
    "location": "Room 4B",
    "attendees": ["priya@lumora.example"],
    "recurrence": {"rrule": "FREQ=WEEKLY;BYDAY=MO", "exdates": ["2026-01-26"]},
    "notes": "No standup on 26 Jan.",
}
OLD_TASKS = """Task,Due,Done,List,Notes
Send tracker,27/02/2026,,Work,
Weekly mail,fri,,Work,4pm
Ask about medicines,28/02/2026,x,beacon,"by phone, twice"
Retest,31/02/2026,,Health,
"""


def chat(own_id: str, **more: Any) -> dict[str, Any]:
    message = {"role": "user", "content": "Plan my week", "ts": "2026-01-14T09:32:00+05:30"}
    answer = {"role": "assistant", "content": "Happy to.", "ts": "2026-01-14T09:33:00+05:30"}
    times = {"started_at": "2026-01-14T09:32:00+05:30"}
    return {"id": own_id, **times, "messages": [message, answer], **more}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    files = {
        "notes/notes.json": {"owner": "Someone", "notes": [NOTE]},
        "tasks/tasks.json": {"tasks": [TASK]},
        "calendar/events.json": {
            "default_timezone": "Asia/Kolkata",
            "events": [MEETING, {"id": "ev-2", "title": "Offsite", "start": "2026-03-12"}],
        },
        "conversations/c01-weekly-routine.json": chat("c01", learning_paused=True),
        "conversations/c02-secret-plan.json": chat("c02", incognito=True),
    }
    folder = tmp_path / "samples"
    for name, content in files.items():
        write(folder / name, json.dumps(content))
    write(folder / "tasks/old-todo-export.csv", OLD_TASKS)
    write(folder / "calendar/partner.ics", "BEGIN:VCALENDAR")
    return folder


def write(file: Path, text: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def load(tmp_path: Path, folder: Path, times: int = 1) -> tuple[Report, dict[str, Any], int]:
    """Load the folder, and return the last report and what is saved then, by title."""

    async def run() -> tuple[Report, Page]:
        database = Database(tmp_path)
        try:
            records = RecordStore(database)
            for _ in range(times):
                report = await load_sample_data(folder, records)
            kinds = ("note", "task", "event", "project", "conversation", "message")
            return report, await records.find(Query(kinds=kinds, limit=100))
        finally:
            await database.close()

    upgrade_database(tmp_path)
    report, page = asyncio.run(run())
    items = [found.record for found in page.items]
    return report, {getattr(i, "title", getattr(i, "text", "")): i for i in items}, page.total


def test_every_kind_of_file_is_loaded(tmp_path: Path, folder: Path) -> None:
    report, saved, _ = load(tmp_path, folder)

    assert report.added == {
        "project": 3,  # Beacon, Work and Health. "beacon" is the same project as "Beacon".
        "note": 1,
        "task": 5,
        "event": 2,
        "conversation": 1,
        "message": 2,
    }
    note, task, meeting = saved["Week plan"], saved["Weekly summary"], saved["Standup"]
    assert isinstance(note, Note) and isinstance(task, Task) and isinstance(meeting, Event)
    assert (note.text, note.tags) == ("Meetings in the morning.", ("routine",))
    assert note.updated_at.isoformat() == "2026-01-15T04:35:00+00:00"
    assert task.notes == "One screen.\nTags: beacon, weekly\nRepeats: FREQ=WEEKLY;BYDAY=FR"
    assert isinstance(task.due, Moment) and task.due.zone == "Asia/Kolkata"
    assert task.project_id == saved["Beacon"].id == saved["Ask about medicines"].project_id
    # The time in the file has no offset, so it is a time in the zone of the meeting.
    assert isinstance(meeting.start, Moment)
    assert meeting.start.at.isoformat() == "2026-01-05T10:15:00+01:00"
    assert str(saved["Offsite"].end) == "2026-03-12"

    talk, message = saved["Weekly routine"], saved["Plan my week"]
    assert isinstance(talk, Conversation) and isinstance(message, Message)
    assert talk.learning_paused and message.conversation_id == talk.id


def test_unclear_dates_of_the_old_list_are_kept_as_text(tmp_path: Path, folder: Path) -> None:
    _, saved, _ = load(tmp_path, folder)

    assert str(saved["Send tracker"].due) == "2026-02-27"
    assert (saved["Weekly mail"].due, saved["Weekly mail"].notes) == (None, "4pm\nDue: fri")
    assert (saved["Retest"].due, saved["Retest"].notes) == (None, "Due: 31/02/2026")
    finished = saved["Ask about medicines"]
    assert (finished.status, finished.notes) == ("done", "by phone, twice")


def test_loading_again_adds_nothing(tmp_path: Path, folder: Path) -> None:
    _, _, first = load(tmp_path, folder)
    report, _, second = load(tmp_path, folder, times=2)

    assert first == second == report.already_there == 14
    assert not report.added


def test_what_is_not_loaded_is_reported_without_its_text(tmp_path: Path, folder: Path) -> None:
    wrong = {"notes": [{**NOTE, "id": "nt-2", "tags": 5}, {"id": "Private words"}, NOTE]}
    write(folder / "notes/notes.json", json.dumps(wrong))
    write(folder / "tasks/tasks.json", "{ Private words")
    strange = {**MEETING, "id": "ev-3", "mood": "calm", "recurrence": {"rrule": "FREQ=HOURLY"}}
    write(folder / "calendar/events.json", json.dumps({"events": [MEETING, strange]}))
    report, saved, _ = load(tmp_path, folder)

    assert "Week plan" in saved and "Secret plan" not in saved
    problems = "\n".join(report.problems)
    assert "events.json, event 2: Lumi cannot repeat an event like this. Check: FREQ." in problems
    assert "notes.json, note 1: The note could not be read. Check: tags." in problems
    assert "notes.json, note 2: It has an unknown form." in problems
    assert "tasks.json: The file could not be read." in problems
    assert "c02-secret-plan.json: Not loaded, because this chat was incognito." in problems
    assert "Private words" not in problems


def test_an_event_is_loaded_with_its_repeat(tmp_path: Path, folder: Path) -> None:
    _, saved, _ = load(tmp_path, folder)

    meeting = saved["Standup"]
    assert isinstance(meeting, Event) and meeting.repeat
    assert (meeting.location, meeting.attendees) == ("Room 4B", ("priya@lumora.example",))
    assert (meeting.repeat.every, meeting.repeat.weekdays) == ("week", ("mon",))
    assert [(str(item.day), item.skipped) for item in meeting.exceptions] == [("2026-01-26", True)]


def test_events_of_an_earlier_release_are_completed_once(tmp_path: Path, folder: Path) -> None:
    new = ("location", "attendees", "notes", "recurrence")
    old = {name: value for name, value in MEETING.items() if name not in new}
    file = folder / "calendar/events.json"
    write(file, json.dumps({"events": [old]}))
    _, saved, _ = load(tmp_path, folder)

    async def edit(**changes: str) -> None:
        database = Database(tmp_path)
        store = RecordStore(database)
        now = await store.get(saved["Standup"].id)
        await store.update(now.id, now.version, changes, Role.USER, str(changes))
        await database.close()

    asyncio.run(edit(location="My own room"))
    write(file, json.dumps({"events": [MEETING]}))
    report, again, _ = load(tmp_path, folder)
    meeting = again["Standup"]
    assert isinstance(meeting, Event) and meeting.repeat
    assert (report.completed, meeting.location) == (1, "My own room")

    asyncio.run(edit(notes=""))  # What the user removes does not come back.
    report, again, _ = load(tmp_path, folder)
    assert (report.completed, again["Standup"].notes) == (0, "")


def test_a_folder_without_sample_data_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LumiError, match="no sample data"):
        load(tmp_path, tmp_path / "missing")


def test_the_command_reports_what_it_did(
    tmp_path: Path,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LUMI_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("LUMI_DATA_FOLDER", raising=False)
    cli.main(["setup"])
    assert cli.main(["load-samples", str(folder)]) == 0
    assert "task: 5" in capsys.readouterr().out
    assert cli.main(["load-samples", str(folder)]) == 0
    assert "14 entries were loaded before" in capsys.readouterr().out
