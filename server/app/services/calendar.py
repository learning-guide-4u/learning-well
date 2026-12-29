"""The rules of the calendar: what takes place when, what clashes, and changes to a series.

A repeating event is one record. A change can be meant for one time of it, for that time and all
following ones, or for all:

- "this" saves an exception for the day.
- "following" ends the series before the day, and starts a new one with the change.
- "all" changes the series itself. Its exceptions are kept, if their day still exists.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.records import (
    WEEKDAYS,
    Event,
    EventException,
    Moment,
    Record,
    RecordError,
    Repeat,
    Role,
    change_record,
    is_in_week,
    local_day,
)
from app.core.repeats import (
    ONE_DAY,
    Occurrence,
    count_before,
    exact_times,
    is_on,
    occurrences,
    orphans,
    usual_times,
)
from app.repositories.records import (
    ChangedElsewhereError,
    NotFoundError,
    RecordStore,
    combine,
)

type Scope = Literal["this", "following", "all"]
type Action = Literal["change", "delete", "undo"]

# How far ahead a new or changed event is compared with the others, and how many clashes are named.
LOOK_AHEAD = timedelta(days=92)
MOST_CLASHES = 5
# Clocks change at most twice a year in nearly every zone.
SHIFT_AHEAD = timedelta(days=370)
ONLY_FOR_SERIES = frozenset({"attendees", "project_id", "repeat"})


@dataclass(frozen=True)
class Item:
    """One time of an event, as the calendar shows it."""

    event: Event
    occurrence: Occurrence
    begins: datetime
    ends: datetime
    clashes: list[int] = field(default_factory=list)
    """The positions of the items in the same list that it overlaps."""

    @property
    def takes_time(self) -> bool:
        return isinstance(self.occurrence.start, Moment) and self.begins < self.ends


@dataclass(frozen=True)
class Clash:
    day: date
    """The time of the saved event that clashes, named by its usual day."""
    other: Item


@dataclass
class Outcome:
    """What a change did, or would do."""

    event: Event | None = None
    """None if the whole event went to the trash."""
    new_event: Event | None = None
    """The second series, after a change to this and the following times."""
    dropped: list[EventException] = field(default_factory=list)
    """Exceptions that are lost, because the series no longer has their day."""
    clashes: list[Clash] = field(default_factory=list)


@dataclass(frozen=True)
class Shift:
    """From this day on, the event is at another clock time for the viewer."""

    day: date
    start: datetime
    zones: list[str]
    """The zones that changed their clocks."""


async def read_calendar(store: RecordStore, first: date, last: date, zone: str) -> list[Item]:
    """Return all that takes place on these days, in order, with the clashes marked."""
    items = []
    for event in await store.events(first, last):
        for found in occurrences(event, first, last, zone):
            items.append(Item(event, found, *exact_times(found.start, found.end, zone)))
    items.sort(key=lambda item: (item.begins, item.ends, item.event.id))
    _mark_clashes(items)
    return items


def _mark_clashes(items: list[Item]) -> None:
    """Two items clash if they overlap. One that begins when the other ends does not."""
    open_items: list[int] = []
    for number, item in enumerate(items):
        if not item.takes_time:
            continue
        open_items = [other for other in open_items if items[other].ends > item.begins]
        for other in open_items:
            if items[other].event.id != item.event.id:
                items[other].clashes.append(number)
                item.clashes.append(other)
        open_items.append(number)


async def create_event(
    store: RecordStore, event: Event, save_id: str, preview: bool, author: Role = Role.USER
) -> Outcome:
    if lost := orphans(event):
        raise RecordError(
            f"The event is not on {lost[0].day}, so there can be no exception for that day.",
            {"exceptions": "Each exception needs a day on which the event takes place"},
        )
    if not preview:
        saved = await store.create(event, author, save_id)
        assert isinstance(saved, Event)
        event = saved
    first = local_day(event.start)
    return Outcome(event, clashes=await _find_clashes(store, event, first, first + LOOK_AHEAD))


async def change_event(
    store: RecordStore,
    event_id: UUID,
    base_version: int,
    day: date,
    scope: Scope,
    action: Action,
    changes: Mapping[str, Any],
    save_id: UUID,
    preview: bool,
    author: Role = Role.USER,
) -> Outcome:
    """Change, delete or bring back to normal one time of an event, or several.

    `day` is the usual day of the time that the user has chosen. `changes` holds what the user sees
    there, such as a new start. A preview returns the same outcome and saves nothing.
    """
    outcome = Outcome()

    def work(base: Record | None, current: Record) -> tuple[Record, Record | None]:
        started_from = base or current
        if not isinstance(started_from, Event) or not isinstance(current, Event):
            raise NotFoundError("This event does not exist.")
        if not is_on(started_from, day):
            raise RecordError("This event does not take place on that day.")
        if scope == "this" and started_from.repeat:
            if action == "undo":
                mine = _with_exception(started_from, day, None)
            elif action == "delete":
                skipped = EventException(day=day, skipped=True, reason=changes.get("reason", ""))
                mine = _with_exception(started_from, day, skipped)
            else:
                mine = _change_one(started_from, day, changes)
            return combine(base, current, _difference(started_from, mine)), None

        if action == "change":
            mine, lost = _change_series(started_from, day, changes)
            combined = combine(base, current, _difference(started_from, mine))
            if scope == "all" or day == local_day(started_from.start):
                outcome.dropped = lost
                return combined, None
        if not is_on(current, day) or day == local_day(current.start):
            raise ChangedElsewhereError(started_from, current, base, ["repeat"])
        head = _until(current, day)
        if action == "delete":
            return head, None
        tail, outcome.dropped = _change_series(_starting(current, day), day, changes)
        now = datetime.now(UTC)
        own = {"id": save_id, "version": 1, "created_at": now, "updated_at": now}
        return head, change_record(tail, own)

    try:
        current = await store.get(event_id)
    except NotFoundError:
        if action != "delete" or preview:
            raise
        await store.delete(event_id)  # Fine if it is in the trash already, as after a retry.
        return outcome
    base = await _version(store, event_id, base_version)
    if not isinstance(current, Event) or (base and not isinstance(base, Event)):
        raise NotFoundError("This event does not exist.")
    started_from = base or current
    assert isinstance(started_from, Event)
    single, first_day = not started_from.repeat, local_day(started_from.start)
    if action == "undo" and (scope != "this" or single):
        raise RecordError("Only one time of a repeating event can be brought back to normal.")
    everything = single or scope == "all" or (scope == "following" and day == first_day)
    if action == "delete" and everything:
        if not preview:
            await store.delete(event_id)
        return outcome

    if preview:
        saved, second = work(base, current)
    else:
        remark = f"Split on {day}" if scope == "following" and day != first_day else None
        saved, second = await store.rewrite(
            event_id, base_version, work, author, str(save_id), remark
        )
    assert isinstance(saved, Event) and (second is None or isinstance(second, Event))
    outcome.event, outcome.new_event = saved, second
    if action != "delete":
        shown = second or saved
        until = day if scope == "this" else day + LOOK_AHEAD
        outcome.clashes = await _find_clashes(store, shown, day, until, replaces=event_id)
    return outcome


def next_shift(event: Event, day: date, zone: str) -> Shift | None:
    """Tell when a clock change moves a repeating event for somebody in another zone."""
    if not event.repeat or not isinstance(event.start, Moment) or event.start.zone == zone:
        return None
    if not is_on(event, day):
        return None
    zones = [event.start.zone, zone]
    usual = event.model_copy(update={"exceptions": ()})

    def seen(time: Moment | date) -> tuple[datetime, list[timedelta | None]]:
        assert isinstance(time, Moment)
        offsets = [time.at.astimezone(ZoneInfo(name)).utcoffset() for name in zones]
        return time.at.astimezone(ZoneInfo(zone)), offsets

    now, offsets = seen(usual_times(event, day)[0])
    for found in occurrences(usual, day + ONE_DAY, day + SHIFT_AHEAD, event.start.zone):
        then, new_offsets = seen(found.start)
        if then.time() != now.time():
            pairs = zip(zones, offsets, new_offsets, strict=True)
            return Shift(found.day, then, [name for name, old, new in pairs if old != new])
    return None


async def _version(store: RecordStore, event_id: UUID, number: int) -> Record | None:
    try:
        return await store.get_version(event_id, number)
    except NotFoundError:
        return None


async def _find_clashes(
    store: RecordStore, event: Event, first: date, last: date, replaces: UUID | None = None
) -> list[Clash]:
    """Compare the event with all others. `first` and `last` are usual days of the event."""
    if not isinstance(event.start, Moment):
        return []
    zone = event.start.zone
    mine = []
    moved = []
    if first == last:  # One time can be moved far away from its usual day.
        moved = [local_day(i.start) for i in event.exceptions if i.start and i.day == first]
    begin, end = min([first, *moved]), max([last, *moved])
    for found in occurrences(event, begin, end, zone):
        if first <= found.day <= last:
            mine.append(Item(event, found, *exact_times(found.start, found.end, zone)))
    if not mine:
        return []
    days = [item.begins.date() for item in mine] + [item.ends.date() for item in mine]
    others = await read_calendar(store, min(days) - ONE_DAY, max(days) + ONE_DAY, zone)
    others = [i for i in others if i.takes_time and i.event.id not in (event.id, replaces)]
    clashes = [
        Clash(item.occurrence.day, other)
        for item in mine
        if item.takes_time
        for other in others
        if item.begins < other.ends and other.begins < item.ends
    ]
    return clashes[:MOST_CLASHES]


def _difference(before: Event, after: Event) -> dict[str, Any]:
    return {
        name: getattr(after, name)
        for name in Event.model_fields
        if getattr(after, name) != getattr(before, name)
    }


def _with_exception(event: Event, day: date, new: EventException | None) -> Event:
    others = [item for item in event.exceptions if item.day != day]
    kept = sorted([*others, new] if new else others, key=lambda item: item.day)
    changed = change_record(event, {"exceptions": kept})
    assert isinstance(changed, Event)
    return changed


def _one(
    event: Event, start: Moment | date, end: Moment | date, changes: Mapping[str, Any]
) -> Event:
    """Return a single event at this time, with the changes. This also checks them."""
    single = change_record(event, {"start": start, "end": end, "repeat": None, "exceptions": ()})
    changed = change_record(single, changes)
    assert isinstance(changed, Event)
    return changed


def _change_one(event: Event, day: date, changes: Mapping[str, Any]) -> Event:
    """Save the changes for one day as an exception. What is as usual is left out of it."""
    if wrong := sorted(ONLY_FOR_SERIES & changes.keys()):
        problem = "This cannot be different for one time only"
        raise RecordError(problem, dict.fromkeys(wrong, problem))
    start, end = usual_times(event, day)
    old = next((item for item in event.exceptions if item.day == day), EventException(day=day))
    texts = ("title", "location", "notes")
    seen = {name: getattr(old, name) for name in texts if getattr(old, name) is not None}
    wanted = {name: value for name, value in changes.items() if name != "reason"}
    one = _one(event, old.start or start, old.end or end, {**seen, **wanted})
    different = {n: getattr(one, n) for n in texts if getattr(one, n) != getattr(event, n)}
    if (one.start, one.end) != (start, end):
        different |= {"start": one.start, "end": one.end}
    if not different:
        return _with_exception(event, day, None)
    reason = changes.get("reason", old.reason)
    return _with_exception(event, day, EventException(day=day, reason=reason, **different))


def _change_series(
    event: Event, day: date, changes: Mapping[str, Any]
) -> tuple[Event, list[EventException]]:
    """Change all times of an event. Return it with the exceptions that no longer fit.

    The user changes the time on one day, so the whole series moves by as many days. If the meeting
    on the 11th goes to the 12th, every meeting is a day later, and so is every exception.
    """
    one = _one(event, *usual_times(event, day), {n: v for n, v in changes.items() if n != "repeat"})
    chosen = local_day(one.start)
    by = chosen - day
    first = local_day(event.start) + by
    if "repeat" in changes:
        repeat = changes["repeat"]
        first = _first_that_fits(repeat, first, chosen) if repeat else chosen
    else:
        repeat = _shift(event.repeat, by, first) if event.repeat else None
    times = {}
    if {"start", "end"} & changes.keys() or first != local_day(event.start):
        times = dict(zip(("start", "end"), usual_times(one, first), strict=True))
    exceptions = [item.model_copy(update={"day": item.day + by}) for item in event.exceptions]
    changed = change_record(event, {**changes, **times, "repeat": repeat, "exceptions": exceptions})
    assert isinstance(changed, Event)
    lost = orphans(changed)
    kept = [item for item in changed.exceptions if item not in lost]
    changed = change_record(changed, {"exceptions": kept})
    assert isinstance(changed, Event)
    return changed, lost


def _shift(repeat: Repeat, by: timedelta, first: date) -> Repeat:
    """Move the rule by some days, so that it fits the new first day."""
    if not by:
        return repeat
    week = repeat.week_of_month
    if week and not is_in_week(first, week):
        # A fifth weekday is always the last one, and "last" is the only name that fits each month.
        weeks: tuple[Literal[1, 2, 3, 4], ...] = (1, 2, 3, 4)
        week = next((number for number in weeks if is_in_week(first, number)), -1)
    return Repeat.model_validate(
        {
            **repeat.model_dump(),
            "weekdays": [WEEKDAYS[(WEEKDAYS.index(d) + by.days) % 7] for d in repeat.weekdays],
            "week_of_month": week,
            "until": repeat.until and repeat.until + by,
        }
    )


def _first_that_fits(repeat: Repeat, first: date, chosen: date) -> date:
    """Return the first day that fits a new rule. The user described the rule for `chosen`."""
    day = first
    while day < chosen:
        if repeat.every == "day":
            fits = True
        elif repeat.every == "week":
            fits = WEEKDAYS[day.weekday()] in (repeat.weekdays or [WEEKDAYS[chosen.weekday()]])
        elif repeat.every == "year":
            fits = (day.month, day.day) == (chosen.month, chosen.day)
        elif repeat.week_of_month:
            same = day.weekday() == chosen.weekday()
            fits = same and is_in_week(day, repeat.week_of_month)
        else:
            fits = day.day == chosen.day
        if fits:
            return day
        day += ONE_DAY
    # The chosen day may not be one of the new weekdays. Then take the next one that is.
    while repeat.weekdays and WEEKDAYS[day.weekday()] not in repeat.weekdays:
        day += ONE_DAY
    return day


def _until(event: Event, day: date) -> Event:
    """The part of the series before this day."""
    assert event.repeat
    changed = change_record(
        event,
        {
            "repeat": event.repeat.model_copy(update={"until": day - ONE_DAY, "count": None}),
            "exceptions": [item for item in event.exceptions if item.day < day],
        },
    )
    assert isinstance(changed, Event)
    return changed


def _starting(event: Event, day: date) -> Event:
    """The part of the series from this day on."""
    assert event.repeat
    count = event.repeat.count and event.repeat.count - count_before(event, day)
    start, end = usual_times(event, day)
    changed = change_record(
        event,
        {
            "start": start,
            "end": end,
            "repeat": event.repeat.model_copy(update={"count": count}),
            "exceptions": [item for item in event.exceptions if item.day >= day],
        },
    )
    assert isinstance(changed, Event)
    return changed
