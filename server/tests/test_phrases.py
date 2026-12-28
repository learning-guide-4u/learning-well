from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.core.phrases import Understood, understand
from app.core.records import Event, Moment, RecordError

INDIA = "Asia/Kolkata"
NOW = datetime.fromisoformat("2026-03-02T10:00:00+05:30")  # A Monday.


def read(phrase: str, now: datetime = NOW, zone: str = INDIA) -> Understood:
    found = understand(phrase, now, zone)
    # Whatever is understood can be saved as an event.
    Event(title="Any", start=found.start, end=found.end, repeat=found.repeat)
    return found


def short(time: Moment | date) -> str:
    if isinstance(time, Moment):
        return f"{time.at:%a %d %b %H:%M}"
    return f"{time:%a %d %b}"


@pytest.mark.parametrize(
    ("phrase", "start", "other"),
    [
        # The phrases of the sample data
        ("remind me in 2 hours to call Priya", "Mon 02 Mar 12:00", None),
        ("tomorrow at 9", "Tue 03 Mar 09:00", "Tue 03 Mar 21:00"),
        ("next Monday morning", "Mon 09 Mar 09:00", None),
        ("every weekday at 6pm", "Mon 02 Mar 18:00", None),
        ("the Friday after next", "Fri 20 Mar", "Fri 13 Mar"),
        ("end of the month", "Tue 31 Mar", None),
        ("remind me Friday", "Fri 06 Mar", None),
        # Days
        ("next Friday 5pm", "Fri 13 Mar 17:00", "Fri 06 Mar 17:00"),
        ("Friday next week 3pm", "Fri 13 Mar 15:00", None),
        ("monday at 5pm", "Mon 02 Mar 17:00", "Mon 09 Mar 17:00"),
        ("monday 8am", "Mon 09 Mar 08:00", None),
        ("day after tomorrow at noon", "Wed 04 Mar 12:00", None),
        ("in 2 days time", "Wed 04 Mar", None),
        ("this weekend", "Sat 07 Mar", None),
        ("end of next week", "Fri 13 Mar", None),
        ("friday eod", "Fri 06 Mar 17:00", None),
        # Dates
        ("15 March", "Sun 15 Mar", None),
        ("March 15th 2026 at 14:30", "Sun 15 Mar 14:30", None),
        ("1 March", "Mon 01 Mar", None),
        ("the 1st at 9am", "Wed 01 Apr 09:00", None),
        ("2026-03-07 14:00", "Sat 07 Mar 14:00", None),
        ("3/4", "Fri 03 Apr", "Wed 04 Mar"),
        ("Friday 6 March", "Fri 06 Mar", None),
        ("first Monday of April", "Mon 06 Apr", None),
        ("29 february", "Tue 29 Feb", None),
        # Times
        ("5pm", "Mon 02 Mar 17:00", None),
        ("9am", "Tue 03 Mar 09:00", None),
        ("half past 3", "Mon 02 Mar 15:30", "Tue 03 Mar 03:30"),
        ("tonight at 8", "Mon 02 Mar 20:00", None),
        ("friday midnight", "Sat 07 Mar 00:00", None),
        ("5 p.m. on friday.", "Fri 06 Mar 17:00", None),
        ("in half an hour", "Mon 02 Mar 10:30", None),
        ("5pm IST", "Mon 02 Mar 17:00", None),
    ],
)
def test_single_times(phrase: str, start: str, other: str | None) -> None:
    found = read(phrase)

    assert short(found.start) == start
    assert (short(found.other.start) if found.other else None) == other
    assert found.repeat is None or phrase.startswith("every")


@pytest.mark.parametrize(
    ("phrase", "start", "rule"),
    [
        ("every wednesday 3pm", "Wed 04 Mar 15:00", {"every": "week", "weekdays": ("wed",)}),
        (
            "every Monday and Thursday at 7pm 10 times",
            "Mon 02 Mar 19:00",
            {"every": "week", "weekdays": ("mon", "thu"), "count": 10},
        ),
        ("every other week", "Mon 02 Mar", {"every": "week", "interval": 2}),
        ("every morning", "Tue 03 Mar 09:00", {"every": "day"}),
        (
            "every day until friday at 8am",
            "Tue 03 Mar 08:00",
            {"every": "day", "until": date(2026, 3, 6)},
        ),
        (
            "every second Tuesday of the month",
            "Tue 10 Mar",
            {"every": "month", "week_of_month": 2},
        ),
        (
            "last Friday of every month at 4pm",
            "Fri 27 Mar 16:00",
            {"every": "month", "week_of_month": -1},
        ),
        ("every 15th at 14:00", "Sun 15 Mar 14:00", {"every": "month"}),
        ("every 4 July", "Sat 04 Jul", {"every": "year"}),
        ("every 3 days starting 5 march", "Thu 05 Mar", {"every": "day", "interval": 3}),
    ],
)
def test_repeats(phrase: str, start: str, rule: dict[str, object]) -> None:
    found = read(phrase)

    assert short(found.start) == start and found.repeat
    kept = found.repeat.model_dump(exclude_defaults=True)
    assert kept == rule


@pytest.mark.parametrize(
    ("phrase", "end"),
    [
        ("tomorrow at 9am", "Tue 03 Mar 10:00"),
        ("tomorrow 9am for 2 hours", "Tue 03 Mar 11:00"),
        ("tomorrow 3-4pm", "Tue 03 Mar 16:00"),
        ("tomorrow 11-1pm", "Tue 03 Mar 13:00"),
        ("friday 11pm to 1am", "Sat 07 Mar 01:00"),
        ("this weekend", "Sun 08 Mar"),
    ],
)
def test_ends(phrase: str, end: str) -> None:
    assert short(read(phrase).end) == end


@pytest.mark.parametrize(
    ("phrase", "title"),
    [
        ("remind me in 2 hours to call Priya", "Call Priya"),
        ("remind me to call Priya tomorrow at 9am", "Call Priya"),
        ("remind me tomorrow to plan the Friday review", "Plan the Friday review"),
        ("remind me to go to Zurich on friday", "Go to Zurich"),
    ],
)
def test_what_to_do_is_kept_as_the_title(phrase: str, title: str) -> None:
    assert read(phrase).title == title


@pytest.mark.parametrize(
    ("phrase", "message"),
    [
        ("later", "does not say when"),
        ("asap", "does not say when"),
        ("   ", "Say when"),
        ("next Fridey 5pm", "“next Fridey”"),
        ("lunch tomorrow", "“lunch”"),
        ("last friday", "“last”"),
        ("tomorrow at 9 at 10", "“10”"),
        ("5pm EST", "“EST”"),
        ("5pm Mars/Base", "no time zone"),
        ("30 February", "no such date"),
        ("Friday 7 March", "is a Saturday"),
        ("tomorrow at 25", "no such time"),
        ("tomorrow 13pm", "no such time"),
        ("every 2 hours", "not by hour"),
        ("every 0 days", "cannot repeat"),
        ("until friday", "every day until"),
        ("in 999 years", "1900 to 2199"),
        ("कल 9", "“कल”"),
    ],
)
def test_unclear_phrase_is_refused_with_a_reason(phrase: str, message: str) -> None:
    with pytest.raises(RecordError, match=message):
        read(phrase)


def test_a_time_in_another_zone_counts_days_from_the_own_one() -> None:
    # It is still Sunday in New York, but "tomorrow" is Tuesday for the user.
    found = read("tomorrow 9am New York time")
    assert isinstance(found.start, Moment)
    assert found.start.at.isoformat() == "2026-03-03T09:00:00-05:00"

    weekly = read("every Monday 9 am Zurich time")
    assert isinstance(weekly.start, Moment)
    assert (weekly.start.zone, short(weekly.start)) == ("Europe/Zurich", "Mon 02 Mar 09:00")


def test_days_when_the_clocks_change() -> None:
    zurich = ZoneInfo("Europe/Zurich")
    evening = datetime(2026, 3, 28, 23, 0, tzinfo=zurich)

    # Three real hours later it is 3:00 on the clock, because 2:00 to 3:00 is skipped.
    assert short(read("in 3 hours", evening, "Europe/Zurich").start) == "Sun 29 Mar 03:00"
    skipped = read("tomorrow 2:30am", evening, "Europe/Zurich")
    assert short(skipped.start) == "Sun 29 Mar 03:30"
    assert "skip 02:30" in skipped.note


def test_the_user_is_told_what_to_check() -> None:
    assert "09:00, in the morning" in read("tomorrow at 9").note
    assert "in the past" in read("yesterday at 5pm").note
    assert "day was read before the month" in read("3/4").note
    assert read("tomorrow 9am").note == ""


def test_end_of_the_month_plus_a_month() -> None:
    last = datetime.fromisoformat("2026-01-31T10:00:00+05:30")
    assert short(read("in a month", last).start) == "Sat 28 Feb"


def test_phrases_over_the_api(client: TestClient) -> None:
    address = "/api/v1/calendar/phrase"
    found = client.post(address, json={"text": "every weekday at 6pm", "zone": INDIA}).json()
    assert found["start"]["zone"] == INDIA
    assert found["repeat"]["weekdays"] == ["mon", "tue", "wed", "thu", "fri"]

    refused = client.post(address, json={"text": "later", "zone": INDIA})
    assert refused.status_code == 422
    [problem] = refused.json()["error"]["fields"]
    assert problem["field"] == "text" and "does not say when" in problem["message"]
