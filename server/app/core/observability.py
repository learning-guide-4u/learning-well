"""Records what Lumi does: one file per run, one JSON entry per line.

A run is one piece of work with one trigger, such as a start-up or a request. It can contain
steps, and every step carries the id of its run.

    with recorder.run("import notes") as run:
        with recorder.step("read file") as step:
            step.add(bytes=1200)

Never record what the user wrote. Record its size instead.
"""

import json
import logging
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any
from uuid import UUID, uuid7

from app.core.errors import LumiError
from app.core.redaction import Redactor

FOLDER_NAME = "activity"
MAX_TEXT_LENGTH = 200

logger = logging.getLogger(__name__)

type Detail = str | int | float | bool


@dataclass
class Step:
    """One piece of work that is under way."""

    id: UUID
    run_id: UUID
    parent_id: UUID | None
    name: str
    details: dict[str, Detail]
    cost_usd: Decimal | None = None

    def add(self, **details: Detail) -> None:
        self.details.update(details)

    def add_cost(self, usd: Decimal) -> None:
        self.cost_usd = (self.cost_usd or Decimal(0)) + usd


@dataclass
class StepRecord:
    """One step as read back from disk."""

    id: str
    parent_id: str | None
    name: str
    started_at: datetime
    status: str = "unfinished"
    duration_ms: float | None = None
    cost_usd: Decimal | None = None
    error: str | None = None
    details: dict[str, Detail] = field(default_factory=dict)


_current_step: ContextVar[Step | None] = ContextVar("current_step", default=None)


def current_run_id() -> str | None:
    step = _current_step.get()
    return str(step.run_id) if step else None


class Recorder:
    """The single place through which all activity is recorded."""

    def __init__(self) -> None:
        self._folder: Path | None = None
        self._redactor = Redactor()
        self._lock = Lock()

    def configure(self, data_folder: Path, redactor: Redactor) -> None:
        """Choose where to record. Until then, nothing is stored."""
        self._folder = data_folder / FOLDER_NAME
        self._folder.mkdir(exist_ok=True)
        self._redactor = redactor

    @contextmanager
    def run(self, name: str, /, **details: Detail) -> Iterator[Step]:
        """Record a new run."""
        with self._track(name, None, details) as step:
            yield step

    @contextmanager
    def step(self, name: str, /, **details: Detail) -> Iterator[Step]:
        """Record a step of the current run, or a new run if there is none."""
        with self._track(name, _current_step.get(), details) as step:
            yield step

    @contextmanager
    def _track(self, name: str, parent: Step | None, details: dict[str, Detail]) -> Iterator[Step]:
        step_id = uuid7()
        step = Step(
            id=step_id,
            run_id=parent.run_id if parent else step_id,
            parent_id=parent.id if parent else None,
            name=name,
            details=details,
        )
        status = "ok"
        error_text: str | None = None
        self._write(step, {"event": "started", "name": name})
        token = _current_step.set(step)
        started = perf_counter()
        try:
            yield step
        except BaseException as error:
            status = "error" if isinstance(error, Exception) else "cancelled"
            error_text = type(error).__name__
            if isinstance(error, LumiError):
                error_text = f"{error_text}: {error}"
            raise
        finally:
            duration = round((perf_counter() - started) * 1000, 1)
            _current_step.reset(token)
            self._write(
                step,
                {
                    "event": "finished",
                    "name": name,
                    "status": status,
                    "duration_ms": duration,
                    "cost_usd": None if step.cost_usd is None else str(step.cost_usd),
                    "error": None if error_text is None else self._safe(error_text),
                    "details": {
                        key: self._safe(value) if isinstance(value, str) else value
                        for key, value in step.details.items()
                    },
                },
            )

    def _safe(self, text: str) -> str:
        return self._redactor.redact(text)[:MAX_TEXT_LENGTH]

    def _write(self, step: Step, content: dict[str, Any]) -> None:
        """Add one line to the run's file. A failure here never stops the real work."""
        if self._folder is None:
            return
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "run_id": str(step.run_id),
            "step_id": str(step.id),
            "parent_id": str(step.parent_id) if step.parent_id else None,
            **content,
        }
        try:
            line = json.dumps(entry, allow_nan=False) + "\n"
            path = _run_file(self._folder, step.run_id)
            with self._lock:
                path.parent.mkdir(exist_ok=True)
                with path.open("a", encoding="utf-8", newline="\n") as file:
                    file.write(line)
        except OSError, TypeError, ValueError:
            logger.warning("Activity could not be recorded for run %s", step.run_id, exc_info=True)


recorder = Recorder()


def _run_file(folder: Path, run_id: UUID) -> Path:
    """The id contains the time the run started, so it also tells us the day."""
    day = datetime.fromtimestamp(run_id.time / 1000, UTC).date().isoformat()
    return folder / day / f"{run_id}.jsonl"


def remove_old_activity(data_folder: Path, before: datetime) -> int:
    """Delete the folders of the days before a time. Return how many."""
    first_kept = before.astimezone(UTC).date().isoformat()
    folders = (data_folder / FOLDER_NAME).glob("????-??-??")
    old = [folder for folder in folders if folder.name < first_kept]
    for folder in old:
        shutil.rmtree(folder)
    return len(old)


def latest_runs(data_folder: Path, limit: int) -> list[str]:
    """Return the ids of the newest runs, newest first."""
    ids: list[str] = []
    for day in sorted((data_folder / FOLDER_NAME).glob("????-??-??"), reverse=True):
        ids.extend(sorted((file.stem for file in day.glob("*.jsonl")), reverse=True))
        if len(ids) >= limit:
            break
    return ids[:limit]


def read_run(data_folder: Path, run_id: str) -> list[StepRecord]:
    """Return the steps of a run in the order they started. The first is the run itself."""
    try:
        identifier = UUID(run_id)
        if identifier.version != 7:
            raise ValueError
        text = _run_file(data_folder / FOLDER_NAME, identifier).read_text(
            encoding="utf-8", errors="replace"
        )
    except (ValueError, OverflowError, OSError) as error:
        raise LumiError("There is no run with this id.") from error
    steps: dict[str, StepRecord] = {}
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            if entry["event"] == "started":
                steps[entry["step_id"]] = StepRecord(
                    id=entry["step_id"],
                    parent_id=entry["parent_id"],
                    name=entry["name"],
                    started_at=datetime.fromisoformat(entry["time"]),
                )
            else:
                step = steps[entry["step_id"]]
                step.duration_ms = entry["duration_ms"]
                step.cost_usd = Decimal(entry["cost_usd"]) if entry["cost_usd"] else None
                step.error = entry["error"]
                step.details = entry["details"]
                step.status = entry["status"]
        except ValueError, KeyError, TypeError, ArithmeticError:
            continue  # A crash can leave a damaged line. The rest is still useful.
    if not steps:
        raise LumiError("The record of this run is damaged.")
    return list(steps.values())


def total_cost(steps: list[StepRecord]) -> Decimal:
    return sum((step.cost_usd for step in steps if step.cost_usd), Decimal(0))
