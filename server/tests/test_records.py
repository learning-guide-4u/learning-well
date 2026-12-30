import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from pydantic import ValidationError

from app.core import records
from app.core.records import (
    RECORD_TYPES,
    Conversation,
    Event,
    Message,
    Moment,
    Note,
    Record,
    RecordError,
    Role,
    Task,
    load_record,
    save_record,
)

SAMPLES = Path(__file__).parent / "samples"


def through_a_file(record: Record, folder: Path) -> Record:
    """Save the record to a real file and load it again."""
    file = folder / "record.json"
    file.write_text(json.dumps(save_record(record), ensure_ascii=False), encoding="utf-8")
    return load_record(json.loads(file.read_text(encoding="utf-8")))


def moment(at: str, zone: str) -> Moment:
    return Moment(at=datetime.fromisoformat(at), zone=zone)


def test_flight_that_lands_after_midnight_in_another_zone(tmp_path: Path) -> None:
    flight = Event(
        title="Flight BLR → ZRH",
        start=moment("2026-03-06T23:30:00+05:30", "Asia/Kolkata"),
        end=moment("2026-03-07T06:10:00+01:00", "Europe/Zurich"),
    )

    loaded = through_a_file(flight, tmp_path)

    assert loaded == flight
    assert isinstance(loaded, Event)
    assert isinstance(loaded.start, Moment) and isinstance(loaded.end, Moment)
    assert loaded.start.zone == "Asia/Kolkata"
    assert loaded.end.at.isoformat() == "2026-03-07T06:10:00+01:00"
    assert loaded.end.at - loaded.start.at == timedelta(hours=11, minutes=10)


def test_landing_earlier_on_the_clock_than_take_off() -> None:
    Event(
        title="Tokyo to Honolulu",
        start=moment("2026-03-07T21:00:00+09:00", "Asia/Tokyo"),
        end=moment("2026-03-07T09:00:00-10:00", "Pacific/Honolulu"),
    )


def test_event_across_the_hour_that_happens_twice(tmp_path: Path) -> None:
    event = Event(
        title="Night shift",
        start=moment("2026-10-25T02:45:00+02:00", "Europe/Zurich"),
        end=moment("2026-10-25T02:15:00+01:00", "Europe/Zurich"),
    )

    loaded = through_a_file(event, tmp_path)

    assert save_record(loaded) == save_record(event)
    assert save_record(loaded)["end"]["at"] == "2026-10-25T02:15:00+01:00"


def test_time_is_shown_in_its_own_zone() -> None:
    assert moment("2026-03-07T05:10:00+00:00", "Europe/Zurich").at.hour == 6


@pytest.mark.parametrize(
    "due",
    [
        {"at": "2026-03-07T06:10:00", "zone": "Europe/Zurich"},
        {"at": "2026-03-07T06:10:00+01:00"},
        {"at": "2026-03-07T06:10:00+01:00", "zone": "IST"},
        {"at": "2026-03-07T06:10:00+01:00", "zone": "../../secret"},
        "2026-03-07T00:00:00+01:00",
        1772841600,
        "1772841600",
        {"at": "0001-01-01T00:00:00+05:30", "zone": "Asia/Kolkata"},
    ],
)
def test_unclear_time_is_refused(due: object) -> None:
    with pytest.raises(ValidationError):
        Task.model_validate({"title": "Call", "due": due})


def test_task_can_be_due_on_a_day(tmp_path: Path) -> None:
    task = Task(title="Book flight", due=date(2026, 3, 6))

    assert through_a_file(task, tmp_path) == task


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 3, 13), date(2026, 3, 12)),
        (date(2026, 3, 12), moment("2026-03-13T09:00:00+01:00", "Europe/Zurich")),
        (
            moment("2026-03-07T10:00:00+05:30", "Asia/Kolkata"),
            moment("2026-03-07T05:00:00+01:00", "Europe/Zurich"),
        ),
    ],
)
def test_impossible_event_is_refused(start: Any, end: Any) -> None:
    with pytest.raises(ValidationError):
        Event(title="Offsite", start=start, end=end)


@pytest.mark.parametrize(
    "text",
    [
        "प्रोजेक्ट अल्फ़ा — कटओवर योजना १२३४",
        "日本語テスト ✓ 🚀 👩‍👩‍👧‍👦",
        "مرحبا \u202eabc\u202c zero\u200bwidth",
        "e\u0301 is not joined into \u00e9",
        "  spaces, \t tabs, \r\n Windows lines and \x00 nothing  ",
        "long pasted text 🚀 " * 50_000,
    ],
)
def test_unusual_text_survives_unchanged(text: str, tmp_path: Path) -> None:
    message = Message(conversation_id=uuid7(), role=Role.USER, text=text)

    loaded = through_a_file(message, tmp_path)

    assert isinstance(loaded, Message)
    assert loaded.text == text


def test_emoji_cut_in_half_does_not_lose_the_rest_of_the_message(tmp_path: Path) -> None:
    note = Note(text="before \ud83d after 🚀")

    loaded = through_a_file(note, tmp_path)

    assert isinstance(loaded, Note)
    assert loaded.text == "before \ufffd after 🚀"


def test_blank_title_is_refused_only_where_a_title_is_needed() -> None:
    Note(title="")
    Conversation()
    with pytest.raises(ValidationError):
        Task(title="  ")


def test_new_record_has_an_id_version_and_utc_times() -> None:
    first, second = Note(), Note()

    assert first.id != second.id
    assert first.version == 1
    assert first.created_at.tzinfo is UTC


def test_every_saved_sample_still_loads() -> None:
    kinds = set()
    for file in sorted(SAMPLES.glob("records_format_*.json")):
        for saved in json.loads(file.read_text(encoding="utf-8")):
            kinds.add(load_record(saved).model_dump()["kind"])

    assert kinds == set(RECORD_TYPES)


def test_format_1_samples_keep_every_value() -> None:
    for saved in json.loads((SAMPLES / "records_format_1.json").read_text(encoding="utf-8")):
        now = save_record(load_record(saved))
        # The project of a task became an id, and the steps of a workflow have more parts.
        changed = {"format", "project", "steps"}
        assert {name: now[name] for name in saved.keys() - changed} == {
            name: saved[name] for name in saved.keys() - changed
        }
        steps = [step["ask"] for step in now.get("steps", [])]
        assert steps == [step["text"] for step in saved.get("steps", [])]
        assert bool(saved.get("project")) == bool(now.get("project_id"))


def test_old_note_is_upgraded_one_step_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    def rename_body(note: dict[str, Any]) -> dict[str, Any]:
        note["content"] = note.pop("body")
        return note

    def rename_content(note: dict[str, Any]) -> dict[str, Any]:
        note["text"] = note.pop("content")
        return note

    monkeypatch.setitem(records.UPGRADES, "note", [rename_body, rename_content])

    first = load_record({"format": 1, "kind": "note", "body": "First day"})
    second = load_record({"format": 2, "kind": "note", "content": "First day"})

    assert isinstance(first, Note) and isinstance(second, Note)
    assert first.text == second.text == "First day"
    assert save_record(first)["format"] == 3


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"format": 99}, "newer version"),
        ({"format": None}, "format number"),
        ({"format": True}, "format number"),
        ({"kind": "recipe"}, "unknown kind"),
        ({"kind": ["note"]}, "unknown kind"),
        ({"pinned": "my private words"}, "Check: pinned"),
        ({"extra": "my private words"}, "Check: extra"),
    ],
)
def test_unreadable_record_is_explained_without_its_text(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(RecordError, match=message) as caught:
        load_record({"format": 1, "kind": "note", **changes})

    assert "private" not in str(caught.value)
    assert caught.value.__cause__ is None
