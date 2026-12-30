"""Builds the web application."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_offline import FastAPIOffline
from pydantic import SecretStr

from app.api.dependencies import require_session
from app.api.errors import ErrorResponse, add_error_handlers
from app.api.protection import VERSIONS, ApiVersion, Guard
from app.api.requests import RUN_ID_HEADER, RequestMiddleware
from app.api.v1 import (
    calendar,
    chat,
    documents,
    extensions,
    files,
    hooks,
    models,
    monitoring,
    session,
    system,
    work,
    workflows,
)
from app.api.v1 import records as record_routes
from app.api.v1 import runs as run_routes
from app.api.v1 import safety as safety_routes
from app.api.web import serve_web
from app.core.crashes import CrashReports
from app.core.database import Database
from app.core.providers import KeyRing
from app.core.sessions import SessionSigner
from app.core.settings import VERSION, SettingsStore
from app.repositories.documents import DocumentStore
from app.repositories.evaluation import EvaluationStore
from app.repositories.folders import FolderStore
from app.repositories.hooks import HookStore
from app.repositories.index import Index
from app.repositories.memories import MemoryStore
from app.repositories.records import RecordStore
from app.repositories.runs import RunStore
from app.repositories.safety import SafetyStore
from app.repositories.usage import UsageStore
from app.repositories.work import Job, WorkStore
from app.repositories.workflows import WorkflowStore
from app.services.answers import Answers
from app.services.assistants import Assistants
from app.services.chat import ChatService
from app.services.choices import Choices
from app.services.connections import Connections
from app.services.contradictions import Contradictions
from app.services.document_tools import DocumentTools
from app.services.emails import Emails
from app.services.evaluation import Evaluation
from app.services.extensions import Extensions
from app.services.files import FileService
from app.services.gateway import Gateway
from app.services.hooks import HookRunner
from app.services.jobs import JobRunner, LiveFeed, Report, Worker
from app.services.keeping import keep_tidy, send_reports
from app.services.knowledge import Knowledge
from app.services.leaving import Leaving, clear_exports
from app.services.meaning import Meaning
from app.services.meetings import Meetings
from app.services.memories import Memories
from app.services.monitoring import Monitoring
from app.services.quality import Quality
from app.services.retrieval import Retrieval
from app.services.router import EntryPoint
from app.services.routines import Routines
from app.services.runs import Runs
from app.services.safety import Safety
from app.services.schedules import write_briefing
from app.services.settings import follow_settings_file
from app.services.shield import Privacy
from app.services.slides import Slides
from app.services.triggers import Triggers
from app.services.uploads import UploadService
from app.services.workflows import Workflows


def create_app(
    store: SettingsStore, api_token: SecretStr, keys: KeyRing, web: Path | None = None
) -> FastAPI:
    database = Database(store.current.data_folder)
    crashes = CrashReports(store.current.data_folder)
    records = RecordStore(database)
    hook_store = HookStore(database)
    work_store, feed = WorkStore(database), LiveFeed()
    uploads = UploadService(store.current.data_folder, work_store, records, feed)
    usage = UsageStore(database)
    gateway = Gateway(store, keys, usage)
    safety = Safety(SafetyStore(database), records, store, usage, feed)
    gateway.privacy = Privacy(safety.store, safety.people)
    gateway.before_call = safety.before_call
    file_service = FileService(FolderStore(database), hook_store, store, safety)
    document_store, index = DocumentStore(database), Index(store.current.data_folder)
    meaning = Meaning(store.file.parent)
    knowledge = Knowledge(document_store, index, meaning, file_service, work_store, safety)
    retrieval, connections = Retrieval(knowledge, safety), Connections(index)
    contradictions = Contradictions(document_store, index, retrieval)
    quality = Quality(document_store, retrieval)
    reading = partial(DocumentTools, retrieval, connections, contradictions)
    memories = Memories(MemoryStore(database), records, gateway, contradictions, store, safety)
    workflow_store = WorkflowStore(database)
    own = Extensions(workflow_store, records, file_service, safety)
    assistants = Assistants(records, gateway, reading, memories, safety, own)
    entry = EntryPoint(workflow_store, records, gateway, own, assistants)
    replies = ChatService(records, store, entry)
    run_store = RunStore(database)
    meetings = Meetings(run_store, records, safety)
    recipes = {
        "meeting": meetings,
        "slides": Slides(retrieval, store, memories),
        "email": Emails(retrieval, memories, safety),
    }
    runs = Runs(run_store, work_store, gateway, feed, recipes, safety)  # type: ignore[arg-type]

    flows = Workflows(
        runs, work_store, records, file_service, gateway, own, assistants, safety, feed
    )
    file_service.plugin_folders = lambda: [
        Path(item.source["folder"]) for item in own.sets if item.kind == "plugin"
    ]
    evaluation = Evaluation(
        EvaluationStore(database), work_store, gateway, store, feed, own,
        lambda: knowledge.meaning, create_app,
    )  # fmt: skip
    triggers = Triggers(flows, workflow_store, records, hook_store)

    async def names_in_files() -> set[str]:
        found = await asyncio.to_thread(index.names, await retrieval.choice())
        return {name for kind, name, _ in found if kind == "person"}

    safety.remember, safety.keep_run = memories.tell, runs.keep_now
    safety.names_in_files = names_in_files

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
        "workflow": Worker(flows.work),
        "test": Worker(evaluation.work),
    }
    jobs = JobRunner(work_store, store, feed, workers, uploads.tidy)

    async def after_indexing(paths: Sequence[str]) -> None:
        await contradictions.look_in(paths)
        await quality.run_if_old()

    knowledge.start_jobs, knowledge.after_run = jobs.look_now, after_indexing
    runs.start_jobs, runs.cancel_job = jobs.look_now, jobs.cancel
    flows.start_jobs = jobs.look_now
    evaluation.start_jobs, evaluation.cancel_job = jobs.look_now, jobs.cancel

    tasks: list[asyncio.Task[None]] = []

    def start_all() -> None:
        """Start what works in the background."""
        works = (
            follow_settings_file(store),
            keep_tidy(records, store, usage, safety.store),
            send_reports(crashes, store),
            HookRunner(hook_store, store, triggers.hear).run(),
            jobs.run(),
            knowledge.watch(),
            memories.watch(),
            safety.watch(),
            own.watch(),
            triggers.watch(),
        )
        tasks.extend(asyncio.create_task(work) for work in works)

    async def stop_all() -> None:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, *replies.end_all(), return_exceptions=True)
        tasks.clear()
        await own.close_all()
        await gateway.saved()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(clear_exports, store.current.data_folder)
        await own.refresh()
        start_all()
        yield
        await stop_all()
        await safety.saved()
        uploads.close()
        knowledge.close()
        await database.close()

    # The normal FastAPI documentation page loads its files from the internet. This one does not.
    app = FastAPIOffline(title="Lumi", version=VERSION, redoc_url=None, lifespan=lifespan)
    app.state.settings_store = store
    app.state.records = records
    app.state.files = file_service
    app.state.knowledge = knowledge
    app.state.answers = Answers(retrieval, connections, contradictions, gateway, safety)
    app.state.contradictions = contradictions
    app.state.quality = quality
    app.state.hooks = hook_store
    app.state.work = work_store
    app.state.uploads = uploads
    app.state.jobs = jobs
    app.state.chat = replies
    app.state.assistants = assistants
    app.state.evaluation = evaluation
    app.state.runs = runs
    app.state.meetings = meetings
    app.state.memories = memories
    app.state.gateway = gateway
    app.state.safety = safety
    app.state.extensions = own
    app.state.entry = entry
    app.state.workflows = flows
    app.state.triggers = triggers
    app.state.routines = Routines(flows, records, gateway, own)
    app.state.monitoring = Monitoring(records, usage, run_store, work_store, store, crashes)
    app.state.leaving = Leaving(database, store, index, safety, stop_all, start_all)
    app.state.choices = Choices(gateway, store)

    async def close() -> None:
        """For commands that use the parts of Lumi without starting it."""
        await gateway.saved()
        knowledge.close()
        uploads.close()
        await database.close()

    app.state.close = close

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
        run_routes, safety_routes, extensions, workflows, monitoring,
    )  # fmt: skip
    for router in (module.router for module in routers):
        v1.include_router(router, dependencies=[Depends(require_session)])
    app.include_router(v1)
    if web:
        serve_web(app, web)
    return app
