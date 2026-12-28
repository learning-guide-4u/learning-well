"""Load the sample data: notes, tasks, events and conversations written by other programs.

Every entry gets an id made from its own id in the file, so loading the files again adds nothing.
What Lumi has no field for is named in the report and never dropped in silence. The report never
includes the text of an entry.
"""

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from io import StringIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from app.core.errors import LumiError
from app.core.records import (
    PROJECT_IDS,
    Event,
    Moment,
    Project,
    Record,
    RecordError,
    Role,
    change_record,
    new_record,
)
from app.core.repeats import orphans
from app.repositories.records import NotFoundError, RecordStore
from app.services.calendar_files import read_file, read_rule

SAMPLE_IDS = UUID("8c1d1c52-3f0e-4b5b-9a55-6b0f4d1f7a20")
DEFAULT_ZONE = "Asia/Kolkata"  # Where the owner of the sample data lives.
# Lumi could not store these when it first loaded events.
NEWER_FIELDS = ("location", "attendees", "notes", "repeat", "exceptions")

type Entry = dict[str, Any]


@dataclass
class Report:
    added: Counter[str] = field(default_factory=Counter)
    already_there: int = 0
    completed: int = 0
    """Events that an earlier release loaded without their repeat, place and notes."""
    left_out: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    """The fields of each file that Lumi cannot store yet."""
    problems: list[str] = field(default_factory=list)


async def load_sample_data(folder: Path, store: RecordStore) -> Report:
    report = Report()
    records = _read_files(folder, report)
    if not records and not report.problems:
        raise LumiError(
            f"There is no sample data in {folder}. "
            "Choose the folder that contains notes, tasks, calendar and conversations."
        )
    known = await store.known_ids([record.id for record in records])
    for record in records:
        if record.id in known:
            report.already_there += 1
            if isinstance(record, Event):
                report.completed += await _complete(store, record, report)
            continue
        try:
            await store.create(record, Role.USER, f"sample {record.id}", tell=False)
            report.added[type(record).__name__.lower()] += 1
        except RecordError as error:
            report.problems.append(str(error))
    return report


async def _complete(store: RecordStore, event: Event, report: Report) -> bool:
    """Fill in what an earlier release left out. What the user changed since then stays."""

    def newer(found: Record) -> dict[str, Any]:
        return {name: value for name in NEWER_FIELDS if (value := getattr(found, name))}

    try:
        now, first = await store.get(event.id), await store.get_version(event.id, 1)
    except NotFoundError:
        return False  # The user deleted it, or its first version is no longer kept.
    if not isinstance(first, Event) or newer(first) or not newer(event):
        return False
    changes = {name: value for name, value in newer(event).items() if name not in newer(now)}
    save_id, remark = f"sample {event.id} completed", "Completed from the sample data"
    try:
        saved = await store.update(event.id, now.version, changes, Role.USER, save_id, remark)
    except LumiError as error:
        report.problems.append(str(error))
        return False
    return saved.version > now.version


def _read_files(folder: Path, report: Report) -> list[Record]:
    records: dict[UUID, Record] = {}

    def add(file: Path, kind: str, entries: list[Entry], convert: Callable[[Entry], Entry]) -> None:
        for number, entry in enumerate(entries, start=1):
            try:
                rest = dict(entry)
                values = convert(rest)  # Takes out of `rest` what it uses.
                if name := values.pop("project", None):
                    project = Project(id=uuid5(PROJECT_IDS, name.strip().casefold()), title=name)
                    records.setdefault(project.id, project)
                    values["project_id"] = str(project.id)
                record = new_record(kind, values)
                if isinstance(record, Event) and (lost := orphans(record)):
                    kept = [item for item in record.exceptions if item not in lost]
                    record = change_record(record, {"exceptions": kept})
                    days = ", ".join(str(item.day) for item in lost)
                    where = f"{file.name}, {kind} {number}"
                    report.problems.append(f"{where}: Not on {days}, so that change is left out.")
            except RecordError as error:
                report.problems.append(f"{file.name}, {kind} {number}: {error}")
            except LookupError, TypeError, ValueError, AttributeError:
                report.problems.append(f"{file.name}, {kind} {number}: It has an unknown form.")
            else:
                records[record.id] = record
                report.left_out[file.name].update(str(name) for name in rest)

    def read(file: Path) -> Any:
        try:
            text = file.read_text(encoding="utf-8-sig")
            return list(csv.DictReader(StringIO(text))) if file.suffix == ".csv" else _load(text)
        except FileNotFoundError:
            return {}
        except OSError, ValueError, csv.Error:
            report.problems.append(f"{file.name}: The file could not be read.")
            return {}

    notes, tasks = folder / "notes" / "notes.json", folder / "tasks" / "tasks.json"
    old_tasks = folder / "tasks" / "old-todo-export.csv"
    calendar = folder / "calendar" / "events.json"

    events = read(calendar)
    zone = events.get("default_timezone", DEFAULT_ZONE)
    add(notes, "note", read(notes).get("notes", []), _note)
    add(tasks, "task", read(tasks).get("tasks", []), lambda entry: _task(entry, zone))
    # These rows have no id of their own, so the number of the row is used.
    rows = [{"id": number, **row} for number, row in enumerate(read(old_tasks), start=1)]
    add(old_tasks, "task", rows, _old_task)
    add(calendar, "event", events.get("events", []), lambda entry: _event(entry, zone))

    for file in sorted((folder / "conversations").glob("*.json")):
        chat = read(file)
        if chat.get("incognito"):
            report.problems.append(f"{file.name}: Not loaded, because this chat was incognito.")
            continue
        messages = [
            {"id": f"{chat.get('id')} {number}", "chat": chat.get("id"), **message}
            for number, message in enumerate(chat.pop("messages", []), start=1)
        ]
        last = messages[-1].get("ts") if messages else None
        add(file, "conversation", [{**chat, "last": last, "name": file.stem}], _conversation)
        add(file, "message", messages, _message)

    for file in sorted((folder / "calendar").glob("*.ics")):
        try:
            text = file.read_text(encoding="utf-8-sig")
        except OSError, ValueError:
            report.problems.append(f"{file.name}: The file could not be read.")
            continue
        found = read_file(text, zone)
        add(file, "event", found.events, _exported_event)
        report.left_out[file.name] |= found.left_out
        report.problems += [f"{file.name}, {problem}" for problem in found.problems]
    return list(records.values())


def _load(text: str) -> Entry:
    content = json.loads(text)
    if not isinstance(content, dict):
        raise ValueError("The file must contain an object")
    return content


def _id(kind: str, own_id: object) -> str:
    return str(uuid5(SAMPLE_IDS, f"{kind} {own_id}"))


def _saved_times(entry: Entry) -> Entry:
    created = entry.pop("created_at")
    return {"created_at": created, "updated_at": entry.pop("updated_at", created)}


def _note(entry: Entry) -> Entry:
    return {
        "id": _id("note", entry.pop("id")),
        "title": entry.pop("title"),
        "text": entry.pop("body"),
        "tags": entry.pop("tags", []),
        "pinned": entry.pop("pinned", False),
        **_saved_times(entry),
    }


def _task(entry: Entry, zone: str) -> Entry:
    status, priority = entry.pop("status", "open"), entry.pop("priority", "medium")
    # A task has no field for these yet, so they stay readable and searchable in its notes.
    extra = {
        "Status": status if status not in ("open", "done") else None,
        "Priority": priority if priority not in ("low", "medium", "high") else None,
        "Tags": ", ".join(entry.pop("tags", None) or []),
        "Repeats": entry.pop("recurrence", None),
    }
    lines = [entry.pop("description", None), *(f"{k}: {v}" for k, v in extra.items() if v)]
    return {
        "id": _id("task", entry.pop("id")),
        "title": entry.pop("title"),
        "status": "done" if status in ("done", "completed", "closed", "cancelled") else "open",
        "priority": "medium" if extra["Priority"] else priority,
        "due": _moment(entry.pop("due", None), zone),
        "project": entry.pop("project", None),
        "notes": "\n".join(line for line in lines if line),
        **_saved_times(entry),
    }


def _old_task(entry: Entry) -> Entry:
    """Convert a row of the old list. A date that is not complete, such as "fri", is not guessed."""
    due, notes = entry.pop("Due"), entry.pop("Notes")
    try:
        day = datetime.strptime(due or "", "%d/%m/%Y").date().isoformat()
    except ValueError:
        day = None
        notes = "\n".join(filter(None, [notes, due and f"Due: {due}"]))
    return {
        "id": _id("old task", entry.pop("id")),
        "title": entry.pop("Task"),
        "status": "done" if entry.pop("Done") else "open",
        "due": day,
        "project": entry.pop("List"),
        "notes": notes or "",
    }


def _event(entry: Entry, default_zone: str) -> Entry:
    zone = entry.pop("timezone", None) or default_zone
    start, end = entry.pop("start"), entry.pop("end", None)
    if entry.pop("all_day", False):
        start, end = start[:10], end and end[:10]
    start_zone, end_zone = (
        entry.pop(f"{side}_timezone", None) or zone for side in ("start", "end")
    )
    times = _saved_times(entry) if "created_at" in entry else {}
    first = _moment(start, start_zone)
    rule = entry.get("recurrence") or {}
    if isinstance(rule, str):
        rule = {"rrule": rule}
    repeat, days = None, rule.pop("exdates", [])
    if text := rule.pop("rrule", None):
        begin = (
            Moment.model_validate(first) if isinstance(first, dict) else date.fromisoformat(start)
        )
        repeat = read_rule(text, begin)
    if not rule:  # What is left of it is named in the report.
        entry.pop("recurrence", None)
    return {
        "id": _id("event", entry.pop("id")),
        "title": entry.pop("title"),
        "start": first,
        "end": _moment(end, end_zone) if end else first,
        "location": entry.pop("location", None) or "",
        "attendees": entry.pop("attendees", None) or [],
        "notes": entry.pop("notes", None) or "",
        "repeat": repeat,
        "exceptions": [{"day": day[:10], "skipped": True} for day in days] if repeat else [],
        **times,
    }


def _exported_event(entry: Entry) -> Entry:
    """An event of a calendar file is in the right form already. Only its id is still its own."""
    own_id = entry.pop("uid")
    values = {"id": _id("exported event", own_id), **entry}
    entry.clear()
    return values


def _conversation(entry: Entry) -> Entry:
    """The files have no titles, so "c01-weekly-routine" becomes "Weekly routine"."""
    entry.pop("incognito", None)
    started, last = entry.pop("started_at"), entry.pop("last")
    return {
        "id": _id("conversation", entry.pop("id")),
        "title": entry.pop("name").partition("-")[2].replace("-", " ").capitalize(),
        "learning_paused": entry.pop("learning_paused", False),
        "created_at": started,
        "updated_at": last or started,
    }


def _message(entry: Entry) -> Entry:
    said = entry.pop("ts")
    return {
        "id": _id("message", entry.pop("id")),
        "conversation_id": _id("conversation", entry.pop("chat")),
        "role": entry.pop("role"),
        "text": entry.pop("content"),
        "created_at": said,
        "updated_at": said,
    }


def _moment(value: str | None, zone: str) -> Entry | str | None:
    """Return a whole day as it is, and a time together with its zone."""
    if not value or len(value) == 10:
        return value or None
    at = datetime.fromisoformat(value)
    return {
        "at": (at if at.tzinfo else at.replace(tzinfo=ZoneInfo(zone))).isoformat(),
        "zone": zone,
    }
