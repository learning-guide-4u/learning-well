"""Request and response shapes for the allowed folders and the files in them."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

FilePath = Annotated[str, Field(min_length=1, max_length=4000)]


class FolderItem(BaseModel):
    id: UUID
    path: str
    can_write: bool
    added_at: datetime
    is_there: bool
    """False if the folder was moved, or its drive is not connected."""


class FoldersResponse(BaseModel):
    folders: list[FolderItem]


class AllowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: FilePath
    """A full path, such as D:\\Work\\Alpha. Everything in the folder is allowed too."""
    can_write: bool = False


class EntryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    path: str
    kind: Literal["folder", "file", "blocked"]
    """Blocked is a link that leads out of the allowed folders, or that is broken."""
    size: int | None
    changed_at: datetime | None
    is_hidden: bool


class ListingResponse(BaseModel):
    path: str
    root: str
    """The allowed folder that this one is in. There is no way further up."""
    can_write: bool
    entries: list[EntryItem]
    is_cut: bool
    """There are more entries than these."""


class TextResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    text: str
    version: str
    """Send it back to save, so that no other change is overwritten."""
    can_write: bool


class WriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: FilePath
    text: str
    base_version: str | None = None
    """The version that the user started from. Leave it out to make a new file."""
