"""Routes for the calendar. The history and the trash of events are in records.py, as for all."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Records
from app.core.phrases import understand
from app.core.records import Event, Zone
from app.repositories.records import NotFoundError
from app.schemas.calendar import (
    CalendarDay,
    CalendarItem,
    CalendarQuery,
    CalendarResponse,
    ChangeEventRequest,
    ClashItem,
    CreateEventRequest,
    EventResponse,
    OutcomeResponse,
    PhraseRequest,
    PhraseResponse,
    ShiftItem,
)
from app.services import calendar
from app.services.calendar import Item, Outcome

router = APIRouter(tags=["calendar"])


@router.get("/calendar")
async def read_calendar(
    query: Annotated[CalendarQuery, Query()], records: Records
) -> CalendarResponse:
    """List what takes place on some days. Repeating events are filled in and clashes marked."""
    items = await records.reuse(
        ("calendar", query.first, query.last, query.zone),
        lambda: calendar.read_calendar(records, query.first, query.last, query.zone),
    )
    events = {item.event.id: item.event for item in items}
    return CalendarResponse(items=[_item(item) for item in items], events=list(events.values()))


@router.post("/calendar")
async def create_event(body: CreateEventRequest, records: Records) -> OutcomeResponse:
    """Save a new event, or only see what it would clash with."""
    now = datetime.now(UTC)
    own = {"id": body.save_id, "version": 1, "created_at": now, "updated_at": now}
    event = body.event.model_copy(update=own)
    return _outcome(await calendar.create_event(records, event, str(body.save_id), body.preview))


@router.post("/calendar/phrase")
async def read_phrase(body: PhraseRequest) -> PhraseResponse:
    """Understand a time in words. Nothing is saved, so that the user can check it first."""
    found = understand(body.text, datetime.now(UTC), body.zone)
    return PhraseResponse.model_validate(found, from_attributes=True)


@router.get("/calendar/{event_id}")
async def read_event(
    event_id: UUID, day: CalendarDay, zone: Zone, records: Records
) -> EventResponse:
    """Read an event, and learn when a clock change moves it for the viewer after this day."""
    event = await records.get(event_id)
    if not isinstance(event, Event):
        raise NotFoundError("This event does not exist.")
    shift = calendar.next_shift(event, day, zone)
    return EventResponse(event=event, shift=ShiftItem.model_validate(shift) if shift else None)


@router.patch("/calendar/{event_id}")
async def change_event(
    event_id: UUID, body: ChangeEventRequest, records: Records
) -> OutcomeResponse:
    """Change or delete one time of an event, this and the following ones, or all.

    If someone else changed the same part first, nothing is saved, and the answer has status 409.
    """
    outcome = await calendar.change_event(
        records,
        event_id,
        body.base_version,
        body.day,
        body.scope,
        body.action,
        body.changes.sent(),
        body.save_id,
        body.preview,
    )
    return _outcome(outcome)


def _item(item: Item) -> CalendarItem:
    event, found = item.event, item.occurrence
    change = found.exception
    texts = {
        name: getattr(event, name)
        if change is None or getattr(change, name) is None
        else getattr(change, name)
        for name in ("title", "location", "notes")
    }
    return CalendarItem(
        event_id=event.id,
        day=found.day,
        start=found.start,
        end=found.end,
        exception=None if change is None else "moved" if change.start else "changed",
        clashes=item.clashes,
        **texts,
    )


def _outcome(outcome: Outcome) -> OutcomeResponse:
    clashes = []
    for clash in outcome.clashes:
        other = _item(clash.other)
        clashes.append(
            ClashItem(
                day=clash.day,
                event_id=other.event_id,
                title=other.title,
                start=other.start,
                end=other.end,
            )
        )
    return OutcomeResponse(
        event=outcome.event,
        new_event=outcome.new_event,
        dropped=outcome.dropped,
        clashes=clashes,
    )
