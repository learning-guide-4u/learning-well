"""Request and response shapes for the runs of the assistants and for the memories."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.records import Day, Memory, Text
from app.repositories.runs import RunKind, RunStatus, StepStatus
from app.schemas.models import Usd
from app.schemas.records import VersionNumber

type TemplateName = Literal["clean", "bold", "dark"]
LongText = Annotated[Text, Field(max_length=400_000)]
Wish = Annotated[Text, Field(max_length=2000)]


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartRequest(_Request):
    save_id: UUID
    """Make a new one for each run and repeat it for a retry. It becomes the id of the run."""


class MeetingRequest(StartRequest):
    title: Annotated[Text, Field(max_length=200)] = ""
    text: Annotated[LongText, Field(min_length=1)]
    day: Annotated[Day, Field(ge=date(1970, 1, 1), le=date(2190, 1, 1))]


class SlidesRequest(StartRequest):
    topic: Annotated[Text, Field(min_length=1, max_length=500)]
    text: LongText = ""
    """A document or notes to make the presentation from."""
    use_documents: bool = True
    count: int = Field(default=6, ge=2, le=15)
    template: TemplateName = "clean"
    wish: Wish = ""


class EmailRequest(StartRequest):
    text: Annotated[Text, Field(min_length=1, max_length=100_000)]
    wish: Wish = ""
    """What the user wants to say, such as "Say yes, but not before Friday"."""
    use_documents: bool = True


class Changes(_Request):
    """What is different in a replay. Everything that is left out stays as it was."""

    model: Annotated[str, Field(max_length=200)] | None = None
    wish: Wish | None = None
    checks: Annotated[int, Field(ge=0, le=3)] | None = None
    template: TemplateName | None = None


class AgainRequest(StartRequest):
    from_step: Annotated[str, Field(max_length=40)] = ""
    """Take over everything before this step. Empty means from the start."""
    changes: Changes = Changes()


class DraftRequest(_Request):
    subject: Annotated[Text, Field(max_length=300)]
    text: Annotated[Text, Field(max_length=20_000)]


class RunItem(_Item):
    id: UUID
    kind: RunKind
    title: str
    about: str = ""
    """What came out in a few words, such as "3 Mar 2026, 52 min, 5 people"."""
    status: RunStatus
    """Partly means that some steps failed, and what the others found is there."""
    problem: str
    settings: dict[str, Any]
    root_id: UUID
    parent_id: UUID | None
    from_step: str
    is_main: bool
    created_at: datetime
    finished_at: datetime | None


class StepItem(_Item):
    key: str
    title: str
    level: int
    """Steps with the same number run side by side."""
    status: StepStatus
    tries: int
    problem: str
    is_temporary: bool
    is_copied: bool
    ms: int
    model: str
    usd: Usd = Decimal(0)
    made: str = ""
    """The beginning of what came out."""


class RunsResponse(BaseModel):
    runs: list[RunItem]
    total: int


class RunResponse(BaseModel):
    run: RunItem
    steps: list[StepItem]
    given: str
    """The first lines of what the run works on."""
    result: dict[str, Any] | None
    family: list[RunItem]
    """This run and all its replays, the first one first."""
    usd: Usd
    ms: int


class StartResponse(BaseModel):
    run: RunItem
    is_known: bool
    """The same input was worked on before, so nothing new was started."""


class LineItem(_Item):
    text: str
    is_different: bool


class PairItem(BaseModel):
    title: str
    one: StepItem | None
    two: StepItem | None
    result: Literal["same", "changed", "new", "missing"]


class CompareResponse(BaseModel):
    one: RunItem
    two: RunItem
    steps: list[PairItem]
    first: list[LineItem]
    second: list[LineItem]
    changed: int
    new: int
    gone: int


class MeetingsResponse(BaseModel):
    trends: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    promises: list[dict[str, Any]]
    """What somebody said they would do, and whose task is still open."""


class MemoryItem(BaseModel):
    memory: Memory
    strength: int
    """How sure Lumi is today, from 0 to 100."""
    uses: int
    merged: int
    against: list[str]


class MemoriesResponse(BaseModel):
    items: list[MemoryItem]
    counts: dict[str, int]
    is_learning: bool


class SourceItem(_Item):
    kind: Literal["message", "chat", "you", "gone"]
    chat_id: UUID | None
    title: str
    said_at: datetime | None


class UseItem(_Item):
    assistant: str
    times: int
    last_at: datetime


class WhyResponse(_Item):
    memory: Memory
    strength: int
    source: SourceItem
    answer: str
    """The answer to "why do you know this?" in plain words."""
    uses: list[UseItem]
    merged: list[Memory]
    against: list[Memory]
    versions: int


class NewMemoryRequest(StartRequest):
    text: Annotated[Text, Field(min_length=1, max_length=500)]


class ChangeMemoryRequest(StartRequest):
    base_version: VersionNumber
    text: Annotated[Text, Field(min_length=1, max_length=500)]


class DecideMemoryRequest(_Request):
    keep: Literal["this", "both", "back"]
    """This one, both of them, or use one again that was merged or dropped."""


class CleanedResponse(_Item):
    merged: int
    dropped: int
    conflicts: int
