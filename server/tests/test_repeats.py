import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.core.records import Event, Moment
from app.core.repeats import Occurrence, is_on, occurrences

INDIA, ZURICH = "Asia/Kolkata", "Europe/Zurich"


def at(text: str, zone: str) -> Moment:
    """A clock time in a zone, such as "2026-03-02 09:00" in Europe/Zurich."""
    return Moment(at=datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone)), zone=zone)


def event(start: Moment | date, end: Moment | date, exceptions: Any = (), **repeat: Any) -> Event:
    values = {"title": "Meeting", "start": start, "end": end, "exceptions": exceptions}
    return Event.model_validate({**values, "repeat": repeat or None})


def on(day: str, **repeat: Any) -> Event:
    """An event that lasts this whole day and repeats."""
    return event(date.fromisoformat(day), date.fromisoformat(day), **repeat)


def find(item: Event, first: str, last: str, zone: str = INDIA) -> list[Occurrence]:
    return occurrences(item, date.fromisoformat(first), date.fromisoformat(last), zone)


def days(item: Event, first: str, last: str) -> list[str]:
    return [str(found.day)[2:] for found in find(item, first, last)]


def clock(time_: Moment | date, zone: str) -> str:
    assert isinstance(time_, Moment)
    return time_.at.astimezone(ZoneInfo(zone)).strftime("%d %b %H:%M")


WEEKLY = event(
    at("2026-03-16 09:00", ZURICH), at("2026-03-16 10:00", ZURICH), every="week", weekdays=["mon"]
)


def test_weekly_meeting_in_zurich_seen_from_india_when_europe_changes_its_clocks() -> None:
    found = find(WEEKLY, "2026-03-16", "2026-04-06")

    assert [clock(o.start, ZURICH) for o in found] == [
        "16 Mar 09:00",
        "23 Mar 09:00",
        "30 Mar 09:00",
        "06 Apr 09:00",
    ]
    assert [clock(o.start, INDIA) for o in found] == [
        "16 Mar 13:30",
        "23 Mar 13:30",
        "30 Mar 12:30",
        "06 Apr 12:30",
    ]


def test_clock_time_that_is_skipped_moves_forward_and_keeps_its_length() -> None:
    backup = event(at("2026-03-28 02:30", ZURICH), at("2026-03-28 03:00", ZURICH), every="day")

    skipped, after = find(backup, "2026-03-29", "2026-03-30", ZURICH)

    assert (clock(skipped.start, ZURICH), clock(skipped.end, ZURICH)) == (
        "29 Mar 03:30",
        "29 Mar 04:00",
    )
    assert clock(after.start, ZURICH) == "30 Mar 02:30"


def test_of_a_clock_time_that_happens_twice_the_first_is_used() -> None:
    backup = event(at("2026-10-24 02:30", ZURICH), at("2026-10-24 02:45", ZURICH), every="day")

    [twice] = find(backup, "2026-10-25", "2026-10-25", ZURICH)

    assert isinstance(twice.start, Moment)
    assert twice.start.at.isoformat() == "2026-10-25T02:30:00+02:00"


def test_the_first_time_is_kept_exactly_as_it_was_saved() -> None:
    second = Moment(at=datetime.fromisoformat("2026-10-25T02:30:00+01:00"), zone=ZURICH)
    backup = event(second, second, every="day")

    first, _ = find(backup, "2026-10-25", "2026-10-26", ZURICH)

    assert first.start == second


def test_flight_after_midnight_in_another_zone_repeats_with_one_exception() -> None:
    flight = event(
        at("2026-03-13 23:30", INDIA),
        at("2026-03-14 06:10", ZURICH),
        [{"day": "2026-03-20", "skipped": True, "reason": "Holiday"}],
        every="week",
    )

    before, after = find(flight, "2026-03-13", "2026-03-28")

    assert (clock(before.start, INDIA), clock(before.end, ZURICH)) == (
        "13 Mar 23:30",
        "14 Mar 06:10",
    )
    assert after.day == date(2026, 3, 27)
    # The flight on 3 April takes just as long, so it lands an hour later on the clock.
    [summer] = find(flight, "2026-04-03", "2026-04-03")
    assert (clock(summer.start, INDIA), clock(summer.end, ZURICH)) == (
        "03 Apr 23:30",
        "04 Apr 07:10",
    )


def test_an_event_is_found_on_every_day_it_touches_for_the_viewer() -> None:
    late = event(at("2026-03-02 23:00", ZURICH), at("2026-03-02 23:30", ZURICH), every="week")

    # Late on Monday in Zurich is already Tuesday in India.
    assert not find(late, "2026-03-09", "2026-03-09", INDIA)
    assert [o.day for o in find(late, "2026-03-10", "2026-03-10", INDIA)] == [date(2026, 3, 9)]

    ends_at_midnight = event(at("2026-03-02 22:00", INDIA), at("2026-03-03 00:00", INDIA))
    assert not find(ends_at_midnight, "2026-03-03", "2026-03-03")
    reminder = event(at("2026-03-03 00:00", INDIA), at("2026-03-03 00:00", INDIA))
    assert len(find(reminder, "2026-03-03", "2026-03-03")) == 1


@pytest.mark.parametrize(
    ("start", "repeat", "expected"),
    [
        ("2026-01-05", {"every": "day", "interval": 10}, ["26-01-05", "26-01-15", "26-01-25"]),
        # Every second week starts to count from Monday, so Friday 9 January is in the first week.
        (
            "2026-01-07",
            {"every": "week", "interval": 2, "weekdays": ["fri", "wed"], "count": 4},
            ["26-01-07", "26-01-09", "26-01-21", "26-01-23"],
        ),
        ("2026-01-31", {"every": "month", "until": "2026-05-31"}, ["26-01-31", "26-03-31"]),
        (
            "2026-01-13",
            {"every": "month", "week_of_month": 2, "count": 3},
            ["26-01-13", "26-02-10", "26-03-10"],
        ),
        (
            "2026-01-30",
            {"every": "month", "week_of_month": -1, "until": "2026-04-01"},
            ["26-01-30", "26-02-27", "26-03-27"],
        ),
    ],
)
def test_rules(start: str, repeat: dict[str, Any], expected: list[str]) -> None:
    found = days(on(start, **repeat), "2026-01-01", "2026-05-01")

    assert found[: len(expected)] == expected
    if "count" in repeat or "until" in repeat:
        assert len(found) == len(expected)


def test_29_february_is_only_in_leap_years() -> None:
    birthday = on("2024-02-29", every="year")

    assert days(birthday, "2024-01-01", "2033-01-01") == ["24-02-29", "28-02-29", "32-02-29"]


def test_a_skipped_day_still_counts() -> None:
    course = event(
        date(2026, 3, 2),
        date(2026, 3, 2),
        [{"day": "2026-03-03", "skipped": True}],
        every="day",
        count=3,
    )

    assert days(course, "2026-03-01", "2026-04-01") == ["26-03-02", "26-03-04"]
    assert is_on(course, date(2026, 3, 3)) and not is_on(course, date(2026, 3, 5))


def test_moved_event_is_only_where_it_was_moved_to() -> None:
    moved = {
        "day": "2026-03-23",
        "start": at("2026-05-02 15:00", INDIA),
        "end": at("2026-05-02 16:00", INDIA),
    }
    # This day is not in the series, for example because the end of the series was changed.
    unknown = {**moved, "day": "2026-03-24"}
    item = WEEKLY.model_copy(
        update={"exceptions": event(WEEKLY.start, WEEKLY.end, [moved, unknown]).exceptions}
    )

    assert not find(item, "2026-03-23", "2026-03-24")
    [found] = find(item, "2026-05-02", "2026-05-02")
    assert (found.day, clock(found.start, INDIA)) == (date(2026, 3, 23), "02 May 15:00")


def test_whole_days_are_the_same_days_in_every_zone() -> None:
    offsite = event(date(2026, 3, 12), date(2026, 3, 13), every="month")

    for zone in ("Pacific/Kiritimati", "Pacific/Honolulu"):
        assert [(o.start, o.end) for o in find(offsite, "2026-04-13", "2026-04-13", zone)] == [
            (date(2026, 4, 12), date(2026, 4, 13))
        ]
        assert not find(offsite, "2026-04-14", "2026-04-14", zone)


def test_any_part_of_the_series_is_the_same_as_the_whole() -> None:
    """Jumping ahead must not lose or shift a day."""
    for item in (
        on("2026-01-07", every="day", interval=3),
        on("2026-01-07", every="week", interval=3, weekdays=["mon", "wed", "sun"]),
        on("2026-01-31", every="month", interval=5),
        on("2026-01-28", every="month", interval=2, week_of_month=-1),
        on("2024-02-29", every="year", interval=3),
    ):
        whole = days(item, "2024-01-01", "2040-12-31")
        in_parts = []
        day = date(2024, 1, 1)
        while day.year <= 2040:
            end = min(day + timedelta(days=30), date(2040, 12, 31))
            in_parts += days(item, str(day), str(end))
            day = end + timedelta(days=1)
        assert in_parts == whole


def test_a_day_far_in_the_future_is_found_quickly_and_the_series_ends() -> None:
    daily = on("1900-01-01", every="day")

    began = time.perf_counter()
    assert days(daily, "2199-12-31", "2200-01-05") == ["99-12-31"]
    assert time.perf_counter() - began < 0.1


@pytest.mark.parametrize(
    "repeat",
    [
        {"every": "hour"},
        {"every": "day", "interval": 0},
        {"every": "day", "count": 3, "until": "2026-05-01"},
        {"every": "day", "until": "2026-03-01"},
        {"every": "day", "weekdays": ["mon"]},
        {"every": "week", "weekdays": ["tue"]},
        {"every": "week", "week_of_month": 1},
        {"every": "month", "week_of_month": 2},
        {"every": "month", "week_of_month": -1},
    ],
)
def test_impossible_rule_is_refused(repeat: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        on("2026-03-02", **repeat)  # The first Monday of March.


@pytest.mark.parametrize(
    "exceptions",
    [
        [{"day": "2026-03-09"}, {"day": "2026-03-09", "skipped": True}],
        [{"day": "2026-03-09", "start": "2026-03-10"}],
        [{"day": "2026-03-09", "start": "2026-03-10", "end": "2026-03-09"}],
    ],
)
def test_impossible_exception_is_refused(exceptions: Any) -> None:
    with pytest.raises(ValidationError):
        event(date(2026, 3, 2), date(2026, 3, 2), exceptions, every="week")


def test_a_repeating_event_cannot_last_longer_than_a_month() -> None:
    with pytest.raises(ValidationError):
        event(date(2026, 3, 2), date(2026, 5, 2), every="year")
