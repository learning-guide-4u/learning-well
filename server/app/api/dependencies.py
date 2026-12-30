"""What the routes share: the access check, the settings, and the parts of Lumi that do the work."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.sessions import Session, SessionSigner
from app.core.settings import SettingsStore
from app.repositories.hooks import HookStore
from app.repositories.records import RecordStore
from app.repositories.work import WorkStore
from app.services.answers import Answers
from app.services.chat import ChatService
from app.services.choices import Choices
from app.services.contradictions import Contradictions
from app.services.evaluation import Evaluation
from app.services.extensions import Extensions
from app.services.files import FileService
from app.services.gateway import Gateway
from app.services.jobs import JobRunner
from app.services.knowledge import Knowledge
from app.services.leaving import Leaving
from app.services.meetings import Meetings
from app.services.memories import Memories
from app.services.monitoring import Monitoring
from app.services.quality import Quality
from app.services.router import EntryPoint
from app.services.routines import Routines
from app.services.runs import Runs
from app.services.safety import Safety
from app.services.triggers import Triggers
from app.services.uploads import UploadService
from app.services.workflows import Workflows

_bearer = HTTPBearer(auto_error=False, description="The access_token from POST /api/v1/session")


def get_signer(request: Request) -> SessionSigner:
    signer: SessionSigner = request.app.state.session_signer
    return signer


Signer = Annotated[SessionSigner, Depends(get_signer)]


def require_session(
    signer: Signer, sent: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Session:
    """Refuse the request unless it carries a session that Lumi signed and that has not ended."""
    return signer.check(sent.credentials if sent else "")


CurrentSession = Annotated[Session, Depends(require_session)]


def get_settings_store(request: Request) -> SettingsStore:
    store: SettingsStore = request.app.state.settings_store
    return store


Store = Annotated[SettingsStore, Depends(get_settings_store)]


def get_records(request: Request) -> RecordStore:
    records: RecordStore = request.app.state.records
    return records


Records = Annotated[RecordStore, Depends(get_records)]


def get_files(request: Request) -> FileService:
    files: FileService = request.app.state.files
    return files


Files = Annotated[FileService, Depends(get_files)]


def get_hooks(request: Request) -> HookStore:
    hooks: HookStore = request.app.state.hooks
    return hooks


Hooks = Annotated[HookStore, Depends(get_hooks)]


def get_work(request: Request) -> WorkStore:
    work: WorkStore = request.app.state.work
    return work


Work = Annotated[WorkStore, Depends(get_work)]


def get_jobs(request: Request) -> JobRunner:
    jobs: JobRunner = request.app.state.jobs
    return jobs


Jobs = Annotated[JobRunner, Depends(get_jobs)]


def get_uploads(request: Request) -> UploadService:
    uploads: UploadService = request.app.state.uploads
    return uploads


Uploads = Annotated[UploadService, Depends(get_uploads)]


def get_chat(request: Request) -> ChatService:
    chat: ChatService = request.app.state.chat
    return chat


Chat = Annotated[ChatService, Depends(get_chat)]


def get_models(request: Request) -> Gateway:
    gateway: Gateway = request.app.state.gateway
    return gateway


Models = Annotated[Gateway, Depends(get_models)]


def get_choices(request: Request) -> Choices:
    choices: Choices = request.app.state.choices
    return choices


ModelChoices = Annotated[Choices, Depends(get_choices)]


def get_knowledge(request: Request) -> Knowledge:
    knowledge: Knowledge = request.app.state.knowledge
    return knowledge


Documents = Annotated[Knowledge, Depends(get_knowledge)]


def get_answers(request: Request) -> Answers:
    answers: Answers = request.app.state.answers
    return answers


DocumentAnswers = Annotated[Answers, Depends(get_answers)]


def get_contradictions(request: Request) -> Contradictions:
    contradictions: Contradictions = request.app.state.contradictions
    return contradictions


Disagreements = Annotated[Contradictions, Depends(get_contradictions)]


def get_quality(request: Request) -> Quality:
    quality: Quality = request.app.state.quality
    return quality


SearchQuality = Annotated[Quality, Depends(get_quality)]


def get_runs(request: Request) -> Runs:
    runs: Runs = request.app.state.runs
    return runs


AssistantRuns = Annotated[Runs, Depends(get_runs)]


def get_meetings(request: Request) -> Meetings:
    meetings: Meetings = request.app.state.meetings
    return meetings


MeetingNotes = Annotated[Meetings, Depends(get_meetings)]


def get_memories(request: Request) -> Memories:
    memories: Memories = request.app.state.memories
    return memories


Remembered = Annotated[Memories, Depends(get_memories)]


def get_safety(request: Request) -> Safety:
    safety: Safety = request.app.state.safety
    return safety


Protection = Annotated[Safety, Depends(get_safety)]


def get_leaving(request: Request) -> Leaving:
    leaving: Leaving = request.app.state.leaving
    return leaving


Leave = Annotated[Leaving, Depends(get_leaving)]


def get_extensions(request: Request) -> Extensions:
    extensions: Extensions = request.app.state.extensions
    return extensions


Extended = Annotated[Extensions, Depends(get_extensions)]


def get_entry(request: Request) -> EntryPoint:
    entry: EntryPoint = request.app.state.entry
    return entry


Entry = Annotated[EntryPoint, Depends(get_entry)]


def get_workflows(request: Request) -> Workflows:
    workflows: Workflows = request.app.state.workflows
    return workflows


Flows = Annotated[Workflows, Depends(get_workflows)]


def get_triggers(request: Request) -> Triggers:
    triggers: Triggers = request.app.state.triggers
    return triggers


Starters = Annotated[Triggers, Depends(get_triggers)]


def get_monitoring(request: Request) -> Monitoring:
    monitoring: Monitoring = request.app.state.monitoring
    return monitoring


Monitor = Annotated[Monitoring, Depends(get_monitoring)]


def get_evaluation(request: Request) -> Evaluation:
    evaluation: Evaluation = request.app.state.evaluation
    return evaluation


Testing = Annotated[Evaluation, Depends(get_evaluation)]


def get_routines(request: Request) -> Routines:
    routines: Routines = request.app.state.routines
    return routines


Sharing = Annotated[Routines, Depends(get_routines)]
