"""Routes for tasks, notes and projects, their history and the trash.

One set of routes serves every kind of record, because saving and deleting work the same.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Records, Store
from app.api.errors import ApiError, ErrorCode
from app.core.records import (
    Event,
    Note,
    OwnAssistant,
    Project,
    Reminder,
    Role,
    Task,
    Workflow,
)
from app.repositories.records import Query as Search
from app.repositories.records import Sort
from app.schemas.records import (
    ChangeRequest,
    CreateRequest,
    DatedItem,
    HistoryResponse,
    LinkedResponse,
    ListItem,
    ListQuery,
    ListResponse,
    RecordResponse,
    RestoreRequest,
    TrashResponse,
    VersionItem,
    VersionNumber,
)
from app.services.keeping import expiring_soon

router = APIRouter(tags=["records"])


@router.get("/records")
async def list_records(query: Annotated[ListQuery, Query()], records: Records) -> ListResponse:
    """List or search records, one page at a time."""
    page = await records.find(
        Search(
            words=query.q,
            kinds=tuple(query.kind),
            old_versions=query.old_versions,
            status=query.status,
            project_id=query.project_id,
            due=(query.due, query.zone) if query.due else None,
            pinned=query.pinned,
            sort=query.sort or (Sort.BEST if query.q.strip() else Sort.CHANGED),
            descending=query.descending,
            offset=query.offset,
            limit=query.limit,
        )
    )
    items = [ListItem.model_validate(found) for found in page.items]
    return ListResponse(items=items, total=page.total)


@router.post("/records", status_code=201)
async def create_record(body: CreateRequest, records: Records) -> RecordResponse:
    """Save a new task, note, project, reminder, workflow or own assistant."""
    now = datetime.now(UTC)
    own = {"id": body.save_id, "version": 1, "created_at": now, "updated_at": now}
    record = body.record.model_copy(update=own)
    return RecordResponse(record=await records.create(record, Role.USER, str(body.save_id)))


@router.get("/records/{record_id}")
async def read_record(record_id: UUID, records: Records) -> RecordResponse:
    return RecordResponse(record=await records.get(record_id))


@router.patch("/records/{record_id}")
async def update_record(record_id: UUID, body: ChangeRequest, records: Records) -> RecordResponse:
    """Save changed fields.

    If someone else changed the same field first, nothing is saved. The answer then has status
    409, with both versions and a suggestion that combines them.
    """
    await _require_editable(records, record_id)
    record = await records.update(
        record_id,
        body.base_version,
        body.changes,
        Role.USER,
        str(body.save_id),
        body.remark or None,
    )
    return RecordResponse(record=record)


@router.delete("/records/{record_id}", status_code=204)
async def delete_record(record_id: UUID, records: Records) -> None:
    """Move a record to the trash. Doing it twice is fine."""
    await records.delete(record_id)


@router.post("/records/{record_id}/restore")
async def restore_record(record_id: UUID, records: Records) -> RecordResponse:
    """Take a record out of the trash."""
    return RecordResponse(record=await records.restore(record_id))


@router.get("/records/{record_id}/linked")
async def count_linked(record_id: UUID, records: Records) -> LinkedResponse:
    """Count the tasks of a project, so that the user knows before deleting it."""
    return LinkedResponse(count=await records.count_linked(record_id))


@router.get("/records/{record_id}/versions")
async def list_versions(
    record_id: UUID, records: Records, every_save: bool = False
) -> HistoryResponse:
    """List the versions, newest first. Quick saves are grouped, unless every save is wanted."""
    versions = await records.history(record_id, every_save)
    return HistoryResponse(versions=[VersionItem.model_validate(item) for item in versions])


@router.get("/records/{record_id}/versions/{number}")
async def read_version(record_id: UUID, number: VersionNumber, records: Records) -> RecordResponse:
    return RecordResponse(record=await records.get_version(record_id, number))


@router.post("/records/{record_id}/versions/{number}/restore")
async def restore_version(
    record_id: UUID, number: VersionNumber, body: RestoreRequest, records: Records
) -> RecordResponse:
    """Save the content of an old version as a new version."""
    # An old version of an event is complete and was right once, so it needs no calendar rules.
    if not isinstance(await records.get(record_id), Event):
        await _require_editable(records, record_id)
    record = await records.restore_version(
        record_id, number, body.base_version, Role.USER, str(body.save_id)
    )
    return RecordResponse(record=record)


@router.get("/trash")
async def read_trash(records: Records, store: Store) -> TrashResponse:
    """List what is in the trash, and what goes there soon because nobody used it."""
    settings = store.current
    keep, old = timedelta(days=settings.trash_days), timedelta(days=settings.old_item_days)
    deleted = await records.trash()
    expiring = await expiring_soon(records, settings, datetime.now(UTC))
    return TrashResponse(
        items=[DatedItem(record=i.record, since=i.time, until=i.time + keep) for i in deleted],
        expiring=[DatedItem(record=i.record, since=i.time, until=i.time + old) for i in expiring],
        trash_days=settings.trash_days,
    )


async def _require_editable(records: Records, record_id: UUID) -> None:
    kinds = Task | Note | Project | Reminder | Workflow | OwnAssistant
    if not isinstance(await records.get(record_id), kinds):
        message = "This kind of item cannot be changed here."
        raise ApiError(400, ErrorCode.REFUSED, message)
