from datetime import date
from typing import Any

import pytest

from app.core.records import Event, Moment, RecordError, new_record
from app.core.repeats import occurrences
from app.services.calendar_files import CalendarFile, read_file, read_rule

INDIA = "Asia/Kolkata"
MONDAY = date(2026, 3, 2)


def read(*events: str) -> CalendarFile:
    """Read a file with these events. Lines are written with "|" between them."""
    blocks = [f"BEGIN:VEVENT|{event}|END:VEVENT" for event in events]
    lines = "|".join(["BEGIN:VCALENDAR", *blocks, "END:VCALENDAR"])
    return read_file(lines.replace("|", "\r\n"), INDIA)


def one(*events: str) -> Event:
    found = read(*events)
    assert found.problems == []
    [entry] = found.events
    entry.pop("uid")
    event = new_record("event", entry)
    assert isinstance(event, Event)
    return event


def start(event: Event) -> str:
    assert isinstance(event.start, Moment)
    return event.start.at.isoformat()


def test_an_event_with_its_texts() -> None:
    event = one(
        "UID:a1|DTSTART;TZID=Europe/Zurich:20260305T103000|DTEND;TZID=Europe/Zurich:20260305T113000"
        "|SUMMARY:Helio\\, weekly|LOCATION:Room 4B\\; video|DESCRIPTION:Line one\\nLine| two"
        '|ATTENDEE;CN="Rao: Anita";ROLE=REQ-PARTICIPANT:mailto:anita@helio.example'
    )

    assert (event.title, event.location) == ("Helio, weekly", "Room 4B; video")
    assert event.notes == "Line one\nLinetwo"  # A line that begins with a space goes on.
    assert event.attendees == ("anita@helio.example",)
    assert start(event) == "2026-03-05T10:30:00+01:00"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("DTSTART:20260305T050000Z", "2026-03-05T10:30:00+05:30"),
        ("DTSTART:20260305T103000", "2026-03-05T10:30:00+05:30"),
        ("DTSTART;TZID=W. Europe Standard Time:20260305T103000", "2026-03-05T10:30:00+01:00"),
        (
            "DTSTART;TZID=/example.org/Europe/Zurich:20260305T103000",
            "2026-03-05T10:30:00+01:00",
        ),
    ],
)
def test_the_ways_to_write_a_time(line: str, expected: str) -> None:
    assert start(one(f"UID:a|{line}|SUMMARY:Call")) == expected


def test_whole_days_and_lengths() -> None:
    offsite = one("UID:a|DTSTART;VALUE=DATE:20260312|DTEND;VALUE=DATE:20260314|SUMMARY:Offsite")
    assert (offsite.start, offsite.end) == (date(2026, 3, 12), date(2026, 3, 13))
    holiday = one("UID:a|DTSTART;VALUE=DATE:20260312|SUMMARY:Holiday")
    assert holiday.start == holiday.end
    call = one("UID:a|DTSTART:20260312T100000|DURATION:PT1H30M|SUMMARY:Call")
    assert isinstance(call.end, Moment) and call.end.at.isoformat()[11:16] == "11:30"


def test_a_series_with_a_skipped_a_moved_and_a_cancelled_time() -> None:
    zone = "TZID=Europe/Zurich"
    event = one(
        # The changed time comes first, and it is still found.
        f"UID:s|RECURRENCE-ID;{zone}:20260316T090000|DTSTART;{zone}:20260317T140000"
        f"|DTEND;{zone}:20260317T150000|SUMMARY:Weekly",
        f"UID:s|DTSTART;{zone}:20260302T090000|DTEND;{zone}:20260302T100000|SUMMARY:Weekly"
        f"|RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20260406T065959Z|EXDATE;{zone}:20260309T090000",
        f"UID:s|RECURRENCE-ID:20260323T080000Z|DTSTART;{zone}:20260323T090000|STATUS:CANCELLED",
    )

    found = occurrences(event, date(2026, 3, 1), date(2026, 4, 30), "Europe/Zurich")

    times = [o.start.at.isoformat()[5:16] for o in found if isinstance(o.start, Moment)]
    # On 6 April the last moment is a second too early, so that time is not in the series.
    assert times == ["03-02T09:00", "03-17T14:00", "03-30T09:00"]
    assert event.exceptions[1].title is None  # It is as usual.


def test_a_series_in_utc_stays_in_utc() -> None:
    text = "UID:a|DTSTART:20260302T080000Z|SUMMARY:Call|RRULE:FREQ=DAILY"
    event = one(text)
    assert isinstance(event.start, Moment) and event.start.zone == "UTC"


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("FREQ=DAILY;INTERVAL=3", {"every": "day", "interval": 3}),
        ("FREQ=WEEKLY;BYDAY=FR,MO;WKST=SU", {"every": "week", "weekdays": ("mon", "fri")}),
        ("FREQ=DAILY;BYDAY=MO,TU", {"every": "week", "weekdays": ("mon", "tue")}),
        ("FREQ=MONTHLY;BYDAY=1MO;COUNT=5", {"every": "month", "week_of_month": 1, "count": 5}),
        ("FREQ=MONTHLY;BYDAY=MO;BYSETPOS=1", {"every": "month", "week_of_month": 1}),
        ("FREQ=MONTHLY;BYMONTHDAY=2", {"every": "month"}),
        ("FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=2;UNTIL=20300302", {"until": date(2030, 3, 2)}),
    ],
)
def test_rules_that_lumi_knows(rule: str, expected: dict[str, Any]) -> None:
    found = read_rule(rule, MONDAY).model_dump(exclude_defaults=True)
    assert found == {"every": "year", **expected}


@pytest.mark.parametrize(
    ("rule", "part"),
    [
        ("FREQ=HOURLY", "FREQ"),
        ("FREQ=MONTHLY;BYDAY=2TU", "BYDAY"),  # The event itself is on the first Monday.
        ("FREQ=MONTHLY;BYMONTHDAY=-1", "BYMONTHDAY"),
        ("FREQ=WEEKLY;INTERVAL=2;WKST=SU", "WKST"),
        ("FREQ=YEARLY;BYWEEKNO=20", "BYWEEKNO"),
    ],
)
def test_a_rule_is_never_simplified_in_silence(rule: str, part: str) -> None:
    with pytest.raises(RecordError, match=f"Check: {part}"):
        read_rule(rule, MONDAY)


def test_one_bad_event_does_not_stop_the_others() -> None:
    good = "UID:good|DTSTART:20260305T103000|SUMMARY:Good|X-COLOR:red|URL:x"
    alarm = "|BEGIN:VALARM|TRIGGER:-PT10M|DESCRIPTION:Private words|END:VALARM"
    found = read(
        "UID:a|SUMMARY:Private words",
        "UID:b|DTSTART:tomorrow|SUMMARY:Private words",
        "UID:c|DTSTART;TZID=Private words:20260305T103000|SUMMARY:No zone",
        "UID:d|DTSTART:20260305T103000|SUMMARY:Off|STATUS:CANCELLED",
        "UID:lost|RECURRENCE-ID:20260305T103000|DTSTART:20260305T113000",
        good + alarm,
    )

    [event] = found.events
    assert (event["title"], event["notes"]) == ("Good", "")
    assert found.left_out == {"URL", "VALARM"}
    problems = "\n".join(found.problems)
    for expected in ("event 1", "event 2", "time zone", "cancelled", "series that it belongs to"):
        assert expected in problems
    assert "Private words" not in problems


def test_the_newest_copy_of_an_event_counts() -> None:
    new = "UID:a|SEQUENCE:2|DTSTART:20260305T103000|SUMMARY:New"
    old = "UID:a|SEQUENCE:1|DTSTART:20260305T093000|SUMMARY:Old"
    assert one(new, old).title == "New"


def test_a_file_that_is_cut_off_or_something_else() -> None:
    cut = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a\nDTSTART:20260305T103000\nSUMM"
    assert read_file(cut, INDIA).problems == ["The file ends in the middle of an event."]
    assert read_file("Hello", INDIA).problems == ["This is not a calendar file."]
