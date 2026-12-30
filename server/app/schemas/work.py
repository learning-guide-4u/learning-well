"""Request and response shapes for chats, jobs, reminders, uploads and the live feed."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.records import AUTO, Assistant, Message, Priority, Reminder, Text, Zone
from app.repositories.work import MOST_TRIES, JobKind, JobStatus, UploadStatus
from app.schemas.models import Usd

type PausableKind = Literal["import", "briefing", "index"]


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JobItem(_Item):
    id: UUID
    kind: JobKind
    title: str
    priority: Priority
    status: JobStatus
    """Retrying means that it failed and gets another try. Failed means that it gave up."""
    waits_for: Literal["", "pause", "place"] = ""
    """Why it has not started: its kind is paused, or all places are in use."""
    due_at: datetime
    next_try_at: datetime
    tries: int
    most_tries: int = MOST_TRIES
    done: int
    total: int
    """How many parts it has, or 0 if nobody knows yet."""
    note: str
    """What it is doing, what came out, or why it failed."""
    missed: Literal["", "late", "merged", "dropped"]
    """What happened to it because Lumi was off when it was due."""
    times: int
    """How many missed times it stands for."""
    reminder_id: UUID | None
    started_at: datetime | None
    finished_at: datetime | None


class JobQuery(_Request):
    status: list[JobStatus] = []
    since: AwareDatetime | None = None
    """Count finished jobs only from here, such as from the beginning of today."""
    offset: int = Field(default=0, ge=0, le=1_000_000)
    limit: int = Field(default=20, ge=0, le=200)


class JobsResponse(BaseModel):
    jobs: list[JobItem]
    total: int
    counts: dict[JobStatus, int]
    places: int
    places_in_use: int
    paused: list[PausableKind]
    unseen: list[JobItem]
    """Reminders that rang and that the user has not seen yet."""


class PauseRequest(_Request):
    kinds: list[PausableKind]
    """The kinds that do not start for now. An empty list lets all go on."""


class ReminderItem(BaseModel):
    reminder: Reminder
    next_at: datetime | None
    last: JobItem | None


class RemindersResponse(BaseModel):
    items: list[ReminderItem]


class UploadRequest(_Request):
    save_id: UUID
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0, le=2**53)
    modified_at: int = Field(ge=-(2**53), le=2**53)
    """In milliseconds since 1970, as a browser gives it. It helps to know the same file again."""


class UploadItem(_Item):
    id: UUID
    name: str
    size: int
    received: int
    """How many bytes Lumi has. The next piece starts here."""
    status: UploadStatus
    note: str
    job: JobItem | None = None
    created_at: datetime


class UploadsResponse(BaseModel):
    uploads: list[UploadItem]


class ChatItem(BaseModel):
    id: UUID
    title: str
    used_at: datetime


class ChatsResponse(BaseModel):
    chats: list[ChatItem]
    total: int


class ReplyCost(BaseModel):
    model: str
    """The model that answered, or the last one that was asked."""
    tokens: int
    usd: Usd
    tries: int
    failed_tries: int


class MessagesResponse(BaseModel):
    title: str
    messages: list[Message]
    """The oldest first."""
    has_more: bool
    costs: dict[UUID, ReplyCost]
    """What each reply cost. A reply that no model has written is not in it."""
    learning_paused: bool
    """Lumi does not learn facts about the user from this chat."""
    writing: UUID | None
    """The reply that is being written now. Read along at /replies/{id}."""


class ChatChange(_Request):
    learning_paused: bool


class SendRequest(_Request):
    save_id: UUID
    """Make a new one for each message and repeat it for a retry. It becomes the message's id."""
    chat_id: UUID | None = None
    """Leave it out to start a new chat."""
    text: Annotated[Text, Field(min_length=1, max_length=100_000)]
    assistant: Assistant = AUTO
    """With "auto", Lumi finds the right one, or several."""
    zone: Zone = "UTC"
    """Where the user is, so that "tomorrow at 9" means their own morning."""


class CorrectRequest(_Request):
    """Another assistant would have been the right one."""

    save_id: UUID
    assistant: Assistant
    zone: Zone = "UTC"


class SendResponse(BaseModel):
    message: Message
    reply: Message


class ContinueRequest(_Request):
    from_start: bool = False
    """Write the reply again, instead of going on after the last word."""
    zone: Zone = "UTC"
