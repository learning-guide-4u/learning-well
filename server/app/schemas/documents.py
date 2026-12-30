"""Request and response shapes for the indexed folders, answers, contradictions and quality."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.records import Text, Zone
from app.repositories.documents import Decision, Finder
from app.schemas.files import FilePath
from app.schemas.records import TextPart

type DocumentKind = Literal["text", "table", "word", "pdf"]
type AnswerStatus = Literal["answered", "partly", "not_found", "passages"]


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunItem(_Item):
    """What came out of going through a folder the last time."""

    is_repair: bool
    started_at: datetime
    finished_at: datetime | None
    done: int
    total: int
    changed: int
    unchanged: int
    moved: int
    removed: int
    failed: int
    other: int
    resumed_from: int
    """How many files were done when it was interrupted, or 0."""


class IndexedFolderItem(BaseModel):
    id: UUID
    path: str
    state: Literal["ready", "indexing", "damaged", "missing", "stopped"]
    files: int
    failed: int
    passages: int
    without_meaning: int
    job_id: UUID | None
    run: RunItem | None


class ProblemItem(BaseModel):
    path: str
    name: str
    problem: str
    is_partly: bool
    """The rest of the file could be read."""


class DocumentsResponse(BaseModel):
    folders: list[IndexedFolderItem]
    problems: list[ProblemItem]
    has_meaning: bool
    """Whether the small model for the search by meaning is on this computer."""


class IndexRequest(_Request):
    path: FilePath


class RunRequest(_Request):
    repair: bool = False
    """Look for damage first, and read damaged files again."""


class StartedResponse(BaseModel):
    job_id: UUID


class AskRequest(_Request):
    question: Annotated[Text, Field(min_length=1, max_length=2000)]
    kinds: list[DocumentKind] = []
    since: AwareDatetime | None = None
    """Only files that were changed after this."""
    zone: Zone = "UTC"


class PassageItem(BaseModel):
    key: UUID
    name: str
    path: str
    folder: str
    place: str
    heading: str
    kind: str
    changed_at: datetime


class SourceItem(BaseModel):
    number: int
    """Its number in the answer, or 0 if the answer does not use it."""
    passage: PassageItem
    quote: list[TextPart]
    marked: str
    why: str
    score: float
    parts: dict[str, float]
    copies: list[str]


class SideItem(BaseModel):
    name: str
    path: str
    place: str
    quote: str
    value: str
    changed_at: datetime
    passage: UUID


class ContradictionItem(BaseModel):
    id: UUID
    topic: str
    sides: list[SideItem]
    found_by: Finder
    found_at: datetime
    status: Decision
    choice: int | None


class AnswerResponse(BaseModel):
    status: AnswerStatus
    text: str
    missing: str
    """What the documents do not say."""
    sources: list[SourceItem]
    ranking: str
    contradictions: list[ContradictionItem]
    unproven: list[str]
    """Numbers in the answer that are in none of its sources."""
    problem: str
    """Why no model has written an answer."""
    guarded: list[str]
    """What was kept away from the model: a closed file, or orders in a document."""
    files: int
    unread: int
    """How many files were searched, and how many could not be read."""


class PassageResponse(BaseModel):
    passage: PassageItem
    before: str
    parts: list[TextPart]
    after: str


class ContradictionsResponse(BaseModel):
    contradictions: list[ContradictionItem]


class DecideRequest(_Request):
    status: Decision
    choice: int | None = Field(default=None, ge=0, le=3)
    """Which side is right, counted from 0. Only for "settled"."""


class QuestionItem(_Item):
    id: UUID
    question: str
    file: str
    text: str
    place: int | None = None
    """At which place the last run found it. 0: not found. Nothing: not asked yet."""


class QuestionRequest(_Request):
    id: UUID
    """Make a new one for a new question. An id that exists changes that question."""
    question: Annotated[Text, Field(min_length=1, max_length=2000)]
    file: Annotated[Text, Field(max_length=400)] = ""
    """The name of the file with the answer. Empty if finding nothing is right."""
    text: Annotated[Text, Field(max_length=400)] = ""


class QualityRunItem(BaseModel):
    id: UUID
    made_at: datetime
    score: float
    found: int
    asked: int
    method: str
    is_new_method: bool
    change: float | None
    """Compared with the run before, only on the questions that both have."""


class QualityResponse(BaseModel):
    questions: list[QuestionItem]
    runs: list[QualityRunItem]
    """The oldest first."""
    month_change: float | None
    """The last run compared with the last one that is at least four weeks older."""
