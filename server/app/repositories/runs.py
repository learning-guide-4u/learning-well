"""Saves the runs of the assistants with each step, and the promises made in meetings."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID, uuid4, uuid7

from sqlalchemy import delete, func, literal_column, select, update
from sqlalchemy.dialects.sqlite import insert

from app.core.database import Database, to_text
from app.models.tables import PromiseRow, RecordRow, RunRow, RunStepRow
from app.repositories.records import NotFoundError
from app.repositories.safety import forget_records
from app.repositories.work import Job, insert_job

type RunKind = Literal["meeting", "slides", "email", "workflow"]
type RunStatus = Literal[
    "waiting", "running", "asking", "done", "partly", "failed", "stopped", "undone"
]
"""Asking means that a workflow waits for an answer of the user."""
type StepStatus = Literal["waiting", "running", "done", "failed", "paused", "skipped", "undone"]


@dataclass
class Run:
    kind: RunKind
    title: str
    input: dict[str, Any]
    settings: dict[str, Any]
    id: UUID = field(default_factory=uuid7)
    root_id: UUID = field(default_factory=uuid4)
    key: str = ""
    status: RunStatus = "waiting"
    problem: str = ""
    result: dict[str, Any] | None = None
    parent_id: UUID | None = None
    from_step: str = ""
    is_main: bool = True
    job_id: UUID | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


@dataclass
class RunStep:
    run_id: UUID
    key: str
    title: str
    level: int
    status: StepStatus = "waiting"
    tries: int = 0
    problem: str = ""
    is_temporary: bool = False
    is_copied: bool = False
    started_at: datetime | None = None
    ms: int = 0
    cost: int = 0
    model: str = ""
    digest: str = ""
    output: Any = None


@dataclass(frozen=True)
class Promise:
    """What somebody said they would do. The task says if it is done."""

    id: UUID
    meeting_key: str
    meeting: str
    said_on: date
    title: str
    owner: str
    lines: list[int]
    quote: str
    task_id: UUID


@dataclass(frozen=True)
class Followed:
    promise: Promise
    task: dict[str, Any]
    """The task as it is now."""
    is_deleted: bool

    @property
    def is_open(self) -> bool:
        return not self.is_deleted and self.task["status"] == "open"


class RunStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # Runs

    async def add(self, run: Run, steps: Sequence[RunStep] = ()) -> None:
        async with self._database.write() as session:
            await session.execute(insert(RunRow).values(**_values(run)))
            for step in steps:
                await session.execute(insert(RunStepRow).values(**_values(step)))

    async def run(self, run_id: UUID) -> Run:
        async with self._database.read() as session:
            row = await session.get(RunRow, str(run_id))
            if row is None:
                raise NotFoundError("This run does not exist.")
            return _run(row)

    async def change(self, run_id: UUID, **values: Any) -> None:
        async with self._database.write() as session:
            changed = {name: _plain(value) for name, value in values.items()}
            await session.execute(update(RunRow).where(RunRow.id == str(run_id)).values(**changed))

    async def queue(self, run_id: UUID, job: Job) -> None:
        """Let a job go on with a run. Both are saved at once, so a run never lacks its job."""
        values = {"job_id": str(job.id), "status": "waiting", "problem": "", "finished_at": None}
        async with self._database.write() as session:
            await session.execute(insert_job(job))
            await session.execute(update(RunRow).where(RunRow.id == str(run_id)).values(**values))

    async def runs(
        self, kind: RunKind | None, only_main: bool, offset: int, limit: int
    ) -> tuple[list[Run], int]:
        """List runs, the newest first, and count them all. Workflows only if they are named."""
        chosen = [RunRow.kind == kind if kind else RunRow.kind != "workflow"]
        chosen += [RunRow.is_main.is_(True)] if only_main else []
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(RunRow.id)).where(*chosen))
            rows = await session.scalars(
                select(RunRow)
                .where(*chosen)
                .order_by(RunRow.created_at.desc(), RunRow.id.desc())
                .offset(offset)
                .limit(limit)
            )
            return [_run(row) for row in rows], total or 0

    async def with_key(self, kind: RunKind, key: str) -> Run | None:
        """Find the main run for the same input."""
        async with self._database.read() as session:
            row = await session.scalar(
                select(RunRow)
                .where(RunRow.kind == kind, RunRow.key == key, RunRow.is_main)
                .order_by(RunRow.created_at.desc())
                .limit(1)
            )
            return _run(row) if row else None

    async def of_workflows(
        self,
        workflow_id: UUID | None = None,
        statuses: Sequence[RunStatus] = (),
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[Run]:
        """List the runs of workflows, the newest first. `since` is about their end."""
        chosen = [RunRow.kind == "workflow"]
        if workflow_id:
            chosen.append(RunRow.input["workflow"].as_string() == str(workflow_id))
        if statuses:
            chosen.append(RunRow.status.in_(statuses))
        if since:
            chosen.append(RunRow.finished_at > to_text(since))
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RunRow).where(*chosen).order_by(RunRow.created_at.desc()).limit(limit)
            )
            return [_run(row) for row in rows]

    async def family(self, root_id: UUID) -> list[Run]:
        """List a run with all its replays, the first one first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RunRow).where(RunRow.root_id == str(root_id)).order_by(RunRow.created_at)
            )
            return [_run(row) for row in rows]

    async def make_main(self, run: Run) -> None:
        async with self._database.write() as session:
            family = RunRow.root_id == str(run.root_id)
            await session.execute(update(RunRow).where(family).values(is_main=False))
            await session.execute(
                update(RunRow).where(RunRow.id == str(run.id)).values(is_main=True)
            )

    async def remove(self, ids: Sequence[UUID]) -> None:
        async with self._database.write() as session:
            await session.execute(delete(RunRow).where(RunRow.id.in_([str(i) for i in ids])))
            await forget_records(session, [str(i) for i in ids])
        await self._database.forget_deleted()

    # Steps

    async def steps(self, run_id: UUID) -> list[RunStep]:
        """List the steps in their order. Those side by side have the same level."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RunStepRow)
                .where(RunStepRow.run_id == str(run_id))
                .order_by(RunStepRow.level, RunStepRow.key)
            )
            return [_step(row) for row in rows]

    async def save_step(self, step: RunStep) -> None:
        values = _values(step)
        async with self._database.write() as session:
            await session.execute(
                insert(RunStepRow)
                .values(**values)
                .on_conflict_do_update(index_elements=["run_id", "key"], set_=values)
            )

    async def reset_steps(self, run_id: UUID) -> None:
        """Nothing runs any more, so what was not finished waits again."""
        async with self._database.write() as session:
            await session.execute(
                update(RunStepRow)
                .where(
                    RunStepRow.run_id == str(run_id), RunStepRow.status.in_(("running", "paused"))
                )
                .values(status="waiting")
            )

    # Promises

    async def add_promise(self, promise: Promise) -> None:
        async with self._database.write() as session:
            new = insert(PromiseRow).values(**_values(promise))
            await session.execute(new.on_conflict_do_nothing())

    async def promises(self, meeting_key: str | None = None) -> list[Followed]:
        """List promises with the state of their tasks, the oldest first."""
        chosen = [PromiseRow.meeting_key == meeting_key] if meeting_key else []
        async with self._database.read() as session:
            rows = await session.execute(
                select(PromiseRow, RecordRow.content, RecordRow.deleted_at)
                .join(RecordRow, RecordRow.id == PromiseRow.task_id)
                .where(*chosen)
                .order_by(PromiseRow.said_on, literal_column("promises.rowid"))
            )
            return [Followed(_promise(row), task, gone is not None) for row, task, gone in rows]


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return to_text(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value) if isinstance(value, UUID) else value


def _values(item: Run | RunStep | Promise) -> dict[str, Any]:
    return {name: _plain(value) for name, value in asdict(item).items()}


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _run(row: RunRow) -> Run:
    values = {item.name: getattr(row, item.name) for item in fields(Run)}
    values |= {name: UUID(values[name]) for name in ("id", "root_id")}
    values |= {name: values[name] and UUID(values[name]) for name in ("parent_id", "job_id")}
    values |= {name: _time(values[name]) for name in ("created_at", "finished_at")}
    return Run(**values)


def _step(row: RunStepRow) -> RunStep:
    values: dict[str, Any] = {item.name: getattr(row, item.name) for item in fields(RunStep)}
    values |= {"run_id": UUID(row.run_id), "started_at": _time(row.started_at)}
    return RunStep(**values)


def _promise(row: PromiseRow) -> Promise:
    values: dict[str, Any] = {item.name: getattr(row, item.name) for item in fields(Promise)}
    values |= {name: UUID(values[name]) for name in ("id", "task_id")}
    values["said_on"] = date.fromisoformat(row.said_on)
    return Promise(**values)
