"""Request and response shapes for tasks, notes, projects, their history and the trash."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, SerializeAsAny

from app.core.records import (
    Day,
    Note,
    OwnAssistant,
    Project,
    Record,
    Reminder,
    Role,
    Task,
    TaskStatus,
    Workflow,
    Zone,
)
from app.repositories.records import Sort

VersionNumber = Annotated[int, Field(ge=1, le=2**31)]


class ListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: list[Literal["task", "note", "project", "message"]] = Field(min_length=1)
    q: str = Field(default="", max_length=200)
    """Words to search for. Each may be unfinished. Projects are not searched."""
    old_versions: bool = False
    """Also search text that is only in an earlier version."""
    status: TaskStatus | None = None
    project_id: UUID | None = None
    due: Annotated[Day | None, Field(ge=date(1900, 1, 1), le=date(2200, 1, 1))] = None
    zone: Zone = "UTC"
    """The zone in which the `due` day begins and ends."""
    pinned: bool | None = None
    sort: Sort | None = None
    """The default is the best match for a search, and the latest change for a list."""
    descending: bool = True
    offset: int = Field(default=0, ge=0, le=1_000_000)
    limit: int = Field(default=20, ge=0, le=200)
    """Use 0 to get only the total."""


class TextPart(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    is_match: bool


class ListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    record: SerializeAsAny[Record]
    title: list[TextPart]
    extract: list[TextPart]
    """The text around the match. Empty without a search."""
    old_version: int | None
    """Set if the words are only in this earlier version."""


class ListResponse(BaseModel):
    items: list[ListItem]
    total: int
    """How many fit in all, not only on this page."""


class RecordResponse(BaseModel):
    record: SerializeAsAny[Record]


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_id: UUID
    """Make a new one for each save and repeat it for a retry. It becomes the id of the record."""
    record: Annotated[
        Task | Note | Project | Reminder | Workflow | OwnAssistant, Field(discriminator="kind")
    ]
    """Lumi itself sets the id, the version and the times."""


class ChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_id: UUID
    """Make a new one for each save and repeat it for a retry, so nothing is saved twice."""
    base_version: VersionNumber
    """The version that was on the screen when the user started to edit."""
    changes: dict[str, JsonValue]
    remark: str = Field(default="", max_length=200)
    """What the user calls this version."""


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    save_id: UUID
    base_version: VersionNumber


class LinkedResponse(BaseModel):
    count: int


class VersionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    saved_at: datetime
    author: Role
    remark: str | None


class HistoryResponse(BaseModel):
    versions: list[VersionItem]


class DatedItem(BaseModel):
    record: SerializeAsAny[Record]
    since: datetime
    """When it was deleted, or last used if it is not in the trash."""
    until: datetime
    """From when Lumi removes it for good, or moves it to the trash if it is not there yet."""


class TrashResponse(BaseModel):
    items: list[DatedItem]
    expiring: list[DatedItem]
    """Old items that go to the trash soon, unless someone uses them."""
    trash_days: int
