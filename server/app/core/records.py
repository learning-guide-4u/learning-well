"""The shared terms: what a task, event, note, conversation and message are.

Records are saved with a format number. When a shape changes, add a step to UPGRADES so that records
saved in the old shape still load.
"""

import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo, available_timezones

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from app.core.errors import LumiError


class RecordError(LumiError):
    """A saved record cannot be loaded. Messages never include what the user wrote."""


def _replace_broken_characters(value: object) -> object:
    """Replace half characters, such as an emoji cut in two, because no file can store them."""
    if isinstance(value, str):
        return value.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return value


def _require_visible_text(value: str) -> str:
    if not value.strip():
        raise ValueError("Enter some text")
    return value


def _require_known_zone(value: str) -> str:
    if value not in available_timezones():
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
    project: Title | None = None
    notes: Text = Field(default="", max_length=2000)


class Event(Record):
    """Something in the calendar, with exact times or whole days. The last day is included."""

    kind: Literal["event"] = "event"
    title: Title
    start: Moment | Day
    end: Moment | Day

    @model_validator(mode="after")
    def check_order(self) -> Event:
        if isinstance(self.start, Moment) and isinstance(self.end, Moment):
            # Compare in UTC. Python ignores clock changes when both times share a zone.
            in_order = self.start.at.astimezone(UTC) <= self.end.at.astimezone(UTC)
        elif isinstance(self.start, date) and isinstance(self.end, date):
            in_order = self.start <= self.end
        else:
            raise ValueError("The start and end must both be times or both be days")
        if not in_order:
            raise ValueError("The end must not be before the start")
        return self


class Note(Record):
    """Text to keep. The title may be empty while the user is still writing."""

    kind: Literal["note"] = "note"
    title: Text = Field(default="", max_length=200)
    text: Text = ""
    tags: tuple[Title, ...] = ()
    pinned: bool = False


class Conversation(Record):
    """A chat. Its messages point to it, so a long chat does not have to be loaded at once."""

    kind: Literal["conversation"] = "conversation"
    title: Text = Field(default="", max_length=200)


class Message(Record):
    """One thing said in a conversation."""

    kind: Literal["message"] = "message"
    conversation_id: UUID
    role: Role
    text: Text


RECORD_TYPES: dict[str, type[Record]] = {
    "task": Task,
    "event": Event,
    "note": Note,
    "conversation": Conversation,
    "message": Message,
}

# For each kind, the steps that turn format 1 into 2, 2 into 3 and so on. Never change an old step.
Upgrade = Callable[[dict[str, Any]], dict[str, Any]]
UPGRADES: dict[str, list[Upgrade]] = {kind: [] for kind in RECORD_TYPES}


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
    try:
        return RECORD_TYPES[kind].model_validate(values)
    except ValidationError as error:
        fields = sorted({str(problem["loc"][0]) for problem in error.errors() if problem["loc"]})
        where = f" Check: {', '.join(fields)}." if fields else ""
        # "from None" because the original error could be logged with the user's text.
        raise RecordError(f"The {kind} could not be loaded.{where}") from None
