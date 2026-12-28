"""Response shapes for the scripts that are told about changes."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class HookItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    changes: list[str]
    """What the script hears about, such as "task.completed"."""
    command: list[str]


class HooksResponse(BaseModel):
    hooks: list[HookItem]


class HookMessageItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    """The script gets it too. It stays the same if the message is sent again."""
    hook: str
    change: str
    status: Literal["waiting", "done", "failed"]
    tries: int
    created_at: datetime
    finished_at: datetime | None
    answer: str
    """What the script wrote, or why it could not be told."""
    content: dict[str, Any]
    """Exactly what the script gets."""


class HookMessagesResponse(BaseModel):
    messages: list[HookMessageItem]
    total: int
