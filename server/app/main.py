"""Builds the web application."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_offline import FastAPIOffline
from pydantic import SecretStr

from app.api.dependencies import require_session
from app.api.errors import ErrorResponse, add_error_handlers
from app.api.protection import VERSIONS, ApiVersion, Guard
from app.api.requests import RUN_ID_HEADER, RequestMiddleware
from app.api.v1 import calendar, chat, documents, files, hooks, models, session, system, work
from app.api.v1 import records as record_routes
from app.api.v1 import runs as run_routes
from app.core.database import Database
from app.core.providers import KeyRing
from app.core.sessions import SessionSigner
from app.core.settings import SettingsStore
from app.repositories.documents import DocumentStore
from app.repositories.folders import FolderStore
from app.repositories.hooks import HookStore
from app.repositories.index import Index
from app.repositories.memories import MemoryStore
from app.repositories.records import RecordStore
from app.repositories.runs import RunStore
from app.repositories.usage import UsageStore
from app.repositories.work import Job, WorkStore
from app.services.answers import Answers
from app.services.assistants import Assistants
from app.services.chat import ChatService
from app.services.choices import Choices
from app.services.connections import Connections
from app.services.contradictions import Contradictions
from app.services.document_tools import DocumentTools
from app.services.emails import Emails
from app.services.files import FileService
from app.services.gateway import Gateway
from app.services.hooks import HookRunner
from app.services.jobs import JobRunner, LiveFeed, Report, Worker
from app.services.keeping import keep_tidy
from app.services.knowledge import Knowledge
from app.services.meaning import Meaning
from app.services.meetings import Meetings
from app.services.memories import Memories
from app.services.quality import Quality
from app.services.retrieval import Retrieval
from app.services.runs import Runs
from app.services.schedules import write_briefing
from app.services.settings import follow_settings_file
from app.services.slides import Slides
from app.services.uploads import UploadService


def create_app(store: SettingsStore, api_token: SecretStr, keys: KeyRing) -> FastAPI:
    database = Database(store.current.data_folder)
    records = RecordStore(database)
    hook_store = HookStore(database)
    work_store, feed = WorkStore(database), LiveFeed()
    uploads = UploadService(store.current.data_folder, work_store, records, feed)
    usage = UsageStore(database)
    gateway = Gateway(store, keys, usage)
    file_service = FileService(FolderStore(database), hook_store, store)
    document_store, index = DocumentStore(database), Index(store.current.data_folder)
    meaning = Meaning(store.file.parent)
    knowledge = Knowledge(document_store, index, meaning, file_service, work_store)
    retrieval, connections = Retrieval(knowledge), Connections(index)
    contradictions = Contradictions(document_store, index, retrieval)
    quality = Quality(document_store, retrieval)
    reading = partial(DocumentTools, retrieval, connections, contradictions)
    memories = Memories(MemoryStore(database), records, gateway, contradictions, store)
    replies = ChatService(records, store, Assistants(records, gateway, reading, memories))
    run_store = RunStore(database)
    meetings = Meetings(run_store, records)
    recipes = {
        "meeting": meetings,
        "slides": Slides(retrieval, store, memories),
        "email": Emails(retrieval, memories),
    }
    runs = Runs(run_store, work_store, gateway, feed, recipes)  # type: ignore[arg-type]

    async def ring(job: Job, _: Report) -> str:
        return ""  # The finished job is the reminder. Each window shows it until it was seen.

    async def brief(job: Job, _: Report) -> str:
        text = await write_briefing(records, datetime.now(UTC), job.content["zone"])
        return text + await meetings.reminder(datetime.now(UTC).date())

    workers = {
        "reminder": Worker(ring, is_quick=True),
        "briefing": Worker(brief, is_quick=True),
        "import": Worker(uploads.import_documents),
        "index": Worker(knowledge.work),
        "run": Worker(runs.work),
    }
    jobs = JobRunner(work_store, store, feed, workers, uploads.tidy)

    async def after_indexing(paths: Sequence[str]) -> None:
        await contradictions.look_in(paths)
        await quality.run_if_old()

    knowledge.start_jobs, knowledge.after_run = jobs.look_now, after_indexing
    runs.start_jobs, runs.cancel_job = jobs.look_now, jobs.cancel

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = [
            asyncio.create_task(follow_settings_file(store)),
            asyncio.create_task(keep_tidy(records, store, usage)),
            asyncio.create_task(HookRunner(hook_store, store).run()),
            asyncio.create_task(jobs.run()),
            asyncio.create_task(knowledge.watch()),
            asyncio.create_task(memories.watch()),
        ]
        yield
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, *replies.end_all(), return_exceptions=True)
        await gateway.saved()
        uploads.close()
        knowledge.close()
        await database.close()

    # The normal FastAPI documentation page loads its files from the internet. This one does not.
    app = FastAPIOffline(title="Lumi", version="0.1.0", redoc_url=None, lifespan=lifespan)
    app.state.settings_store = store
    app.state.records = records
    app.state.files = file_service
    app.state.knowledge = knowledge
    app.state.answers = Answers(retrieval, connections, contradictions, gateway)
    app.state.contradictions = contradictions
    app.state.quality = quality
    app.state.hooks = hook_store
    app.state.work = work_store
    app.state.uploads = uploads
    app.state.jobs = jobs
    app.state.chat = replies
    app.state.runs = runs
    app.state.meetings = meetings
    app.state.memories = memories
    app.state.gateway = gateway
    app.state.choices = Choices(gateway, store)

    def end_streams() -> None:
        feed.close()
        replies.end_all()

    app.state.end_streams = end_streams
    signer = SessionSigner(api_token)
    app.state.session_signer = signer

    add_error_handlers(app)
    app.add_middleware(RequestMiddleware, store=store, guard=Guard(store, signer))
    # Added last so that it runs first. The browser can then read error answers too.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(store.current.allowed_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=[RUN_ID_HEADER, "Retry-After", "Deprecation", "Sunset"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Report that the server is running. Needs no token."""
        return {"status": "ok"}

    @app.get("/api/versions")
    async def versions() -> dict[str, list[ApiVersion]]:
        """List the versions of the API, and when an old one ends. Needs no session."""
        return {"versions": VERSIONS}

    v1 = APIRouter(
        prefix="/api/v1",
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    v1.include_router(session.sign_in_router)
    routers = (
        session, system, record_routes, calendar, files, hooks, chat, models, work, documents,
        run_routes,
    )  # fmt: skip
    for router in (module.router for module in routers):
        v1.include_router(router, dependencies=[Depends(require_session)])
    app.include_router(v1)
    return app
