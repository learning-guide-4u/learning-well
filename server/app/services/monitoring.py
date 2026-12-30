"""What Lumi can tell about itself: what a run did, what the month will cost, and how it is.

Nothing here shows what the user wrote. A run is described by numbers and by names from Lumi's own
code. Everything else in it is only counted.
"""

import asyncio
import shutil
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from random import sample
from statistics import median
from time import monotonic
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.crashes import STOPPED, CrashReports, read_state
from app.core.database import DATABASE_NAME, last_backup, made_at
from app.core.errors import LumiError
from app.core.numbers import Range, forecast
from app.core.observability import (
    FOLDER_NAME,
    StepRecord,
    read_run,
    total_cost,
)
from app.core.records import Message
from app.core.settings import SettingsStore
from app.repositories.records import NotFoundError, RecordStore
from app.repositories.runs import RunStore
from app.repositories.usage import ModelCall, UsageStore
from app.repositories.work import WorkStore
from app.services.gateway import REASONS, as_dollars

SAFE_WORDS = frozenset({"action", "model", "purpose", "kind", "method"})
"""The details of a step whose words come from Lumi's own code."""
QUARTER = 90
MOST_DAYS = 28
"""Older days say little about how the user works now."""
SPEED_SAMPLE = 150
SPEED_AGE = 3600.0
"""Reading so many files takes seconds, so the result is used for an hour."""
LEAST_ANSWERS = 5
SLOWER = 1.5
"""Requests that take this much longer than in the week before are worth a word."""
NEEDED_SPACE = 1_000_000_000
OLD_BACKUP = timedelta(days=2)
OLD_EXPORT = timedelta(days=30)

type State = Literal["good", "note", "problem"]


@dataclass(frozen=True)
class FoundStep:
    name: str
    details: dict[str, str]
    status: str
    ms: int | None
    usd: Decimal | None
    depth: int = 0


@dataclass(frozen=True)
class FoundRun:
    id: str
    what: str
    started_at: datetime
    status: str
    ms: int | None
    usd: Decimal
    steps: list[FoundStep]
    hidden: int
    """How many texts are left out because they can be private."""


@dataclass(frozen=True)
class RecentRun:
    id: str
    what: str
    assistant: str
    started_at: datetime
    ms: int
    usd: Decimal
    calls: int
    is_failed: bool


@dataclass(frozen=True)
class DayCost:
    day: date
    usd: float


@dataclass(frozen=True)
class DayRange:
    day: date
    sum: Range
    """What the month will have cost at the end of this day."""


@dataclass(frozen=True)
class CostReport:
    days: list[DayCost]
    """This month until today."""
    so_far: float
    based_on: int
    """How many whole days the forecast uses."""
    end: Range | None
    """Nothing, if there is too little data."""
    totals: list[float]
    """What the month may cost: 101 equally likely values. The slider counts in them."""
    course: list[DayRange]
    quarter: Range | None
    budget: int


@dataclass(frozen=True)
class HealthItem:
    key: str
    name: str
    state: State
    says: str


class Monitoring:
    def __init__(
        self,
        records: RecordStore,
        usage: UsageStore,
        runs: RunStore,
        work: WorkStore,
        settings: SettingsStore,
        crashes: CrashReports,
    ) -> None:
        self._records, self._usage, self._runs = records, usage, runs
        self._work, self._settings, self.crashes = work, settings, crashes
        self._speed: tuple[float, HealthItem] | None = None

    # Finding a run

    async def find(self, run_id: str) -> FoundRun:
        """Look up anything that has an id: a request, a job, a reply, or a run of an assistant."""
        text = run_id.strip()
        try:
            identifier = UUID(text)
        except ValueError:
            raise LumiError(
                "This is not a full id. It has 36 characters. Copy it from the list below."
            ) from None
        folder = self._settings.current.data_folder
        with suppress(LumiError):
            return _from_activity(
                str(identifier), await asyncio.to_thread(read_run, folder, str(identifier))
            )
        if found := await self._from_runs(identifier):
            return found
        calls = (await self._usage.for_replies([identifier])).get(identifier)
        if calls := calls or await self._usage.of_request(identifier):
            return await self._from_calls(identifier, calls)
        raise NotFoundError(
            "Lumi knows no run with this id. Perhaps it is older than the time for which "
            f"activity is kept ({self._settings.current.activity_days} days)."
        )

    async def _from_runs(self, run_id: UUID) -> FoundRun | None:
        try:
            run = await self._runs.run(run_id)
        except NotFoundError:
            return None
        steps = await self._runs.steps(run_id)
        is_workflow = run.kind == "workflow"  # The user has named its steps.
        shown = [
            FoundStep(
                f"Step {number}" if is_workflow else step.title,
                {"model": step.model} if step.model else {},
                step.status,
                step.ms,
                as_dollars(step.cost),
            )
            for number, step in enumerate(steps, 1)
        ]
        ends = run.finished_at
        ms = round((ends - run.created_at).total_seconds() * 1000) if ends else None
        names = {"meeting": "Meeting notes", "slides": "Presentation", "email": "Email draft"}
        return FoundRun(
            str(run.id), names.get(run.kind, "Workflow"), run.created_at, run.status, ms,
            as_dollars(sum(step.cost for step in steps)), shown,
            2 + sum(step.output is not None for step in steps),
        )  # fmt: skip

    async def _from_calls(self, run_id: UUID, calls: Sequence[ModelCall]) -> FoundRun:
        steps = [
            FoundStep(
                "Ask the model",
                {
                    "model": call.model,
                    "assistant": _assistant(call.assistant),
                    "tokens": f"{call.input_tokens:,} read, {call.output_tokens:,} written",
                },
                "ok" if call.result == "ok" else REASONS.get(call.result, call.result),
                call.ms,
                as_dollars(call.cost),
            )
            for call in calls
        ]
        hidden = 2 * len(calls)
        with suppress(NotFoundError):
            reply = await self._records.get(run_id)
            if isinstance(reply, Message):
                for action in reply.actions:
                    kind = action.record_kind or "source"
                    done = "Use a source" if action.done.startswith("Source") else action.done
                    steps.append(FoundStep(done, {"kind": kind}, "ok", None, None))
                    hidden += 1
        ends = max(call.started_at + timedelta(milliseconds=call.ms) for call in calls)
        begins, last = min(call.started_at for call in calls), calls[-1]
        return FoundRun(
            str(run_id), WHAT.get(last.purpose, last.purpose), begins, last.result,
            round((ends - begins).total_seconds() * 1000),
            as_dollars(sum(call.cost for call in calls)), steps, hidden,
        )  # fmt: skip

    async def recent(self, offset: int, limit: int) -> tuple[list[RecentRun], int]:
        """List what the assistants did, the newest first. Quality tests have their own list."""
        spent, total = await self._usage.spent(offset, limit, ("test", "judge"))
        found = []
        for item in spent:
            last = item.calls[-1]
            found.append(
                RecentRun(
                    str(last.reply_id or last.request_id),
                    WHAT.get(last.purpose, last.purpose),
                    _assistant(last.assistant),
                    item.calls[0].started_at,
                    sum(call.ms for call in item.calls),
                    as_dollars(sum(call.cost for call in item.calls)),
                    len(item.calls),
                    last.result not in ("ok", "stopped"),
                )
            )
        return found, total

    # Costs

    async def costs(self, zone: str) -> CostReport:
        """What was spent this month, and where it is going."""
        now = datetime.now(UTC).astimezone(ZoneInfo(zone))
        today, first = now.date(), now.date().replace(day=1)
        begin = min(first, today - timedelta(days=MOST_DAYS))
        daily = await self._usage.daily(
            datetime(begin.year, begin.month, begin.day, tzinfo=ZoneInfo(zone)), zone
        )
        by_day = {date.fromisoformat(day): float(as_dollars(cost)) for day, cost in daily.items()}
        month = [DayCost(d, by_day.get(d, 0.0)) for d in _days(first, today)]
        so_far = sum(item.usd for item in month)
        # Days before the first use say nothing. Days without use after it do count.
        used = min(by_day, default=today)
        start = max(used, today - timedelta(days=MOST_DAYS))
        past = [by_day.get(day, 0.0) for day in _days(start, today - timedelta(days=1))]
        after = (first + timedelta(days=32)).replace(day=1)
        coming = _days(today, after - timedelta(days=1))
        spent_today = by_day.get(today, 0.0)
        end = forecast(past, so_far, spent_today, len(coming))
        quarter = forecast(past, 0, 0, QUARTER)
        return CostReport(
            month, so_far, len(past),
            end.end if end else None,
            [*end.totals] if end else [],
            [DayRange(d, r) for d, r in zip(coming, end.course, strict=True)] if end else [],
            quarter.end if quarter else None,
            self._settings.current.monthly_budget_usd,
        )  # fmt: skip

    # Health

    async def health(self) -> list[HealthItem]:
        """Say in plain words how Lumi is. The most urgent comes first."""
        if self._speed is None or monotonic() - self._speed[0] > SPEED_AGE:
            self._speed = monotonic(), await asyncio.to_thread(self._look_at_speed)
        found = [
            *await asyncio.to_thread(self._look_at_files),
            await self._look_at_models(),
            await self._look_at_jobs(),
            self._speed[1],
        ]
        order: dict[State, int] = {"problem": 0, "note": 1, "good": 2}
        return sorted(found, key=lambda item: order[item.state])

    def _look_at_files(self) -> list[HealthItem]:
        folder, now = self._settings.current.data_folder, datetime.now(UTC)
        state, found = read_state(folder), []
        copy = last_backup(folder)
        if state.get("damage"):
            says: tuple[State, str] = (
                "problem",
                "The database is damaged. Stop Lumi, and run: python -m app repair",
            )
        elif copy is None:
            says = "note", "There is no copy yet. Lumi makes one each day."
        elif now - made_at(copy) > OLD_BACKUP:
            says = "problem", f"The last copy was made {_ago(now - made_at(copy))}. See the log."
        else:
            says = (
                "good",
                f"The last copy was made {_ago(now - made_at(copy))}. It was checked.",
            )
        found.append(HealthItem("backup", "Daily copy", *says))
        export = _time(state.get("last_export"))
        if export and now - export < OLD_EXPORT:
            says = "good", f"You took an export {_ago(now - export)}. Keep it on another disk."
        else:
            says = (
                "note",
                "If this disk fails, everything is gone. Take an export on the Privacy screen, "
                "and keep it on another disk.",
            )
        found.append(HealthItem("export", "Copy on another disk", *says))
        stop = _time(state.get("recovered_at"))
        if stop and now - stop < timedelta(days=7):
            says = (
                "good",
                (
                    f"Lumi ended suddenly, as in a power cut. {_ago(now - stop).capitalize()} "
                    f"it was back within {state.get('recovery_seconds', '?')} s. The data is whole."
                ),
            )
        else:
            says = "good", "Lumi did not end suddenly in the last week."
        found.append(HealthItem("recovery", "Recovery", *says))
        errors = [
            item for item in self.crashes.all()
            if item.error != STOPPED and now - _need(item.last_at) < timedelta(days=7)
        ]  # fmt: skip
        if errors:
            count = sum(item.count for item in errors)
            says = "note", f"{_many(count, 'error')} inside Lumi in the last week. See the reports."
        else:
            says = "good", "No errors inside Lumi in the last week."
        found.append(HealthItem("errors", "Errors", *says))
        free = shutil.disk_usage(folder).free
        size = (folder / DATABASE_NAME).stat().st_size
        says = "good", f"{free / 1e9:,.0f} GB are free. Lumi's database has {size / 1e6:,.1f} MB."
        if free < NEEDED_SPACE:
            says = "problem", f"Only {free / 1e6:,.0f} MB are free on the disk. Make some room."
        found.append(HealthItem("space", "Space on the disk", *says))
        return found

    async def _look_at_models(self) -> HealthItem:
        name = "Language models"
        calls = await self._usage.since(datetime.now(UTC) - timedelta(days=1))
        if not calls:
            return HealthItem("models", name, "good", "No model was asked in the last 24 hours.")
        failed = [c for c in calls if c.result not in ("ok", "stopped")]
        if not failed:
            waits = median(call.ms for call in calls) / 1000
            says = f"All {len(calls)} calls of the last 24 hours worked, usually in {waits:.1f} s."
            return HealthItem("models", name, "good", says)
        reasons = [REASONS.get(call.result, call.result) for call in failed]
        main = max(set(reasons), key=reasons.count)
        is_last = calls[-1].result not in ("ok", "stopped")
        says = f"{len(failed)} of {len(calls)} calls failed in the last 24 hours: {main}."
        return HealthItem("models", name, "problem" if is_last else "note", says)

    async def _look_at_jobs(self) -> HealthItem:
        failed = await self._work.count_failed(datetime.now(UTC) - timedelta(days=7))
        if failed:
            says = f"{_many(failed, 'job')} failed in the last week. See the Jobs screen."
            return HealthItem("jobs", "Background jobs", "note", says)
        return HealthItem("jobs", "Background jobs", "good", "No job failed in the last week.")

    def _look_at_speed(self) -> HealthItem:
        """Compare each kind of request with itself in the week before."""
        folder, today = self._settings.current.data_folder, datetime.now(UTC).date()
        new = _request_times(folder, _days(today - timedelta(days=1), today))
        old = _request_times(folder, _days(today - timedelta(days=8), today - timedelta(days=2)))
        both = [k for k in new if len(new[k]) >= LEAST_ANSWERS and len(old.get(k, [])) >= 5]
        if not both:
            says = "There is not enough activity yet to compare with last week."
            return HealthItem("speed", "Speed", "good", says)
        change = median(median(new[key]) / max(median(old[key]), 0.1) for key in both)
        usual = median(ms for key in both for ms in new[key])
        if change >= SLOWER and usual >= 50:
            says = f"Lumi takes {change:.1f} times as long as last week. A restart may help."
            return HealthItem("speed", "Speed", "note", says)
        says = f"Lumi answers its own screens in {usual:.0f} ms, much the same as last week."
        return HealthItem("speed", "Speed", "good", says)


WHAT = {
    "reply": "Answer in a chat",
    "shorten": "Sum up a long chat",
    "check": "Try out a model",
    "compare": "Compare two models",
    "documents": "Answer from documents",
    "meeting": "Meeting notes",
    "slides": "Presentation",
    "email": "Email draft",
    "learn": "Learn from a chat",
    "route": "Choose an assistant",
    "workflow": "Step of a workflow",
    "test": "Quality test",
    "judge": "Judge an answer",
}
"""What a model was asked for, in plain words."""


def _from_activity(run_id: str, steps: list[StepRecord]) -> FoundRun:
    depth: dict[str, int] = {}
    shown, hidden = [], 0
    for step in steps:
        depth[step.id] = depth.get(step.parent_id or "", -1) + 1
        details = {}
        for name, value in step.details.items():
            if name in SAFE_WORDS or not isinstance(value, str):
                details[name.replace("_", " ")] = str(value)
            else:
                hidden += 1
        if step.error:  # The words behind the name can hold something private.
            details["error"] = step.error.partition(":")[0]
        ms = None if step.duration_ms is None else round(step.duration_ms)
        shown.append(FoundStep(step.name, details, step.status, ms, step.cost_usd, depth[step.id]))
    first = steps[0]
    ms = None if first.duration_ms is None else round(first.duration_ms)
    name = first.name.capitalize()
    return FoundRun(
        run_id, name, first.started_at, first.status, ms, total_cost(steps), shown, hidden
    )


def _request_times(folder: Path, days: Sequence[date]) -> dict[str, list[float]]:
    files = [f for day in days for f in (folder / FOLDER_NAME / str(day)).glob("*.jsonl")]
    found: dict[str, list[float]] = {}
    for file in sample(files, min(len(files), SPEED_SAMPLE)):
        with suppress(LumiError):
            run = read_run(folder, file.stem)[0]
            if run.name == "request" and run.status == "ok" and run.duration_ms is not None:
                found.setdefault(str(run.details.get("action")), []).append(run.duration_ms)
    return found


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def _assistant(name: str) -> str:
    return "own assistant" if name.startswith("own:") else name


def _time(text: str | None) -> datetime | None:
    with suppress(ValueError):
        return datetime.fromisoformat(text) if text else None
    return None


def _need(text: str) -> datetime:
    return _time(text) or datetime.fromtimestamp(0, UTC)


def _many(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def _ago(time: timedelta) -> str:
    minutes = int(time.total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{_many(minutes, 'minute')} ago"
    if minutes < 48 * 60:
        return f"{_many(minutes // 60, 'hour')} ago"
    return f"{minutes // (24 * 60)} days ago"
