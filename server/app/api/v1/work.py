"""Routes for jobs, reminders, uploads and the live feed."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter

from app.api.dependencies import CurrentSession, Jobs, Store, Uploads, Work
from app.core.records import Zone
from app.repositories.work import Job, Upload
from app.schemas.work import (
    JobItem,
    JobQuery,
    JobsResponse,
    PauseRequest,
    ReminderItem,
    RemindersResponse,
    UploadItem,
    UploadRequest,
    UploadsResponse,
)
from app.services.schedules import plan_due

router = APIRouter(tags=["jobs"])

LINES = "application/x-ndjson"
SIGN_OF_LIFE_SECONDS = 15.0
_json = TypeAdapter(dict[str, object])


@router.get("/jobs")
async def list_jobs(
    query: Annotated[JobQuery, Query()], work: Work, jobs: Jobs, settings: Store
) -> JobsResponse:
    """List jobs, one page at a time: first what is running, then what waits, then the rest."""
    found, total = await work.jobs(query.status, query.offset, query.limit)
    since = query.since or datetime.now(UTC) - timedelta(days=1)
    return JobsResponse(
        jobs=[_job(job, jobs, settings) for job in found],
        total=total,
        counts=await work.count_jobs(since),  # type: ignore[arg-type]
        places=settings.current.max_parallel_jobs,
        places_in_use=jobs.places_in_use,
        paused=list(settings.current.paused_jobs),
        unseen=[_job(job, jobs, settings) for job in await work.unseen()],
    )


@router.put("/jobs/paused", status_code=204)
async def pause_jobs(body: PauseRequest, jobs: Jobs, settings: Store) -> None:
    """Choose which kinds of jobs do not start for now. What is running goes on."""
    settings.update({"paused_jobs": sorted(set(body.kinds))})
    jobs.look_now()


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: UUID, jobs: Jobs, settings: Store) -> JobItem:
    """Stop a job, also in the middle. What it has saved so far stays."""
    return _job(await jobs.cancel(job_id), jobs, settings)


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: UUID, jobs: Jobs, settings: Store) -> JobItem:
    """Start a failed or cancelled job again, with all its tries."""
    return _job(await jobs.try_again(job_id), jobs, settings)


@router.post("/jobs/{job_id}/seen", status_code=204)
async def mark_seen(job_id: UUID, work: Work, jobs: Jobs) -> None:
    """The user has seen this reminder, so no window shows it any more."""
    await work.mark_seen(job_id)
    await jobs.tell(job_id)


@router.get("/reminders")
async def list_reminders(work: Work, jobs: Jobs, settings: Store) -> RemindersResponse:
    """List the reminders and the briefing, the next one first.

    They are saved, changed and deleted through /records, as the kind "reminder".
    """
    if await plan_due(work, datetime.now(UTC)):  # One may have been saved just now.
        jobs.look_now()
    return RemindersResponse(
        items=[
            ReminderItem(
                reminder=reminder, next_at=at, last=_job(last, jobs, settings) if last else None
            )
            for reminder, at, last in await work.reminders()
        ]
    )


@router.get("/uploads")
async def list_uploads(work: Work, jobs: Jobs, settings: Store) -> UploadsResponse:
    """List the latest uploads with their imports, newest first."""
    items = []
    for upload, job in await work.uploads():
        item = UploadItem.model_validate(upload)
        item.job = _job(job, jobs, settings) if job else None
        items.append(item)
    return UploadsResponse(uploads=items)


@router.post("/uploads")
async def begin_upload(body: UploadRequest, uploads: Uploads) -> UploadItem:
    """Start an upload, or go on with the same file if it was interrupted.

    Then send the pieces, and begin each where `received` ends.
    """
    upload = await uploads.begin(body.save_id, body.name, body.size, body.modified_at)
    return UploadItem.model_validate(upload)


@router.put("/uploads/{upload_id}/piece")
async def add_piece(
    upload_id: UUID,
    start: Annotated[int, Query(ge=0, le=2**53)],
    request: Request,
    uploads: Uploads,
    jobs: Jobs,
) -> UploadItem:
    """Send the next bytes of the file as they are, up to 5 MB. The last piece starts the import."""
    upload = await uploads.add_piece(upload_id, start, await request.body())
    if upload.job_id:
        jobs.look_now()
    return UploadItem.model_validate(upload)


@router.delete("/uploads/{upload_id}", status_code=204)
async def remove_upload(upload_id: UUID, work: Work, uploads: Uploads, jobs: Jobs) -> None:
    """Cancel an upload and its import. What was imported so far stays."""
    upload = await work.upload(upload_id)
    if upload.job_id:
        await jobs.cancel(upload.job_id)
    await uploads.remove(upload_id)


@router.get("/live")
async def follow_all(
    zone: Zone, session: CurrentSession, work: Work, uploads: Uploads, jobs: Jobs, settings: Store
) -> StreamingResponse:
    """Follow everything at once: one line of JSON for each news about a job or an upload.

    The first line says that the feed has begun. Then read the lists again, because news from
    before is not repeated. An empty line is only a sign of life. `zone` is where the user is now,
    and the briefing moves there.
    """
    uploads.zone = zone
    if await work.move_briefings(zone):
        jobs.look_now()

    async def lines() -> AsyncIterator[bytes]:
        is_first = True
        async for news in jobs.feed.follow(SIGN_OF_LIFE_SECONDS):
            if is_first:
                yield _json.dump_json({"about": "start"}) + b"\n"
            elif not news:
                yield b"\n"
            for about, item in news:
                shown: object = item
                if isinstance(item, Job):
                    shown = _job(item, jobs, settings)
                elif isinstance(item, Upload):
                    shown = UploadItem.model_validate(item)
                yield _json.dump_json({"about": about, "item": shown}) + b"\n"
            is_first = False
            if datetime.now(UTC) >= session.expires_at:
                return

    return StreamingResponse(lines(), media_type=LINES)


def _job(job: Job, jobs: Jobs, settings: Store) -> JobItem:
    item = JobItem.model_validate(job)
    if job.status == "waiting":
        if job.kind in settings.current.paused_jobs:
            item.waits_for = "pause"
        elif (
            job.kind in ("import", "index", "run")
            and jobs.places_in_use >= settings.current.max_parallel_jobs
        ):
            item.waits_for = "place"
    return item
