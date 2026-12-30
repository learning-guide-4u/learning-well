"""Runs the jobs in the background, and tells everyone who listens how they get on.

Long jobs, such as an import, share a small number of places, so a burst of them cannot slow down
the user. Reminders and the briefing are quick and need no place, so they are never late because of
an import.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from time import monotonic
from typing import Any
from uuid import UUID

from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.settings import SettingsStore
from app.repositories.work import MOST_TRIES, Job, JobStatus, WorkStore
from app.services.schedules import plan_due

LOOK_EVERY_SECONDS = 1.0
SAVE_PROGRESS_EVERY_SECONDS = 1.0
FIRST_WAIT = timedelta(seconds=10)
LONGEST_WAIT = timedelta(hours=1)
KEEP_UPLOADS = timedelta(days=7)
MOST_QUICK = 4

logger = logging.getLogger(__name__)

type Report = Callable[[int, int, str], Awaitable[None]]
"""Tell how far a job is: how many parts are done, of how many, and what it does now."""


class CannotWorkError(LumiError):
    """The job can never work, so another try would be a waste."""


@dataclass(frozen=True)
class Worker:
    """How one kind of job is done."""

    work: Callable[[Job, Report], Awaitable[str]]
    """Do the job and return what came out. It may run again after a crash."""
    is_quick: bool = False
    longest: timedelta = timedelta(hours=2)


class LiveFeed:
    """Carries news about many things at once to every open window.

    Each window has its own tray. News about the same thing replaces older news that was not
    fetched yet, so a slow window never fills the memory and always sees the latest state.
    """

    def __init__(self) -> None:
        self._trays: dict[asyncio.Event, dict[tuple[str, str], Any]] = {}
        self._is_closed = False

    def tell(self, about: str, item_id: object, news: Any) -> None:
        for bell, tray in self._trays.items():
            tray[about, str(item_id)] = news
            bell.set()

    async def follow(self, quiet_seconds: float) -> AsyncIterator[list[tuple[str, Any]]]:
        """Yield the news as it comes. After a quiet time yield an empty list, as a sign of life."""
        bell, tray = asyncio.Event(), dict[tuple[str, str], Any]()
        self._trays[bell] = tray
        try:
            yield []
            while not self._is_closed:
                with suppress(TimeoutError):
                    await asyncio.wait_for(bell.wait(), quiet_seconds)
                news = [(about, content) for (about, _), content in tray.items()]
                tray.clear()
                bell.clear()
                yield news
        finally:
            del self._trays[bell]

    def close(self) -> None:
        """Lumi stops, so every window that listens gets its last news."""
        self._is_closed = True
        for bell in self._trays:
            bell.set()


class JobRunner:
    def __init__(
        self,
        store: WorkStore,
        settings: SettingsStore,
        feed: LiveFeed,
        workers: Mapping[str, Worker],
        tidy: Callable[[], Awaitable[None]],
    ) -> None:
        self._store = store
        self._settings = settings
        self.feed = feed
        self._workers = workers
        self._tidy_uploads = tidy
        self._running: dict[UUID, tuple[Worker, asyncio.Task[None]]] = {}
        self._starting: UUID | None = None
        self._wake = asyncio.Event()
        self._is_stopping = False
        self._tidied: date | None = None

    async def run(self) -> None:
        """Start jobs when their time has come, until Lumi stops."""
        self._is_stopping = False
        try:
            is_recovered = False
            while True:
                self._wake.clear()
                try:
                    if not is_recovered:
                        for job in await self._store.recover():
                            with recorder.run("job", job=str(job.id), kind=job.kind) as run:
                                run.add(tries=job.tries, result="failed", reason=job.note)
                        is_recovered = True
                    await plan_due(self._store, datetime.now(UTC))
                    await self._start_jobs()
                    await self._tidy()
                except Exception:
                    logger.exception("The jobs could not be started. Lumi tries again")
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), LOOK_EVERY_SECONDS)
        finally:
            self._is_stopping = True
            stopped = set(self._running)
            if self._starting:
                stopped.add(self._starting)
            tasks = [task for _, task in self._running.values()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            # Done here and not by each job, because a job may not have begun yet.
            for job_id in stopped:
                await self._store.put_back(job_id)

    def look_now(self) -> None:
        """Something new is waiting."""
        self._wake.set()

    async def cancel(self, job_id: UUID) -> Job:
        """Stop a job, also in the middle. What it saved so far stays."""
        job = await self._store.job(job_id)
        if job_id in self._running:
            task = self._running[job_id][1]
            task.cancel()
            await asyncio.wait([task])
            # Usually the job has saved this itself, but not if it had no time to begin.
            await self._store.end_job(job_id, "cancelled", "Cancelled.")
        elif await self._store.end_job(job_id, "cancelled", "Cancelled before it started."):
            with recorder.step("cancel job", kind=job.kind):
                pass
        return await self.tell(job_id)

    async def try_again(self, job_id: UUID) -> Job:
        if not await self._store.try_again(job_id):
            raise LumiError("Only a job that failed or was cancelled can be tried again.")
        self.look_now()
        return await self.tell(job_id)

    async def tell(self, job_id: UUID) -> Job:
        """Tell the open windows the latest state of a job."""
        job = await self._store.job(job_id)
        self.feed.tell("job", job_id, job)
        return job

    @property
    def places_in_use(self) -> int:
        return sum(not worker.is_quick for worker, _ in self._running.values())

    async def _start_jobs(self) -> None:
        """Quick jobs first, then long ones while there are free places."""
        quick = [kind for kind, worker in self._workers.items() if worker.is_quick]
        long = [kind for kind in self._workers if kind not in quick]
        settings = self._settings.current
        busy = len(self._running) - self.places_in_use
        for others, places in (
            (long, MOST_QUICK - busy),
            (quick, settings.max_parallel_jobs - self.places_in_use),
        ):
            if places > 0:
                without = [*others, *settings.paused_jobs]
                for job in await self._store.next_jobs(datetime.now(UTC), places, without):
                    self._starting = job.id
                    if await self._store.start_job(job.id):
                        worker = self._workers[job.kind]
                        task = asyncio.create_task(self._work(job.id, worker))
                        self._running[job.id] = (worker, task)
                        task.add_done_callback(partial(self._make_room, job.id))
                    self._starting = None

    def _make_room(self, job_id: UUID, _: asyncio.Task[None]) -> None:
        del self._running[job_id]
        self.look_now()

    async def _work(self, job_id: UUID, worker: Worker) -> None:
        """Do one job and save how it went. Nothing that happens in it can hurt the others."""
        try:
            job = await self.tell(job_id)
            waited = datetime.now(UTC) - (job.next_try_at or job.due_at)
            with recorder.run("job", job=str(job_id), kind=job.kind, tries=job.tries) as run:
                run.add(waited_ms=round(waited.total_seconds() * 1000), missed=job.missed)
                status, note = await self._try(job, worker)
                run.add(result=status, reason="" if status == "done" else note)
        except Exception:
            logger.exception("How a job went could not be saved")
        finally:
            with suppress(Exception):
                await self.tell(job_id)

    async def _try(self, job: Job, worker: Worker) -> tuple[str, str]:
        progress = _Progress(self._store, self.feed, job)
        status: JobStatus = "failed"
        try:
            async with asyncio.timeout(worker.longest.total_seconds()):
                note = await worker.work(job, progress.report)
            status = "done"
        except asyncio.CancelledError:
            if self._is_stopping:
                return "put back", "Lumi stopped."
            status, note = "cancelled", _how_far(job)
        except CannotWorkError as error:
            note = str(error)
        except Exception as error:
            if isinstance(error, LumiError):
                note = str(error)
            elif isinstance(error, TimeoutError):
                note = "It took too long."
            else:
                logger.exception("A job of the kind %s did not work", job.kind)
                note = f"Something went wrong inside Lumi ({type(error).__name__})."
            if job.tries < MOST_TRIES:
                wait = min(FIRST_WAIT * 2 ** (job.tries - 1), LONGEST_WAIT)
                await self._store.try_later(job.id, datetime.now(UTC) + wait, note)
                return "retrying", note
        await self._store.end_job(job.id, status, note)
        return status, note

    async def _tidy(self) -> None:
        """Once a day, forget old jobs together with the activity of the same days."""
        now = datetime.now(UTC)
        if self._tidied != now.date():
            days = timedelta(days=self._settings.current.activity_days)
            await self._store.tidy(now - days, now - KEEP_UPLOADS)
            await self._tidy_uploads()
            self._tidied = now.date()


class _Progress:
    """Tells the windows about each step, but saves only once a second, to spare the disk."""

    def __init__(self, store: WorkStore, feed: LiveFeed, job: Job) -> None:
        self._store = store
        self._feed = feed
        self._job = job
        self._saved_at = monotonic()

    async def report(self, done: int, total: int, note: str) -> None:
        job = self._job
        job.done, job.total, job.note = done, total, note
        self._feed.tell("job", job.id, job)
        if monotonic() - self._saved_at >= SAVE_PROGRESS_EVERY_SECONDS:
            self._saved_at = monotonic()
            await self._store.note_progress(job.id, done, total, note)


def _how_far(job: Job) -> str:
    if not job.total:
        return "Cancelled."
    return f"Cancelled after {job.done} of {job.total}. What was added stays."
