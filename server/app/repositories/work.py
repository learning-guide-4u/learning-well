"""Saves the jobs, the next times of the reminders, and the uploads.

A job is saved before anything is done for it, and each step of its life is saved too. So after a
restart Lumi knows what is still to do.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid7

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import aliased

from app.core.database import Database, to_text, to_time
from app.core.records import Priority, Reminder, load_record
from app.models.tables import JobRow, RecordRow, ScheduleRow, UploadRow
from app.repositories.records import NotFoundError

type JobKind = Literal["reminder", "briefing", "import", "index", "run", "workflow", "test"]
type JobStatus = Literal["waiting", "running", "retrying", "done", "failed", "cancelled", "dropped"]
type UploadStatus = Literal["uploading", "sent", "blocked"]

OPEN = ("waiting", "retrying")
MOST_TRIES = 5
# One step of priority counts as much as this time of waiting, so a low job also gets its turn.
STEP = timedelta(minutes=10)
STEPS = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}


@dataclass
class Job:
    kind: JobKind
    title: str
    due_at: datetime
    id: UUID = field(default_factory=uuid7)
    priority: Priority = Priority.MEDIUM
    status: JobStatus = "waiting"
    next_try_at: datetime | None = None
    tries: int = 0
    done: int = 0
    total: int = 0
    note: str = ""
    missed: Literal["", "late", "merged", "dropped"] = ""
    times: int = 1
    seen: bool = False
    reminder_id: UUID | None = None
    key: str | None = None
    content: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass(frozen=True)
class Plan:
    """What was worked out for a reminder: its next time."""

    record_id: UUID
    version: int
    rule: str
    zone: str
    next_at: datetime | None
    last_day: date | None


@dataclass(frozen=True)
class Upload:
    id: UUID
    name: str
    size: int
    stamp: int
    received: int
    status: UploadStatus
    note: str
    job_id: UUID | None
    created_at: datetime
    updated_at: datetime


class WorkStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # Jobs

    async def add_job(self, job: Job) -> None:
        async with self._database.write() as session:
            await session.execute(insert_job(job))

    async def job(self, job_id: UUID) -> Job:
        async with self._database.read() as session:
            row = await session.get(JobRow, str(job_id))
            if row is None:
                raise NotFoundError("This job does not exist.")
            return _job(row)

    async def count_failed(self, since: datetime) -> int:
        query = select(func.count(JobRow.id)).where(
            JobRow.status == "failed", JobRow.finished_at >= to_text(since)
        )
        async with self._database.read() as session:
            return await session.scalar(query) or 0

    async def next_jobs(self, now: datetime, limit: int, without: Sequence[str]) -> list[Job]:
        """List the jobs that can start now, in the order of their turn."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(JobRow)
                .where(
                    JobRow.status.in_(OPEN),
                    JobRow.next_try_at <= to_text(now),
                    JobRow.kind.not_in(without),
                )
                .order_by(JobRow.rank, JobRow.id)
                .limit(limit)
            )
            return [_job(row) for row in rows]

    async def start_job(self, job_id: UUID) -> bool:
        """Mark a job as running. Return False if it was cancelled in the meantime.

        The try is counted now. A job that crashes Lumi each time so reaches its last try too.
        """
        return await self._change_job(
            job_id,
            OPEN,
            status="running",
            tries=JobRow.tries + 1,
            started_at=to_text(datetime.now(UTC)),
            done=0,
            total=0,
            note="",
        )

    async def note_progress(self, job_id: UUID, done: int, total: int, note: str) -> None:
        await self._change_job(job_id, ("running",), done=done, total=total, note=note)

    async def end_job(self, job_id: UUID, status: JobStatus, note: str) -> bool:
        """Save how a job ended. Return False if it had ended already."""
        now = to_text(datetime.now(UTC))
        found = (*OPEN, "running")
        return await self._change_job(job_id, found, status=status, note=note, finished_at=now)

    async def try_later(self, job_id: UUID, at: datetime, note: str) -> None:
        await self._change_job(
            job_id, ("running",), status="retrying", next_try_at=to_text(at), note=note
        )

    async def put_back(self, job_id: UUID) -> None:
        """Lumi stops, which is not the fault of the job. So the try does not count."""
        tries = JobRow.tries - 1
        await self._change_job(job_id, ("running",), status="waiting", tries=tries, note="")

    async def try_again(self, job_id: UUID) -> bool:
        """The user wants a new start for a job that gave up, or that waits for its next try."""
        return await self._change_job(
            job_id,
            ("failed", "retrying", "cancelled"),
            status="waiting",
            tries=0,
            next_try_at=to_text(datetime.now(UTC)),
            finished_at=None,
            note="",
        )

    async def recover(self) -> list[Job]:
        """After a crash, let the jobs that were running start again. Return those that gave up."""
        running, now = JobRow.status == "running", to_text(datetime.now(UTC))
        note = "Lumi ended suddenly each time while this job was running."
        async with self._database.write() as session:
            gone = await session.scalars(
                update(JobRow)
                .where(running, JobRow.tries >= MOST_TRIES)
                .values(status="failed", note=note, finished_at=now)
                .returning(JobRow)
            )
            given_up = [_job(row) for row in gone]
            await session.execute(update(JobRow).where(running).values(status="waiting"))
        return given_up

    async def jobs(self, statuses: Sequence[str], offset: int, limit: int) -> tuple[list[Job], int]:
        """List jobs, or all if no status is named: first what is running, then open, then old."""
        order = func.iif(JobRow.status == "running", 0, func.iif(JobRow.status.in_(OPEN), 1, 2))
        chosen = [JobRow.status.in_(statuses)] if statuses else []
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(JobRow.id)).where(*chosen))
            rows = await session.scalars(
                select(JobRow)
                .where(*chosen)
                .order_by(
                    order,
                    func.iif(JobRow.status.in_(OPEN), JobRow.rank, None),
                    JobRow.finished_at.desc(),
                    JobRow.id.desc(),
                )
                .offset(offset)
                .limit(limit)
            )
            return [_job(row) for row in rows], total or 0

    async def count_jobs(self, since: datetime) -> dict[str, int]:
        """Count the jobs of each status. Of the finished ones, only those since a time."""
        async with self._database.read() as session:
            rows = await session.execute(
                select(JobRow.status, func.count(JobRow.id))
                .where(or_(JobRow.status != "done", JobRow.finished_at >= to_text(since)))
                .group_by(JobRow.status)
            )
            return {status: count for status, count in rows}

    async def unseen(self) -> list[Job]:
        """List the reminders that rang and that the user has not seen yet, newest first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(JobRow)
                .where(JobRow.kind == "reminder", JobRow.status == "done", ~JobRow.seen)
                .order_by(JobRow.finished_at.desc())
                .limit(20)
            )
            return [_job(row) for row in rows]

    async def mark_seen(self, job_id: UUID) -> None:
        await self._change_job(job_id, ("done",), seen=True)

    async def _change_job(self, job_id: UUID, found: Sequence[str], **values: Any) -> bool:
        async with self._database.write() as session:
            changed = await session.scalar(
                update(JobRow)
                .where(JobRow.id == str(job_id), JobRow.status.in_(found))
                .values(**values)
                .returning(JobRow.id)
            )
            return changed is not None

    # Reminders

    async def reminders(self) -> list[tuple[Reminder, datetime | None, Job | None]]:
        """List every reminder with its next time and its last job."""
        other = aliased(JobRow)
        async with self._database.read() as session:
            newest = (
                select(func.max(other.due_at))
                .where(other.reminder_id == RecordRow.id)
                .correlate(RecordRow)
                .scalar_subquery()
            )
            rows = await session.execute(
                select(RecordRow.content, ScheduleRow.next_at, JobRow)
                .outerjoin(ScheduleRow, ScheduleRow.record_id == RecordRow.id)
                .outerjoin(
                    JobRow, and_(JobRow.reminder_id == RecordRow.id, JobRow.due_at == newest)
                )
                .where(RecordRow.kind == "reminder", RecordRow.deleted_at.is_(None))
                .order_by(ScheduleRow.next_at.nulls_last(), RecordRow.id, JobRow.id.desc())
            )
            found: dict[UUID, tuple[Reminder, datetime | None, Job | None]] = {}
            for content, next_at, job in rows:
                reminder = _reminder(content)
                last = _job(job) if job else None
                found.setdefault(reminder.id, (reminder, to_time(next_at), last))
            return [*found.values()]

    async def to_plan(self, now: datetime) -> list[tuple[Reminder, bool, Plan | None]]:
        """List the reminders that are due or that changed, and whether each is in the trash."""
        is_deleted = RecordRow.deleted_at.is_not(None)
        async with self._database.read() as session:
            rows = await session.execute(
                select(RecordRow.content, RecordRow.deleted_at, ScheduleRow)
                .outerjoin(ScheduleRow, ScheduleRow.record_id == RecordRow.id)
                .where(
                    RecordRow.kind == "reminder",
                    or_(
                        ScheduleRow.record_id.is_(None),
                        and_(is_deleted, ScheduleRow.version != 0),
                        and_(~is_deleted, ScheduleRow.version != RecordRow.version),
                        and_(~is_deleted, ScheduleRow.next_at <= to_text(now)),
                    ),
                )
            )
            return [
                (_reminder(content), deleted_at is not None, _plan(row) if row else None)
                for content, deleted_at, row in rows
            ]

    async def save_plan(self, plan: Plan, jobs: Sequence[Job]) -> None:
        """Save the next time together with the jobs that are due, so none is lost or doubled."""
        values = {
            "record_id": str(plan.record_id),
            "version": plan.version,
            "rule": plan.rule,
            "zone": plan.zone,
            "next_at": to_text(plan.next_at) if plan.next_at else None,
            "last_day": plan.last_day.isoformat() if plan.last_day else None,
        }
        async with self._database.write() as session:
            await session.execute(
                insert(ScheduleRow)
                .values(**values)
                .on_conflict_do_update(index_elements=["record_id"], set_=values)
            )
            for job in jobs:
                await session.execute(insert_job(job))

    async def move_briefings(self, zone: str) -> bool:
        """The user is in another zone now, so the next briefing must be worked out again."""
        async with self._database.write() as session:
            briefings = select(RecordRow.id).where(
                RecordRow.kind == "reminder",
                RecordRow.content["what"].as_string() == "briefing",
            )
            moved = await session.scalars(
                update(ScheduleRow)
                .where(
                    ScheduleRow.record_id.in_(briefings),
                    ScheduleRow.zone != zone,
                    ScheduleRow.version != 0,
                )
                .values(zone=zone, rule="", version=-1)
                .returning(ScheduleRow.record_id)
            )
            return bool(moved.all())

    # Uploads

    async def add_upload(self, upload_id: UUID, name: str, size: int, stamp: int) -> Upload:
        """Start an upload, or find the same file again if it was not finished."""
        now = to_text(datetime.now(UTC))
        async with self._database.write() as session:
            row = await session.get(UploadRow, str(upload_id)) or await session.scalar(
                select(UploadRow).where(
                    UploadRow.name == name,
                    UploadRow.size == size,
                    UploadRow.stamp == stamp,
                    UploadRow.status == "uploading",
                )
            )
            if row is None:
                row = UploadRow(
                    id=str(upload_id),
                    name=name,
                    size=size,
                    stamp=stamp,
                    received=0,
                    status="uploading",
                    note="",
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
            return _upload(row)

    async def upload(self, upload_id: UUID) -> Upload:
        async with self._database.read() as session:
            row = await session.get(UploadRow, str(upload_id))
            if row is None:
                raise NotFoundError("This upload does not exist any more.")
            return _upload(row)

    async def uploads(self, limit: int = 20) -> list[tuple[Upload, Job | None]]:
        """List the latest uploads, newest first, each with its import."""
        async with self._database.read() as session:
            rows = await session.execute(
                select(UploadRow, JobRow)
                .outerjoin(JobRow, JobRow.id == UploadRow.job_id)
                .order_by(UploadRow.created_at.desc())
                .limit(limit)
            )
            return [(_upload(row), _job(job) if job else None) for row, job in rows]

    async def change_upload(
        self,
        upload_id: UUID,
        received: int,
        status: UploadStatus = "uploading",
        note: str = "",
        job: Job | None = None,
    ) -> Upload:
        """Save how far an upload is. The job for a finished one is saved with it."""
        async with self._database.write() as session:
            row = await session.get(UploadRow, str(upload_id))
            if row is None:
                raise NotFoundError("This upload does not exist any more.")
            row.received, row.status, row.note = received, status, note
            row.updated_at = to_text(datetime.now(UTC))
            if job:
                await session.execute(insert_job(job))
                row.job_id = str(job.id)
            return _upload(row)

    async def remove_upload(self, upload_id: UUID) -> None:
        async with self._database.write() as session:
            await session.execute(delete(UploadRow).where(UploadRow.id == str(upload_id)))

    async def tidy(self, jobs_before: datetime, uploads_before: datetime) -> None:
        """Forget old jobs that are over, and uploads that nobody goes on with."""
        async with self._database.write() as session:
            await session.execute(delete(JobRow).where(JobRow.finished_at < to_text(jobs_before)))
            await session.execute(
                delete(UploadRow).where(UploadRow.updated_at < to_text(uploads_before))
            )


def _known(text: str) -> datetime:
    return datetime.fromisoformat(text)


def insert_job(job: Job) -> Any:
    rank = int(job.due_at.timestamp() + STEPS[job.priority] * STEP.total_seconds())
    return (
        insert(JobRow)
        .values(
            id=str(job.id),
            kind=job.kind,
            title=job.title,
            priority=job.priority.value,
            rank=rank,
            status=job.status,
            due_at=to_text(job.due_at),
            next_try_at=to_text(job.next_try_at or job.due_at),
            tries=job.tries,
            done=job.done,
            total=job.total,
            note=job.note,
            missed=job.missed,
            times=job.times,
            seen=job.seen,
            reminder_id=str(job.reminder_id) if job.reminder_id else None,
            key=job.key,
            content=job.content,
            created_at=to_text(job.created_at),
            started_at=to_text(job.started_at) if job.started_at else None,
            finished_at=to_text(job.finished_at) if job.finished_at else None,
        )
        .on_conflict_do_nothing(index_elements=["key"])
    )


def _job(row: JobRow) -> Job:
    values: Any = {name: getattr(row, name) for name in ("kind", "title", "status", "missed")}
    return Job(
        **values,
        id=UUID(row.id),
        priority=Priority(row.priority),
        due_at=_known(row.due_at),
        next_try_at=_known(row.next_try_at),
        tries=row.tries,
        done=row.done,
        total=row.total,
        note=row.note,
        times=row.times,
        seen=row.seen,
        reminder_id=UUID(row.reminder_id) if row.reminder_id else None,
        key=row.key,
        content=row.content,
        created_at=_known(row.created_at),
        started_at=to_time(row.started_at),
        finished_at=to_time(row.finished_at),
    )


def _reminder(content: dict[str, Any]) -> Reminder:
    record = load_record(content)
    assert isinstance(record, Reminder)
    return record


def _plan(row: ScheduleRow) -> Plan:
    return Plan(
        record_id=UUID(row.record_id),
        version=row.version,
        rule=row.rule,
        zone=row.zone,
        next_at=to_time(row.next_at),
        last_day=date.fromisoformat(row.last_day) if row.last_day else None,
    )


def _upload(row: UploadRow) -> Upload:
    status: Any = row.status
    return Upload(
        id=UUID(row.id),
        name=row.name,
        size=row.size,
        stamp=row.stamp,
        received=row.received,
        status=status,
        note=row.note,
        job_id=UUID(row.job_id) if row.job_id else None,
        created_at=_known(row.created_at),
        updated_at=_known(row.updated_at),
    )
