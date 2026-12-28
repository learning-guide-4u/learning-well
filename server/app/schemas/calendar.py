"""Request and response shapes for the calendar."""

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.records import Day, Event, EventException, Moment, Repeat, Text, Title, Zone
from app.schemas.records import VersionNumber

CalendarDay = Annotated[Day, Field(ge=date(1900, 1, 1), le=date(2199, 12, 31))]
MOST_DAYS = 62


class CalendarQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first: CalendarDay
    last: CalendarDay
    """The last day is included."""
    zone: Zone
    """The zone of the viewer, in which these days begin and end."""

    @model_validator(mode="after")
    def check_length(self) -> Self:
        if not 0 <= (self.last - self.first).days < MOST_DAYS:
            raise ValueError(f"Ask for 1 to {MOST_DAYS} days, and the first one first")
        return self


class CalendarItem(BaseModel):
    """One time of an event. The rest, such as its project, is in the event itself."""

    event_id: UUID
    day: date
    """The day on which it would usually start, in its own zone. Send it back to change it."""
    start: Moment | Day
    end: Moment | Day
    title: str
    location: str
    notes: str
    exception: Literal["moved", "changed"] | None
    clashes: list[int]
    """The positions of the items in this list that overlap it."""


class CalendarResponse(BaseModel):
    items: list[CalendarItem]
    """In order. A skipped time is not here, but in the exceptions of its event."""
    events: list[Event]


class ShiftItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    start: datetime
    """The new time, in the zone of the viewer."""
    zones: list[str]
    """The zones that changed their clocks."""


class EventResponse(BaseModel):
    event: Event
    shift: ShiftItem | None
    """When a clock change next moves this event for the viewer."""


class PhraseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=200)
    """Such as "next Friday 5pm" or "every weekday at 6pm"."""
    zone: Zone
    """The zone of the user, which decides what "today" is."""


class Meaning(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    start: Moment | Day
    end: Moment | Day
    """An hour after the start, unless the words say something else."""


class PhraseResponse(Meaning):
    repeat: Repeat | None
    title: str
    """What to do, from words such as "remind me in 2 hours to call Priya". Often empty."""
    note: str
    """Something that the user should check. Often empty."""
    other: Meaning | None
    """The other meaning, if the words can mean two things."""


class CreateEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_id: UUID
    """Make a new one for each save and repeat it for a retry. It becomes the id of the event."""
    event: Event
    """Lumi itself sets the id, the version and the times of saving."""
    preview: bool = False
    """Save nothing, and only tell what would clash."""


class EventChanges(BaseModel):
    """What the user changed. A field that is not sent stays as it is."""

    model_config = ConfigDict(extra="forbid")

    title: Title = ""
    start: Moment | Day = date.min
    end: Moment | Day = date.min
    location: Text = ""
    attendees: tuple[Title, ...] = ()
    project_id: UUID | None = None
    notes: Text = ""
    repeat: Repeat | None = None
    reason: Annotated[Text, Field(max_length=200)] = ""
    """Why one time is different. Only for the scope "this"."""

    def sent(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.model_fields_set}


class ChangeEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_id: UUID
    """Make a new one for each save and repeat it for a retry, so nothing is saved twice."""
    base_version: VersionNumber
    """The version that was on the screen when the user started to edit."""
    day: CalendarDay
    """The time that the user chose, named by the `day` of its calendar item."""
    scope: Literal["this", "following", "all"]
    action: Literal["change", "delete", "undo"] = "change"
    """Undo brings one time back to normal."""
    changes: EventChanges = EventChanges()
    preview: bool = False
    """Save nothing, and only tell what would happen."""

    @model_validator(mode="after")
    def check_reason(self) -> Self:
        if self.scope != "this" and "reason" in self.changes.model_fields_set:
            raise ValueError("Only a change to one time can have a reason")
        return self


class ClashItem(BaseModel):
    day: date
    """The time of the changed event that clashes."""
    event_id: UUID
    title: str
    start: Moment | Day
    end: Moment | Day


class OutcomeResponse(BaseModel):
    event: Event | None
    """None if the whole event is in the trash now."""
    new_event: Event | None
    """The new series, after a change to this and the following times."""
    dropped: list[EventException]
    """Exceptions that are lost, because the series no longer has their day."""
    clashes: list[ClashItem]
    """The first few within three months. They are only a hint."""
