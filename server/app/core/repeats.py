"""Work out when a repeating event takes place.

Only the first time, the rule and the exceptions are saved. The other times are worked out for the
days that are asked for, so an event without an end needs no more space than a single one.

An event keeps the clock time of its own zone. A meeting at 9:00 in Zurich stays at 9:00 there when
the clocks change, and moves by an hour for somebody in India.
"""

from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import count, islice
from zoneinfo import ZoneInfo

from app.core.records import WEEKDAYS, Event, EventException, Moment, Repeat, local_day

LAST_YEAR = 2199
ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Occurrence:
    """One time of an event."""

    day: date
    """The day on which it would usually start. It names this one time of the series."""
    start: Moment | date
    end: Moment | date
    exception: EventException | None = None


def occurrences(event: Event, first: date, last: date, zone: str) -> list[Occurrence]:
    """Return each time of the event that touches these days, as seen in the zone of the viewer."""
    exceptions = {exception.day: exception for exception in event.exceptions if event.repeat}
    # Two more days, because the day of the viewer can differ from the day of the event.
    length = local_day(event.end) - local_day(event.start) + 2 * ONE_DAY
    days = set(_days(event, first - length, last + 2 * ONE_DAY))
    # An event can be moved from any day into these days.
    days |= _that_exist(event, {day for day, change in exceptions.items() if change.start})

    window = (_midnight(first, zone), _midnight(last + ONE_DAY, zone))
    found = []
    for day in days:
        change = exceptions.get(day)
        if change and change.skipped:
            continue
        start, end = usual_times(event, day)
        if change and change.start and change.end:
            start, end = change.start, change.end
        begins, ends = exact_times(start, end, zone)
        # The second part keeps an event without a length, such as a reminder at midnight.
        if begins < window[1] and (ends > window[0] or begins == window[0]):
            found.append((begins, day, Occurrence(day, start, end, change)))
    return [occurrence for *_, occurrence in sorted(found, key=lambda item: item[:2])]


def exact_times(start: Moment | date, end: Moment | date, zone: str) -> tuple[datetime, datetime]:
    """Return when it begins and ends, in UTC. A whole day lasts from midnight to midnight."""
    return (
        start.at.astimezone(UTC) if isinstance(start, Moment) else _midnight(start, zone),
        end.at.astimezone(UTC) if isinstance(end, Moment) else _midnight(end + ONE_DAY, zone),
    )


def is_on(event: Event, day: date) -> bool:
    """Whether the event usually starts on this day. Exceptions do not matter here."""
    return bool(_that_exist(event, {day}))


def orphans(event: Event) -> list[EventException]:
    """Return the exceptions for days that the series does not have."""
    known = _that_exist(event, {exception.day for exception in event.exceptions})
    return [item for item in event.exceptions if not event.repeat or item.day not in known]


def count_before(event: Event, day: date) -> int:
    """How many times the event usually takes place before this day."""
    return sum(1 for _ in _days(event, local_day(event.start), day - ONE_DAY))


def _that_exist(event: Event, days: set[date]) -> set[date]:
    if not days:
        return set()
    if event.repeat and event.repeat.count:
        return days.intersection(_days(event, min(days), max(days)))  # Counts only once.
    return {day for day in days if day in _days(event, day, day)}


def _days(event: Event, first: date, last: date) -> Iterator[date]:
    """Yield the days from first to last on which the event usually starts."""
    begin, repeat = local_day(event.start), event.repeat
    if repeat is None:
        if first <= begin <= last:
            yield begin
        return
    last = min(last, repeat.until or last, date(LAST_YEAR, 12, 31))
    # Counting must start at the beginning. Without it, jump straight to the first day needed.
    days = _by_rule(repeat, begin, begin if repeat.count else max(first, begin))
    for day in islice(days, repeat.count):
        if day > last:
            return
        if day >= first:
            yield day


def _by_rule(repeat: Repeat, begin: date, jump_to: date) -> Iterator[date]:
    """Yield the days of the rule in order, without an end. It may start a little before jump_to."""
    step = repeat.interval
    if repeat.every == "day":
        for number in count((jump_to - begin).days // step):
            yield begin + timedelta(days=number * step)
    elif repeat.every == "week":
        monday = begin - timedelta(days=begin.weekday())
        weekdays = [WEEKDAYS.index(name) for name in repeat.weekdays] or [begin.weekday()]
        for number in count((jump_to - monday).days // 7 // step):
            for weekday in weekdays:
                day = monday + timedelta(weeks=number * step, days=weekday)
                if day >= begin:
                    yield day
    else:
        step *= 12 if repeat.every == "year" else 1
        months = (jump_to.year - begin.year) * 12 + jump_to.month - begin.month
        for number in count(months // step):
            year, month = divmod(begin.year * 12 + begin.month - 1 + number * step, 12)
            if found := _in_month(year, month + 1, begin, repeat.week_of_month):
                yield found


def _in_month(year: int, month: int, begin: date, week: int | None) -> date | None:
    """Return the day in this month, or None if there is none, such as 31 April."""
    first_weekday, length = monthrange(year, month)
    if week is None:
        return date(year, month, begin.day) if begin.day <= length else None
    number = 1 + (begin.weekday() - first_weekday) % 7  # The first such weekday of the month.
    number += (length - number) // 7 * 7 if week == -1 else (week - 1) * 7
    return date(year, month, number)


def usual_times(event: Event, day: date) -> tuple[Moment | date, Moment | date]:
    """Return the usual start and end of the event on this day."""
    start, end = event.start, event.end
    if day == local_day(start):
        return start, end  # Saved exactly, also in the hour that happens twice.
    if isinstance(start, Moment) and isinstance(end, Moment):
        zone = ZoneInfo(start.zone)
        # Going through UTC moves a clock time that is skipped forward, such as 2:30 to 3:30.
        clock = start.at.time().replace(fold=0)
        begins = datetime.combine(day, clock, zone).astimezone(UTC)
        length = end.at.astimezone(UTC) - start.at.astimezone(UTC)
        return Moment(at=begins, zone=start.zone), Moment(at=begins + length, zone=end.zone)
    return day, day + (local_day(end) - local_day(start))


def _midnight(day: date, zone: str) -> datetime:
    return datetime.combine(day, time(), ZoneInfo(zone)).astimezone(UTC)
