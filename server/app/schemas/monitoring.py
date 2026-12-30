"""Request and response shapes for monitoring and for the quality tests."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.numbers import Verdict
from app.core.records import Text
from app.repositories.evaluation import Side, TestKind, TestStatus
from app.schemas.models import Usd
from app.services.monitoring import State

type AssistantName = Annotated[str, Field(max_length=100)]


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RangeItem(_Item):
    middle: float
    low: float
    high: float


# Finding a run


class FoundStepItem(_Item):
    name: str
    details: dict[str, str]
    status: str
    ms: int | None
    usd: Usd | None
    depth: int


class FoundRunResponse(_Item):
    id: str
    what: str
    started_at: datetime
    status: str
    ms: int | None
    usd: Usd
    steps: list[FoundStepItem]
    hidden: int
    """How many texts are left out, because they can be private."""


class RecentRunItem(_Item):
    id: str
    what: str
    assistant: str
    started_at: datetime
    ms: int
    usd: Usd
    calls: int
    is_failed: bool


class RecentRunsResponse(BaseModel):
    items: list[RecentRunItem]
    total: int


# Costs


class DayCostItem(_Item):
    day: date
    usd: float


class DayRangeItem(_Item):
    day: date
    sum: RangeItem


class CostReportResponse(_Item):
    """The amounts are estimates or sums for a drawing, so they are plain numbers here."""

    days: list[DayCostItem]
    so_far: float
    based_on: int
    end: RangeItem | None
    totals: list[float]
    """101 equally likely results for the whole month, from the cheapest to the dearest."""
    course: list[DayRangeItem]
    quarter: RangeItem | None
    budget: int


# Health and crash reports


class HealthItemResponse(_Item):
    key: str
    name: str
    state: State
    says: str


class CrashReportItem(_Item):
    """All that is in a report. Exactly this is sent, if the user allows it."""

    id: str
    error: str
    steps: list[str]
    lumi: str
    python: str
    system: str
    first_at: str
    last_at: str
    count: int


class HealthResponse(BaseModel):
    items: list[HealthItemResponse]
    version: str
    reports: list[CrashReportItem]
    is_shared: bool
    """The user has allowed to send reports."""
    has_address: bool
    """There is an address to which they can go."""


# Quality tests


class TestRequest(_Request):
    save_id: UUID
    """Make a new one for each test and repeat it for a retry. It becomes the id of the test."""
    kind: TestKind
    assistant: AssistantName = ""
    """Empty means all assistants that come with Lumi."""
    proposed: Annotated[Text, Field(max_length=8000)] = ""
    repeats: int = Field(default=3, ge=1, le=10)
    most_usd: Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)] = Decimal(1)


class CategoryItem(BaseModel):
    category: str
    name: str
    cases: int
    old: RangeItem | None
    new: RangeItem
    verdict: Verdict | None
    difference: RangeItem | None
    broken: list[str] = []


class ResultItem(BaseModel):
    whole: CategoryItem | None
    categories: list[CategoryItem]
    is_passed: bool | None
    says: str


class AnswerItem(BaseModel):
    """One answer to a test question. All of it is invented, so nothing is private."""

    side: Side
    case_id: str
    number: int
    category: str
    score: float
    question: str
    answer: str
    wrong: list[str]
    """The fixed checks that failed."""
    why: str
    """What the judge said."""


class TestItem(BaseModel):
    id: UUID
    kind: TestKind
    status: TestStatus
    problem: str
    assistant: str
    model: str
    repeats: int
    created_at: datetime
    finished_at: datetime | None
    answered: int
    usd: Usd
    result: ResultItem


class TestResponse(TestItem):
    old: str
    new: str
    answers: list[AnswerItem]


class JudgeItem(BaseModel):
    tested_at: datetime
    model: str
    answers: int
    close: float
    swapped: int
    spread: float
    is_trusted: bool


class DriftItem(BaseModel):
    """The last two whole tests side by side."""

    before: datetime
    after: datetime
    same_model: bool
    says: str
    is_passed: bool | None


class TestsResponse(BaseModel):
    items: list[TestItem]
    total: int
    judge: JudgeItem | None
    drift: DriftItem | None


class ExpectedResponse(BaseModel):
    usd: Usd
    questions: int
    instructions: str
    """The wording of now, as a start for a new one."""


class CaseItem(BaseModel):
    id: UUID
    question: str
    good: str
    changes: bool
    is_on: bool


class CasesResponse(BaseModel):
    cases: list[CaseItem]


class WriteCasesRequest(_Request):
    assistant: AssistantName
    count: int = Field(default=8, ge=1, le=20)


class ChangeCaseRequest(_Request):
    question: Annotated[Text, Field(min_length=3, max_length=4000)]
    good: Annotated[Text, Field(min_length=3, max_length=2000)]
    changes: bool
    is_on: bool


class Answered(BaseModel):
    ok: Literal[True] = True
