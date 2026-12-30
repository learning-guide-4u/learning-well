"""Settings from four sources: command line, environment, settings file and defaults."""

import json
import os
import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from difflib import get_close_matches
from enum import StrEnum
from pathlib import Path
from threading import RLock
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator

from app.core.errors import LumiError
from app.core.rules import DEFAULT_RULES, Rule, check_rules

VERSION = "1.0.0"
"""The version of Lumi. pyproject.toml reads it from here."""
ENV_PREFIX = "LUMI_"
HOME_VARIABLE = "LUMI_HOME"
TOKEN_VARIABLE = "LUMI_API_TOKEN"
MIN_TOKEN_LENGTH = 16

# These are used to build long-lived parts of the app, so a new value needs a restart.
RESTART_SETTINGS = frozenset({"api_port", "data_folder", "allowed_origins"})

# A new model is tried before it is used, so only the Models screen changes these.
MODEL_SETTINGS = frozenset({"default_model", "fallback_models"})
# A rule is tested before it is saved, so only the Rules screen changes them.
RULE_SETTINGS = frozenset({"rules"})
AUTOMATIC = "auto"

type Failure = Literal[
    "timeout",
    "network",
    "rate_limit",
    "provider_error",
    "bad_answer",
    "no_credit",
    "bad_key",
    "model_missing",
    "too_long",
    "rejected",
    "refused",
]

_COLOR = r"^#[0-9a-fA-F]{6}$"
_LOCAL_ORIGIN = re.compile(r"https?://(?:127\.0\.0\.1|localhost)(?::\d{1,5})?")


class Settings(BaseModel):
    """Every setting that is not a secret."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request_timeout_seconds: int = Field(default=30, ge=1, le=300)
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    api_port: int = Field(default=8000, ge=1024, le=65535)
    data_folder: Path
    trash_days: int = Field(default=30, ge=1, le=365)
    old_item_days: int = Field(default=365, ge=30, le=3650)
    activity_days: int = Field(default=90, ge=1, le=3650)
    max_parallel_jobs: int = Field(default=2, ge=1, le=16)
    paused_jobs: tuple[Literal["import", "briefing", "index"], ...] = ()
    """The kinds of jobs that do not start for now. The jobs screen changes this."""
    default_model: str = AUTOMATIC
    """Such as anthropic/claude-opus-5-6. With "auto", Lumi takes one for which there is a key."""
    fallback_models: tuple[str, ...] = (AUTOMATIC,)
    """Which models are asked, and in what order, if the default one fails. None: an empty list."""
    fallback_on: tuple[Failure, ...] = (
        "timeout",
        "network",
        "rate_limit",
        "provider_error",
        "bad_answer",
        "no_credit",
        "bad_key",
        "model_missing",
        "too_long",
        "rejected",
        "refused",
    )
    """The failures after which another model is asked."""
    model_tries: int = Field(default=2, ge=1, le=5)
    """How often one model is asked, if the failure can go away by itself."""
    model_wait_seconds: int = Field(default=1, ge=0, le=60)
    """The wait before the second try. It doubles with each further one."""
    model_timeout_seconds: int = Field(default=60, ge=5, le=600)
    """How long a model may be silent."""
    chat_memory_tokens: int = Field(default=20_000, ge=2_000, le=200_000)
    """When the messages of a chat are longer than this, the older ones are summed up."""
    monthly_budget_usd: int = Field(default=0, ge=0, le=100_000)
    """Shown beside the costs of the month. 0 means that there is none."""
    learn_from_chats: bool = True
    """Lumi looks for lasting facts about the user when a chat has been quiet for a while."""
    brand_name: str = Field(default="", max_length=60)
    """The brand rules are for presentations. The name stands on each slide."""
    brand_color: str = Field(default="#0b6e69", pattern=_COLOR)
    brand_accent: str = Field(default="#c2571a", pattern=_COLOR)
    brand_font: Literal["sans", "serif", "mono"] = "sans"
    brand_footer: str = Field(default="", max_length=120)
    brand_avoid: tuple[str, ...] = ()
    """Words that must not be on a slide."""
    brand_most_words: int = Field(default=60, ge=10, le=200)
    """The most words on one slide."""
    rules: tuple[Rule, ...] = DEFAULT_RULES
    """What each assistant may do. core/rules.py explains which one wins."""
    dry_run: bool = False
    """The assistants only show what they would do."""
    approval_minutes: int = Field(default=24 * 60, ge=1, le=30 * 24 * 60)
    """How long a question waits for the user. After that it counts as no."""
    hide_personal: bool = True
    """Replace names, addresses and numbers by labels before a model sees them."""
    share_crash_reports: bool = False
    """Send reports about errors inside Lumi. They hold no text of the user."""
    crash_report_address: str = Field(default="", max_length=300)
    """Where they go. Without an address nothing is sent, also if sharing is on."""
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")

    @field_validator("log_level", mode="before")
    @classmethod
    def ignore_case(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value

    @field_validator("allowed_origins", "paused_jobs", "brand_avoid", mode="before")
    @classmethod
    def split_text(cls, value: object) -> object:
        """Accept a comma-separated list, because the environment only holds text."""
        if not isinstance(value, str):
            return value
        return [part.strip() for part in value.split(",") if part.strip()]

    @field_validator("allowed_origins")
    @classmethod
    def require_local_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not all(_LOCAL_ORIGIN.fullmatch(origin) for origin in value):
            raise ValueError(
                "Use addresses on this computer without a slash at the end, "
                "such as http://127.0.0.1:5173"
            )
        return value

    @field_validator("crash_report_address")
    @classmethod
    def require_safe_address(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"https://[^\s/@]+(?:/\S*)?", value):
            raise ValueError("Use an address that begins with https://")
        return value

    @field_validator("rules")
    @classmethod
    def require_different_numbers(cls, value: tuple[Rule, ...]) -> tuple[Rule, ...]:
        check_rules(value)
        return value

    @field_validator("data_folder")
    @classmethod
    def require_full_path(cls, value: Path) -> Path:
        path = value.expanduser()
        if not path.is_absolute():
            raise ValueError("Enter a full path, such as D:\\LumiData")
        return path


class Source(StrEnum):
    """Where a value came from, from weakest to strongest."""

    DEFAULT = "default"
    FILE = "file"
    ENVIRONMENT = "environment"
    COMMAND_LINE = "command line"


# A saved change could never win over these, so it is refused.
LOCKED_SOURCES = (Source.ENVIRONMENT, Source.COMMAND_LINE)


@dataclass(frozen=True)
class Problem:
    setting: str
    message: str
    reason: str = ""
    """The message without the name and place, for showing beside the field."""


class SettingsError(LumiError):
    """One or more settings are wrong. Messages never include the wrong value."""

    def __init__(self, problems: list[Problem]) -> None:
        self.problems = problems
        super().__init__("\n".join(problem.message for problem in problems))


def lumi_home() -> Path:
    """Return the folder that holds the settings file and the .env file."""
    chosen = os.environ.get(HOME_VARIABLE)
    return Path(chosen).expanduser().absolute() if chosen else Path.home() / ".lumi"


def load_environment(home: Path) -> dict[str, str]:
    """Combine the .env file with the real environment, which wins."""
    from_file = dotenv_values(home / ".env", encoding="utf-8-sig", interpolate=False)
    combined = {name.upper(): value for name, value in from_file.items() if value}
    return combined | {name.upper(): value for name, value in os.environ.items() if value}


def load_api_token(environment: Mapping[str, str]) -> SecretStr:
    token = environment.get(TOKEN_VARIABLE, "")
    if not token:
        message = f"{TOKEN_VARIABLE} is missing. Run the setup command to create one."
        raise SettingsError([Problem("api_token", message)])
    if len(token) < MIN_TOKEN_LENGTH:
        message = f"{TOKEN_VARIABLE} is too short. Use at least {MIN_TOKEN_LENGTH} characters."
        raise SettingsError([Problem("api_token", message)])
    return SecretStr(token)


class SettingsStore:
    """Holds the current settings and follows changes to the settings file."""

    def __init__(
        self,
        home: Path,
        environment: Mapping[str, str],
        overrides: Mapping[str, str] | None = None,
    ) -> None:
        self.file = home / "settings.json"
        self.problem: str | None = None
        self.listeners: list[Callable[[Settings], None]] = []
        self._defaults = {"data_folder": home / "data"}
        self._environment = self._settings_from(environment)
        self._overrides = dict(overrides or {})
        self._lock = RLock()
        self._signature = self._read_signature()
        self._file_values = self._read_file()
        self._saved, self._sources = self._combine(self._file_values)
        self._current = self._saved

    @property
    def current(self) -> Settings:
        """The values the running app uses."""
        return self._current

    @property
    def saved(self) -> Settings:
        """The values the app will use after a restart."""
        return self._saved

    @property
    def sources(self) -> Mapping[str, Source]:
        return self._sources

    @property
    def waiting_for_restart(self) -> list[str]:
        return [
            name
            for name in sorted(RESTART_SETTINGS)
            if getattr(self._saved, name) != getattr(self._current, name)
        ]

    def reload_if_changed(self) -> bool:
        """Apply an edited settings file. A bad file changes nothing and sets `problem`."""
        with self._lock:
            try:
                signature = self._read_signature()
                if signature == self._signature:
                    return False
                if signature is None:
                    raise SettingsError([Problem("", f"{self.file} is missing.")])
                values = self._read_file()
                saved, sources = self._combine(values)
            except SettingsError as error:
                self._signature = signature
                self.problem = str(error)
                return False
            except OSError:
                return False  # Another program is writing the file. Try again next time.
            self._signature = signature
            self._apply(values, saved, sources)
            return True

    def update(
        self, changes: Mapping[str, Any], check: Callable[[Settings], None] | None = None
    ) -> None:
        """Check and save changes to the settings file, then apply them.

        `check` can refuse the new settings by raising an error before anything is saved.
        """
        with self._lock:
            locked = [
                Problem(name, f"{name} is fixed by the {self._sources[name]}. Change it there.")
                for name in changes
                if self._sources.get(name) in LOCKED_SOURCES
            ]
            if locked:
                raise SettingsError(locked)
            existing = self._read_file() if self.file.exists() else self._file_values
            values = {**existing, **changes}
            saved, sources = self._combine(values)
            if check:
                check(saved)
            self._write_file(values)
            self._signature = self._read_signature()
            self._apply(values, saved, sources)

    def reset(self, keep: Collection[str]) -> None:
        """Go back to the defaults, except for the settings in `keep`."""
        with self._lock:
            values = {name: value for name, value in self._file_values.items() if name in keep}
            saved, sources = self._combine(values)
            self._write_file(values)
            self._signature = self._read_signature()
            self._apply(values, saved, sources)

    def _apply(self, values: dict[str, Any], saved: Settings, sources: dict[str, Source]) -> None:
        unchanged = {name: getattr(self._current, name) for name in RESTART_SETTINGS}
        self._file_values = values
        self._saved = saved
        self._sources = sources
        self._current = saved.model_copy(update=unchanged)
        self.problem = None
        for listener in self.listeners:
            listener(self._current)

    def _combine(self, file_values: Mapping[str, Any]) -> tuple[Settings, dict[str, Source]]:
        layers: list[tuple[Source, Mapping[str, Any]]] = [
            (Source.DEFAULT, self._defaults),
            (Source.FILE, file_values),
            (Source.ENVIRONMENT, self._environment),
            (Source.COMMAND_LINE, self._overrides),
        ]
        values: dict[str, Any] = {}
        sources = dict.fromkeys(Settings.model_fields, Source.DEFAULT)
        problems: list[Problem] = []
        for source, layer in layers:
            for name, value in layer.items():
                if name in Settings.model_fields:
                    values[name] = value
                    sources[name] = source
                else:
                    problems.append(self._unknown(name, source))
        try:
            settings = Settings.model_validate(values)
        except ValidationError as error:
            for detail in error.errors(include_url=False, include_input=False):
                name = str(detail["loc"][0])
                reason = detail["msg"].removeprefix("Value error, ")
                where = self._describe(name, sources[name])
                problems.append(Problem(name, f"{where}: {reason}.", f"{reason}."))
        if problems:
            raise SettingsError(problems)
        return settings, sources

    def _unknown(self, name: str, source: Source) -> Problem:
        where = self._describe(name, source)
        if source is Source.FILE and name.lower() in ("api_token", "lumi_api_token"):
            return Problem(name, f"{where}: Secrets belong in the .env file, not here.")
        known = [*Settings.model_fields]
        if source is Source.ENVIRONMENT:
            known.append("api_token")
        matches = get_close_matches(name, known, n=1)
        if not matches:
            return Problem(name, f"{where}: There is no setting with this name.")
        match = matches[0]
        if source is Source.ENVIRONMENT:
            match = f"{ENV_PREFIX}{match.upper()}"
        return Problem(name, f"{where}: Unknown setting. Did you mean {match}?")

    def _describe(self, name: str, source: Source) -> str:
        if source is Source.ENVIRONMENT:
            return f"{ENV_PREFIX}{name.upper()} (environment or .env file)"
        if source is Source.FILE:
            return f"{name} ({self.file})"
        return f"{name} ({source})"

    @staticmethod
    def _settings_from(environment: Mapping[str, str]) -> dict[str, str]:
        return {
            name.removeprefix(ENV_PREFIX).lower(): value
            for name, value in environment.items()
            if name.startswith(ENV_PREFIX) and name not in (HOME_VARIABLE, TOKEN_VARIABLE)
        }

    def _read_signature(self) -> tuple[int, int] | None:
        try:
            info = self.file.stat()
        except FileNotFoundError:
            return None
        return info.st_mtime_ns, info.st_size

    def _read_file(self) -> dict[str, Any]:
        try:
            content = json.loads(self.file.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        except json.JSONDecodeError as error:
            message = f"{self.file}: Not valid JSON at line {error.lineno}."
            raise SettingsError([Problem("", message)]) from error
        except UnicodeDecodeError as error:
            message = f"{self.file}: Save the file with UTF-8 encoding."
            raise SettingsError([Problem("", message)]) from error
        if not isinstance(content, dict):
            message = f"{self.file}: The file must contain one JSON object."
            raise SettingsError([Problem("", message)])
        return content

    def _write_file(self, values: Mapping[str, Any]) -> None:
        temporary = self.file.with_suffix(".tmp")
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
            temporary.replace(self.file)
        except OSError as error:
            message = f"{self.file}: The file could not be saved ({error.strerror})."
            raise SettingsError([Problem("", message)]) from error
