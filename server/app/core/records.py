"""The shared terms: what each kind of record is, such as a task or a note.

Records are saved with a format number. When a shape changes, add a step to UPGRADES so that records
saved in the old shape still load.
"""

import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from functools import cache
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5, uuid7
from zoneinfo import ZoneInfo, available_timezones

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    model_validator,
)

from app.core.errors import LumiError


class RecordError(LumiError):
    """A record cannot be saved or loaded. Messages never include what the user wrote."""

    def __init__(self, message: str, fields: Mapping[str, str] | None = None) -> None:
        self.fields = fields or {}
        """What is wrong with each field that the caller wanted to change."""
        super().__init__(message)


def _replace_broken_characters(value: object) -> object:
    """Replace half characters, such as an emoji cut in two, because no file can store them."""
    if isinstance(value, str):
        return value.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return value


def _require_visible_text(value: str) -> str:
    if not value.strip():
        raise ValueError("Enter some text")
    return value


@cache
def known_zones() -> frozenset[str]:
    """The names of all time zones. Python reads them from the disk, so once is enough."""
    return frozenset(available_timezones())


def _require_known_zone(value: str) -> str:
    if value not in known_zones():
        raise ValueError("Use a time zone name such as Asia/Kolkata or Europe/Zurich")
    return value


def _require_plain_date(value: object) -> object:
    """Refuse a date with a time, because the time would be lost without a warning."""
    if type(value) is date or (
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
    ):
        return value
    raise ValueError("Use a date such as 2026-03-07")


def _require_sensible_year(value: datetime) -> datetime:
    """Refuse years near the limits of Python, where changing the zone would fail."""
    if not 1900 <= value.year <= 2200:
        raise ValueError("Use a year from 1900 to 2200")
    return value


Text = Annotated[str, BeforeValidator(_replace_broken_characters)]
Title = Annotated[Text, Field(max_length=200), AfterValidator(_require_visible_text)]
Zone = Annotated[str, AfterValidator(_require_known_zone)]
Day = Annotated[date, BeforeValidator(_require_plain_date)]
ExactTime = Annotated[AwareDatetime, AfterValidator(_require_sensible_year)]
UtcTime = Annotated[ExactTime, AfterValidator(lambda value: value.astimezone(UTC))]


def _now() -> datetime:
    return datetime.now(UTC)


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Moment(_Shape):
    """An exact time and the zone it belongs to, such as 06:10 in Europe/Zurich."""

    at: ExactTime
    zone: Zone

    @model_validator(mode="after")
    def show_in_zone(self) -> Moment:
        # The model is frozen, so this is the one place that sets a field after creation.
        object.__setattr__(self, "at", self.at.astimezone(ZoneInfo(self.zone)))
        return self


class Record(_Shape):
    """What every record has. The version goes up by one with each saved change."""

    id: UUID = Field(default_factory=uuid7)
    version: int = Field(default=1, ge=1)
    created_at: UtcTime = Field(default_factory=_now)
    updated_at: UtcTime = Field(default_factory=_now)


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskStatus(StrEnum):
    OPEN = "open"
    DONE = "done"


class Role(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class Task(Record):
    """Something to do, perhaps by a day or an exact time."""

    kind: Literal["task"] = "task"
    title: Title
    status: TaskStatus = TaskStatus.OPEN
    priority: Priority = Priority.MEDIUM
    due: Moment | Day | None = None
    project_id: UUID | None = None
    notes: Text = Field(default="", max_length=2000)


type Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class Repeat(_Shape):
    """How an event repeats, such as every 2 weeks on Monday and Friday. core/repeats.py uses it."""

    every: Literal["day", "week", "month", "year"]
    interval: int = Field(default=1, ge=1, le=999)
    weekdays: tuple[Weekday, ...] = ()
    """The days of a weekly event. If there are none, it is the weekday of the start."""
    week_of_month: Literal[1, 2, 3, 4, -1] | None = None
    """For a monthly event: 2 is the second such weekday of the month and -1 is the last one."""
    until: Day | None = None
    """The last day on which it can start, in the zone of the start."""
    count: int | None = Field(default=None, ge=1, le=9999)

    @model_validator(mode="after")
    def check_parts(self) -> Repeat:
        if self.until and self.count:
            raise ValueError("Choose an end day or a number of times, not both")
        if self.weekdays and self.every != "week":
            raise ValueError("Only a weekly event can have chosen weekdays")
        if self.week_of_month and self.every != "month":
            raise ValueError("Only a monthly event can have a week of the month")
        object.__setattr__(self, "weekdays", tuple(d for d in WEEKDAYS if d in self.weekdays))
        return self


class EventException(_Shape):
    """One time of a repeating event that is skipped or different. What is None is as usual."""

    day: Day
    """The day on which it would usually start, in the zone of the start."""
    skipped: bool = False
    start: Moment | Day | None = None
    end: Moment | Day | None = None
    title: Title | None = None
    location: Text | None = Field(default=None, max_length=500)
    notes: Text | None = Field(default=None, max_length=5000)
    reason: Text = Field(default="", max_length=200)

    @model_validator(mode="after")
    def check_times(self) -> EventException:
        if self.start is not None and self.end is not None:
            _check_order(self.start, self.end)
        elif self.start is not None or self.end is not None:
            raise ValueError("Give both a start and an end")
        return self


class Event(Record):
    """Something in the calendar, with exact times or whole days. The last day is included.

    One record holds all times of a repeating event: the first one, the rule and the exceptions.
    """

    kind: Literal["event"] = "event"
    title: Title
    start: Moment | Day
    end: Moment | Day
    location: Text = Field(default="", max_length=500)
    attendees: tuple[Title, ...] = Field(default=(), max_length=500)
    project_id: UUID | None = None
    notes: Text = Field(default="", max_length=5000)
    repeat: Repeat | None = None
    exceptions: tuple[EventException, ...] = Field(default=(), max_length=1000)

    @model_validator(mode="after")
    def check_times(self) -> Event:
        _check_order(self.start, self.end)
        if len({exception.day for exception in self.exceptions}) < len(self.exceptions):
            raise ValueError("A day can have only one exception")
        if self.repeat:
            self._check_repeat(self.repeat)
        return self

    def _check_repeat(self, repeat: Repeat) -> None:
        """The first time must follow the rule. Otherwise it is unclear if the event is on it."""
        day = local_day(self.start)
        if not 1900 <= day.year <= 2199:
            raise ValueError("A repeating event must start in a year from 1900 to 2199")
        if isinstance(self.start, Moment) and isinstance(self.end, Moment):
            length = self.end.at.astimezone(UTC) - self.start.at.astimezone(UTC)
        else:
            length = local_day(self.end) - day
        if length > timedelta(days=31):
            raise ValueError("A repeating event can last at most 31 days")
        if repeat.until and repeat.until < day:
            raise ValueError("The repeat must not end before the event starts")
        if repeat.weekdays and WEEKDAYS[day.weekday()] not in repeat.weekdays:
            raise ValueError("The event must start on one of the chosen weekdays")
        if repeat.week_of_month and not is_in_week(day, repeat.week_of_month):
            raise ValueError("The event must start in the chosen week of the month")


def local_day(time: Moment | date) -> date:
    """The day on the calendar in the time's own zone."""
    return time.at.date() if isinstance(time, Moment) else time


def is_in_week(day: date, week: int) -> bool:
    """Whether the day is, for example, the second (2) or last (-1) such weekday of its month."""
    if week == -1:
        return (day + timedelta(days=7)).month != day.month
    return (day.day - 1) // 7 + 1 == week


def _check_order(start: Moment | date, end: Moment | date) -> None:
    if isinstance(start, Moment) and isinstance(end, Moment):
        # Compare in UTC. Python ignores clock changes when both times share a zone.
        in_order = start.at.astimezone(UTC) <= end.at.astimezone(UTC)
    elif isinstance(start, date) and isinstance(end, date):
        in_order = start <= end
    else:
        raise ValueError("The start and end must both be times or both be days")
    if not in_order:
        raise ValueError("The end must not be before the start")


class Note(Record):
    """Text to keep. The title may be empty while the user is still writing."""

    kind: Literal["note"] = "note"
    title: Text = Field(default="", max_length=200)
    text: Text = ""
    tags: tuple[Title, ...] = ()
    pinned: bool = False


class Action(_Shape):
    """Something that an assistant did for the user, shown as a card below its words."""

    done: Text = Field(max_length=100)
    """What was done, such as Moved."""
    title: Text = Field(max_length=200)
    detail: Text = Field(default="", max_length=500)
    record_id: UUID | None = None
    record_kind: str = ""
    day: date | None = None
    """The day on which the calendar shows it now."""


type Assistant = Literal[
    "general", "personal", "calendar", "tasks", "documents", "research", "tables"
]


class Conversation(Record):
    """A chat. Its messages point to it, so a long chat does not have to be loaded at once."""

    kind: Literal["conversation"] = "conversation"
    title: Text = Field(default="", max_length=200)
    learning_paused: bool = False
    """The user does not want Lumi to remember facts from this chat."""
    summary: Text = ""
    """What was said up to `summary_until`, in short. A model gets this instead of the messages."""
    summary_until: UUID | None = None


class Message(Record):
    """One thing said in a conversation."""

    kind: Literal["message"] = "message"
    conversation_id: UUID
    role: Role
    text: Text
    state: Literal["complete", "stopped", "incomplete"] = "complete"
    """A reply is incomplete until its last word is saved, so half a reply never looks finished."""
    assistant: Assistant | Literal[""] = ""
    """Who wrote the reply. It is empty for the user's own messages, and before format 3."""
    actions: tuple[Action, ...] = ()
    problem: Text = ""
    """Why the reply could not be written or finished, in words for the user."""


class Project(Record):
    """A name that groups tasks and events."""

    kind: Literal["project"] = "project"
    title: Title


class Reminder(Record):
    """Something that Lumi does at a time, such as ringing. It repeats in the way an event does."""

    kind: Literal["reminder"] = "reminder"
    title: Title
    what: Literal["reminder", "briefing"] = "reminder"
    start: Moment
    """The first time. Repeats follow the clock of this zone. A briefing follows the user."""
    repeat: Repeat | None = None
    missed: Literal["late", "merge", "drop"] = "late"
    """What happens to times that passed while Lumi was off: each one late, all as one, or none."""
    is_on: bool = True

    @model_validator(mode="after")
    def check_repeat(self) -> Reminder:
        self.as_event()
        return self

    def as_event(self) -> Event:
        """An event at the same times, so that core/repeats.py can work them out."""
        return Event(title=self.title, start=self.start, end=self.start, repeat=self.repeat)


class Workflow(Record):
    """A routine that the user defines. M9 decides what a step contains."""

    kind: Literal["workflow"] = "workflow"
    title: Title
    steps: tuple[dict[str, JsonValue], ...] = ()


class Memory(Record):
    """A fact that Lumi remembers about the user, and the record it came from."""

    kind: Literal["memory"] = "memory"
    text: Annotated[Text, AfterValidator(_require_visible_text)]
    source_id: UUID | None = None
    """The message or the chat that it came from."""
    assistant: Assistant | Literal[""] = ""
    """The one assistant it is meant for, or empty if all of them should know it."""
    origin: Literal["told", "chat"] = "told"
    """The user asked Lumi to remember it, or Lumi noticed it in a chat."""
    confidence: int = Field(default=90, ge=0, le=100)
    proof: Text = Field(default="", max_length=1000)
    """The user's own words."""
    said_at: UtcTime | None = None
    until: Day | None = None
    """The last day on which it holds, such as the end of a trip."""
    state: Literal["active", "conflict", "merged", "dropped"] = "active"
    reason: Text = Field(default="", max_length=500)
    """Why it is no longer active, or what speaks against it."""
    related: tuple[UUID, ...] = ()
    """What it was merged into or replaced by, or what it is in conflict with."""
    settled: tuple[Text, ...] = ()
    """Conflicts that the user has decided, so that they do not come up again."""


RECORD_TYPES: dict[str, type[Record]] = {
    "task": Task,
    "event": Event,
    "note": Note,
    "conversation": Conversation,
    "message": Message,
    "project": Project,
    "reminder": Reminder,
    "workflow": Workflow,
    "memory": Memory,
}

# For each kind, the steps that turn format 1 into 2, 2 into 3 and so on. Never change an old step.
Upgrade = Callable[[dict[str, Any]], dict[str, Any]]
UPGRADES: dict[str, list[Upgrade]] = {kind: [] for kind in RECORD_TYPES}

PROJECT_IDS = UUID("5f0c1f0e-6d0a-4d8e-9b0f-2a4c7e5d1b36")


def _use_project_id(task: dict[str, Any]) -> dict[str, Any]:
    """Format 1 held the name of the project. The same name always gives the same id."""
    name = task.pop("project", None)
    task["project_id"] = str(uuid5(PROJECT_IDS, name.strip().casefold())) if name else None
    return task


UPGRADES["task"].append(_use_project_id)
# Format 2 of an event added the repeat, the exceptions, the place and more. All may be missing.
UPGRADES["event"].append(lambda event: event)
# Format 2 of a message added its state.
UPGRADES["message"].append(lambda message: message)
# Format 3 of a message, and format 2 of a chat and a memory, are for the assistants. All that they
# added may be missing.
UPGRADES["message"].append(lambda message: message)
UPGRADES["conversation"].append(lambda conversation: conversation)
UPGRADES["memory"].append(lambda memory: memory)
# Format 3 of a memory added how sure it is, where it comes from, and its state.
UPGRADES["memory"].append(lambda memory: memory)


def save_record(record: Record) -> dict[str, Any]:
    """Return the record as plain values that can be written as JSON."""
    values = record.model_dump(mode="json")
    return {"format": len(UPGRADES[values["kind"]]) + 1, **values}


def load_record(saved: Mapping[str, Any]) -> Record:
    """Load a saved record, upgrading it first if it was saved in an older format."""
    values = dict(saved)
    kind = values.get("kind")
    found = values.pop("format", None)
    if not isinstance(kind, str) or kind not in RECORD_TYPES:
        raise RecordError("The record is of an unknown kind.")
    if type(found) is not int or found < 1:
        raise RecordError(f"The {kind} has no valid format number.")
    steps = UPGRADES[kind]
    if found > len(steps) + 1:
        raise RecordError(f"The {kind} was saved by a newer version of Lumi. Update Lumi.")
    for step in steps[found - 1 :]:
        values = step(values)
    return _build(kind, values, "could not be loaded")


def new_record(kind: str, values: Mapping[str, Any]) -> Record:
    """Build a record from values that another program wrote."""
    return _build(kind, values, "could not be read")


def change_record(record: Record, changes: Mapping[str, Any]) -> Record:
    """Return a copy with some fields changed. All fields are checked again."""
    values = record.model_dump(mode="json")
    return _build(values["kind"], {**values, **changes}, "could not be saved")


def _build(kind: str, values: Mapping[str, Any], problem: str) -> Record:
    try:
        return RECORD_TYPES[kind].model_validate(values)
    except ValidationError as error:
        # A problem of the whole record, such as an end before the start, has no field.
        fields = {
            str(item["loc"][0]): item["msg"].removeprefix("Value error, ")
            for item in error.errors()
            if item["loc"]
        }
        where = f" Check: {', '.join(sorted(fields))}." if fields else ""
        # "from None" because the original error could be logged with the user's text.
        raise RecordError(f"The {kind} {problem}.{where}", fields) from None
