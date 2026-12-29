"""Request and response shapes for the language models and what they cost."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.repositories.usage import Purpose, Result

type Dollars = Annotated[Decimal, Field(ge=0, le=100_000, decimal_places=6)]
type Usd = Annotated[Decimal, PlainSerializer(lambda usd: f"{usd:f}", return_type=str)]
"""An exact amount as text, such as 0.004215. As a number, a program could round it."""
ModelId = Annotated[str, Field(max_length=200, pattern=r"^[a-z]+/\S+$")]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderItem(BaseModel):
    id: str
    name: str
    has_key: bool
    key_name: str
    """The name of the line in .env. The key itself never leaves the backend."""
    offers: list[OfferedModel] | None
    """What the provider says it has, or null if it was not asked yet."""
    problem: str
    """Why the provider could not say it."""


class OfferedModel(BaseModel):
    id: str
    input_usd: Usd | None = None
    output_usd: Usd | None = None
    context: int | None = None


class ModelItem(BaseModel):
    id: str
    name: str
    provider: str
    input_usd: Usd
    """For a million tokens, like the other two."""
    output_usd: Usd
    cached_usd: Usd | None
    long_from: int | None
    """From this many tokens on, the model costs more: long_input_usd and long_output_usd."""
    long_input_usd: Usd | None
    long_output_usd: Usd | None
    context: int
    is_on: bool
    is_own: bool
    problem: str
    """Why it cannot be used now, or empty."""
    place: int | None
    """0 is the default, 1 the first fallback and so on. Null: it is not asked by itself."""


class ModelsResponse(BaseModel):
    providers: list[ProviderItem]
    models: list[ModelItem]
    default_is_automatic: bool
    fallbacks_are_automatic: bool
    prices_checked: str
    """The day on which the prices that come with Lumi were compared with the price pages."""


class ModelRequest(_Request):
    id: ModelId
    input_usd: Dollars
    output_usd: Dollars
    cached_usd: Dollars | None = None
    context: int = Field(default=128_000, ge=1_000, le=100_000_000)
    is_on: bool = True


class ChoiceRequest(_Request):
    default: ModelId | Literal["auto"] | None = None
    """Leave out what should stay."""
    fallbacks: list[ModelId | Literal["auto"]] | None = Field(default=None, max_length=20)
    confirmed: bool = False
    """The user has seen the warnings and wants it anyway."""


class CheckItem(BaseModel):
    name: str
    is_ok: bool
    detail: str


class ChoiceResponse(BaseModel):
    changed: bool
    model: str
    """The model that the checks and warnings are about."""
    checks: list[CheckItem]
    warnings: list[str]
    """If there are any, nothing was changed. Send the same again with `confirmed`."""


class CallItem(BaseModel):
    id: UUID
    model: str
    purpose: Purpose
    result: Result
    detail: str
    """What went wrong, in words."""
    started_at: datetime
    ms: int
    messages: int
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    is_estimate: bool
    usd: Usd


class SpentItem(BaseModel):
    chat_id: UUID | None
    title: str
    assistant: str
    started_at: datetime
    model: str
    is_fallback: bool
    """Another model had failed before."""
    usd: Usd
    calls: list[CallItem]


class TotalItem(BaseModel):
    usd: Usd
    replies: int
    calls: int
    failed_calls: int
    failed_usd: Usd


class DayItem(BaseModel):
    day: str
    usd: Usd
    replies: int


class GroupItem(BaseModel):
    name: str
    instructions: str
    """A code for the wording of the instructions, so that two versions can be compared."""
    usd: Usd
    calls: int
    failed_calls: int
    input_tokens: int
    output_tokens: int


class UsageResponse(BaseModel):
    today: TotalItem
    week: TotalItem
    month: TotalItem
    all: TotalItem
    monthly_budget_usd: int
    days: list[DayItem]
    """The last 7 days, the oldest first."""
    by_model: list[GroupItem]
    """In this month, like by_assistant."""
    by_assistant: list[GroupItem]


class SpentResponse(BaseModel):
    items: list[SpentItem]
    total: int


class CallTextResponse(BaseModel):
    sent: list[dict[str, Any]]
    tools: list[str]
    received: dict[str, Any] | None


class CompareRequest(_Request):
    question: str = Field(min_length=1, max_length=20_000)
    models: list[ModelId] = Field(min_length=2, max_length=2)


class CompareItem(BaseModel):
    model: str
    text: str
    problem: str
    ms: int
    tokens: int
    usd: Usd
