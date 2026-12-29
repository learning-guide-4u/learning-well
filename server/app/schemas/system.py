"""Request and response shapes for status and settings."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.settings import Source

type SettingValue = int | str | list[str]


class StatusResponse(BaseModel):
    version: str
    llm_key_present: bool
    llm_key_problem: str
    """What to do before the key can be used, in words for the user. Never the key itself."""
    settings_problem: str | None
    waiting_for_restart: list[str]


class SettingItem(BaseModel):
    name: str
    value: SettingValue
    source: Source
    applies: Literal["now", "after_restart"]
    locked: bool
    """True if the command line or the environment fixes the value."""
    waiting_for_restart: bool


class SettingsResponse(BaseModel):
    settings: list[SettingItem]


class SettingsChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: dict[str, SettingValue]
