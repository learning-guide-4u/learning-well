"""Request and response shapes for own assistants, plug-ins, tool servers and corrections."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.records import Assistant, OwnAssistant, Text
from app.repositories.workflows import ToolMode


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolItem(BaseModel):
    name: str
    about: str
    is_reading: bool
    """It only looks something up, as its maker says."""
    fields: dict[str, str]
    """What it wants to know, with a few words about each."""
    needed: list[str]


class ToolSetItem(BaseModel):
    id: str
    kind: Literal["plugin", "server"]
    title: str
    about: str
    where: str
    """The folder of a plug-in, or the command that starts a server."""
    mode: ToolMode
    is_on: bool
    standing: Literal["ask", "read", "free", "blocked", "off"]
    """How it may be used now, together with the rules."""
    why: str
    tools: list[ToolItem]
    had_orders: bool
    """A description tried to give orders to the assistants. Lumi has cut that out."""
    needs_look: bool
    """It has changed since the user looked at it."""


class CorrectionItem(BaseModel):
    id: UUID
    words: str
    wrong: str
    assistant: str
    created_at: datetime


class ExtensionsResponse(BaseModel):
    names: dict[str, str]
    """All assistants that can be asked now."""
    assistants: list[OwnAssistant]
    tools: list[ToolSetItem]
    corrections: list[CorrectionItem]


class PluginRequest(_Request):
    folder: Annotated[Text, Field(min_length=1, max_length=500)]


class ServerRequest(_Request):
    title: Annotated[Text, Field(min_length=1, max_length=60)]
    command: Annotated[Text, Field(min_length=1, max_length=1000)]


class ToolChange(_Request):
    is_on: bool | None = None
    mode: ToolMode | None = None


class RouteRequest(_Request):
    text: Annotated[Text, Field(min_length=1, max_length=10_000)]


class RouteItem(BaseModel):
    assistant: Assistant
    part: str
    why: str


class RouteResponse(BaseModel):
    routes: list[RouteItem]
    missing: str


class OutsideRequest(_Request):
    values: dict[str, Annotated[Text, Field(max_length=500)]] = Field(
        default_factory=dict, max_length=10
    )


class OutsideResponse(BaseModel):
    text: str
    is_wrong: bool = False
