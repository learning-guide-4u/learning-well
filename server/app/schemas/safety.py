"""What the screens for approvals, rules, the log and privacy send and get."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.rules import Decision, Deed, Rule, RuleAction
from app.repositories.safety import Status


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OverviewResponse(BaseModel):
    waiting: int
    alerts: int
    dry_run: bool
    names: dict[str, str]
    """What each assistant is called."""


class OperationItem(_Item):
    id: UUID
    who: str
    title: str
    detail: str
    lines: list[str]
    deed: str
    asked: str
    chat_id: UUID | None
    rule: str
    why: str
    risk: Literal["low", "medium", "high"]
    status: Status
    problem: str
    record_id: UUID | None
    can_undo: bool
    created_at: datetime
    expires_at: datetime | None
    decided_at: datetime | None


class OperationsResponse(BaseModel):
    items: list[OperationItem]


class DecideRequest(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=200)
    decision: Literal["approve", "deny"]


class ChangeItem(BaseModel):
    name: str
    before: str
    after: str


class PreviewResponse(BaseModel):
    changes: list[ChangeItem]
    problem: str


class RuleItem(BaseModel):
    """A rule as it is saved, with its name in the log."""

    model_config = ConfigDict(from_attributes=True)

    number: int
    name: str
    who: str
    action: RuleAction
    where: str
    usd: Decimal | None
    decision: Decision


class RulesResponse(BaseModel):
    rules: list[RuleItem]
    who: dict[str, str]
    areas: dict[str, str]
    folders: list[str]
    next_number: int
    """For a new rule. The number of a removed rule is not used again, or the log would mislead."""
    changed_at: datetime | None
    locked: bool
    """The rules are fixed by the environment, so they cannot be changed here."""


class RulesRequest(BaseModel):
    rules: list[Rule] = Field(max_length=200)


class PlaceRequest(BaseModel):
    where: str = Field(max_length=500)


class PlaceResponse(BaseModel):
    problem: str


class TestRequest(BaseModel):
    """A sample action, to see what the rules would say. The rules need not be saved yet."""

    rules: list[Rule] | None = Field(default=None, max_length=200)
    who: str
    action: Deed
    place: str = Field(default="*", max_length=500)


class TestResponse(BaseModel):
    decision: Literal["allow", "ask", "block"]
    rule: str
    why: str


class LogQuery(BaseModel):
    q: str = Field(default="", max_length=200)
    who: str = ""
    decision: list[str] = Field(default=[], max_length=10)
    since: datetime | None = None
    until: datetime | None = None
    before: int | None = Field(default=None, ge=1)
    limit: int = Field(default=100, ge=1, le=200)


class LogItem(_Item):
    number: int
    at: datetime
    who: str
    deed: str
    decision: str
    rule: str
    what: str
    place: str
    why: str
    is_removed: bool


class LogResponse(BaseModel):
    items: list[LogItem]
    total: int


class CheckResponse(_Item):
    is_whole: bool
    checked: int
    problem: str
    number: int | None
    seal: str
    removed: int


class SentItem(BaseModel):
    """One call to a model: what it saw, and what is behind the labels."""

    id: UUID
    at: datetime
    assistant: str
    model: str
    chat_id: UUID | None
    text: str
    hidden: int


class SentResponse(BaseModel):
    items: list[SentItem]
    total: int
    is_on: bool
    may_show: Literal["allow", "ask", "block"]
    """What the rules say about showing the hidden details to the user."""
    why: str


class HiddenItem(BaseModel):
    label: str
    kind: str
    value: str


class RevealResponse(BaseModel):
    text: str
    details: list[HiddenItem]


class AlertItem(_Item):
    id: str
    kind: str
    title: str
    detail: str
    created_at: datetime
    seen_at: datetime | None


class AccessItem(BaseModel):
    day: date
    who: str
    files: int
    blocked: int


class AlertsResponse(BaseModel):
    items: list[AlertItem]
    files: list[AccessItem]


class CountsResponse(BaseModel):
    counts: dict[str, int]
    word: str


class EraseRequest(BaseModel):
    word: Annotated[str, Field(max_length=20)]


class EraseResponse(_Item):
    files: int
    samples: int
    searched: int
    left: list[str]
