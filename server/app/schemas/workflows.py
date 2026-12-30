"""Request and response shapes for the workflows and their runs."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from app.core.records import OwnAssistant, Text, Workflow, Zone
from app.repositories.runs import RunStatus, StepStatus
from app.schemas.models import Usd
from app.schemas.safety import OperationItem


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProblemItem(_Item):
    text: str
    step: str
    """The id of the step or the trigger. Empty if it is about the whole workflow."""
    field: str
    is_warning: bool


class SentenceItem(_Item):
    step: str
    number: str
    text: str


class TriggerItem(BaseModel):
    id: str
    kind: str
    text: str
    is_on: bool
    problem: str = ""


class FlowRunItem(BaseModel):
    id: UUID
    workflow_id: UUID
    title: str
    version: int
    trigger: dict[str, str]
    is_dry: bool
    status: RunStatus
    problem: str
    value: str
    """What came out at the end."""
    undone: list[str]
    left: list[str]
    """What could not be taken back."""
    usd: Usd = Decimal(0)
    created_at: datetime
    finished_at: datetime | None


class FlowItem(BaseModel):
    id: UUID
    title: str
    description: str
    version: int
    updated_at: datetime
    steps: int
    is_tested: bool
    """Exactly this version was simulated, so it may run."""
    problem: str
    """The first thing that keeps it from running."""
    triggers: list[TriggerItem]
    next_at: datetime | None
    last_run: FlowRunItem | None


class FlowsResponse(BaseModel):
    workflows: list[FlowItem]


class FieldItem(_Item):
    name: str
    label: str
    is_needed: bool
    hint: str


class ActionItem(BaseModel):
    name: str
    title: str
    fields: list[FieldItem]
    gives: str


class ToolChoice(BaseModel):
    name: str
    title: str
    needed: list[str]
    fields: list[str]
    problem: str


class OptionsResponse(BaseModel):
    """What a step can be made of, on this computer."""

    assistants: dict[str, str]
    actions: list[ActionItem]
    tools: list[ToolChoice]
    tests: dict[str, str]


class WorkflowRequest(_Request):
    workflow: Workflow


class CheckResponse(BaseModel):
    problems: list[ProblemItem]
    sentences: list[SentenceItem]
    """What it will do, in plain words."""
    triggers: list[TriggerItem]
    is_tested: bool


class DescribeRequest(_Request):
    text: Annotated[Text, Field(min_length=1, max_length=4000)]
    zone: Zone = "UTC"
    workflow: Workflow | None = None
    """Change this one instead of making a new one."""


class DescribeResponse(BaseModel):
    workflow: Workflow
    problems: list[ProblemItem]


class DifferenceItem(_Item):
    change: Literal["added", "removed", "changed", "moved"]
    what: Literal["step", "trigger", "workflow"]
    title: str
    before: str
    after: str
    step: str


class DifferencesResponse(BaseModel):
    items: list[DifferenceItem]


class RunRequest(_Request):
    save_id: UUID
    """Make a new one for each run and repeat it for a retry. It becomes the id of the run."""
    workflow_id: UUID | None = None
    workflow: Workflow | None = None
    """Only for a simulation: a workflow as it is on the screen, not saved yet."""
    is_dry: bool = False
    ask_models: bool = True
    """In a simulation, really ask the models. Without that it costs nothing."""
    values: dict[str, Annotated[Text, Field(max_length=10_000)]] = Field(
        default_factory=dict, max_length=50
    )


class FlowRunsResponse(BaseModel):
    runs: list[FlowRunItem]
    has_more: bool


class CardItem(BaseModel):
    done: str
    title: str
    detail: str


class FlowStepItem(BaseModel):
    key: str
    step: str
    """The id of the step in the workflow."""
    depth: int
    round: int
    """Which round of a loop it was in. 0 outside of loops."""
    title: str
    status: StepStatus
    tries: int
    problem: str
    value: str
    cards: list[CardItem]
    ms: int
    model: str
    usd: Usd


class FlowRunResponse(BaseModel):
    run: FlowRunItem
    steps: list[FlowStepItem]
    asks: list[OperationItem]
    """What waits for an answer of the user now."""
    can_undo: bool
    can_resume: bool


class ReceiveRequest(_Request):
    shared: dict[str, JsonValue]
    zone: Zone = "UTC"
    save_id: UUID | None = None
    """Without it, Lumi only says what would arrive."""


class ReceiveResponse(BaseModel):
    workflow: Workflow
    others: list[str]
    assistants: list[OwnAssistant]
    sentences: list[SentenceItem]
    problems: list[ProblemItem]
    warnings: list[str]
    missing: list[str]


type Shared = dict[str, Any]
