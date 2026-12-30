"""Routes for the workflows: checking, simulating, running, comparing and sharing them.

A workflow is saved, deleted and brought back through /records, like a note.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Flows, Protection, Records, Sharing, Starters
from app.api.v1.safety import as_items
from app.core.errors import LumiError
from app.core.records import Workflow, every_step
from app.core.workflows import (
    ACTIONS,
    TESTS,
    Known,
    Problem,
    as_text,
    compare,
    describe_trigger,
    explain,
)
from app.repositories.runs import Run, RunStep
from app.schemas.records import VersionNumber
from app.schemas.workflows import (
    ActionItem,
    CardItem,
    CheckResponse,
    DescribeRequest,
    DescribeResponse,
    DifferenceItem,
    DifferencesResponse,
    FieldItem,
    FlowItem,
    FlowRunItem,
    FlowRunResponse,
    FlowRunsResponse,
    FlowsResponse,
    FlowStepItem,
    OptionsResponse,
    ProblemItem,
    ReceiveRequest,
    ReceiveResponse,
    RunRequest,
    SentenceItem,
    Shared,
    ToolChoice,
    TriggerItem,
    WorkflowRequest,
)
from app.services.gateway import as_dollars
from app.services.workflows import NO_CHANGE

router = APIRouter(tags=["workflows"])

LONGEST_VALUE = 4000


@router.get("/workflows")
async def list_workflows(workflows: Flows, starters: Starters) -> FlowsResponse:
    """List the workflows with what starts them, and how the last run went."""
    known = await workflows.known()
    problems, times = await starters.problems(), await starters.next_times()
    items = []
    for workflow in known.workflows.values():
        checked = await workflows.look_at(workflow, known)
        blocking = [item.text for item in checked.problems if not item.is_warning]
        last = await workflows.store.of_workflows(workflow.id, limit=1)
        items.append(
            FlowItem(
                id=workflow.id,
                title=workflow.title,
                description=workflow.description,
                version=workflow.version,
                updated_at=workflow.updated_at,
                steps=len([*every_step(workflow.steps)]),
                is_tested=checked.is_tested,
                problem=blocking[0] if blocking else "",
                triggers=_triggers(workflow, known, problems),
                next_at=times.get(workflow.id),
                last_run=_run(last[0]) if last else None,
            )
        )
    return FlowsResponse(workflows=items)


@router.get("/workflows/options")
async def list_options(workflows: Flows) -> OptionsResponse:
    """Say what a step can be made of: assistants, actions and tools."""
    known, extensions = await workflows.known(), workflows.extensions
    return OptionsResponse(
        assistants={**known.assistants},
        actions=[
            ActionItem(
                name=name,
                title=item.title,
                fields=[FieldItem.model_validate(field) for field in item.fields],
                gives=item.gives,
            )
            for name, item in ACTIONS.items()
        ],
        tools=[
            ToolChoice(
                name=name,
                title=tool.title,
                needed=[*tool.needed],
                fields=[*extensions.find(name)[1]["form"]["properties"]],
                problem=tool.problem,
            )
            for name, tool in known.tools.items()
        ],
        tests={str(name): words for name, words in TESTS.items()},
    )


@router.post("/workflows/check")
async def check_workflow(body: WorkflowRequest, workflows: Flows) -> CheckResponse:
    """Find mistakes in a workflow that need not be saved, and say in words what it does."""
    known = await workflows.known()
    checked = await workflows.look_at(body.workflow, known)
    return CheckResponse(
        problems=_problems(checked.problems),
        sentences=_sentences(body.workflow, known),
        triggers=_triggers(body.workflow, known, {}),
        is_tested=checked.is_tested,
    )


@router.post("/workflows/describe")
async def describe_workflow(body: DescribeRequest, routines: Sharing) -> DescribeResponse:
    """Make a workflow from a sentence. It is a draft, and nothing is saved."""
    draft = await routines.describe(body.text, body.zone, body.workflow)
    return DescribeResponse(workflow=draft.workflow, problems=_problems(draft.problems))


@router.get("/workflows/{workflow_id}/compare")
async def compare_versions(
    workflow_id: UUID, one: VersionNumber, two: VersionNumber, workflows: Flows, records: Records
) -> DifferencesResponse:
    """Say what is different between two saved versions, step by step."""
    await workflows.get(workflow_id)
    old = await records.get_version(workflow_id, one)
    new = await records.get_version(workflow_id, two)
    assert isinstance(old, Workflow) and isinstance(new, Workflow)
    found = compare(old, new, await workflows.known())
    return DifferencesResponse(items=[DifferenceItem.model_validate(item) for item in found])


@router.get("/workflows/{workflow_id}/share")
async def share_workflow(workflow_id: UUID, routines: Sharing) -> Shared:
    """Return a workflow as a file for somebody else, without folders of this computer."""
    return await routines.share(workflow_id)


@router.post("/workflows/receive")
async def receive_workflow(
    body: ReceiveRequest, routines: Sharing, workflows: Flows
) -> ReceiveResponse:
    """Look at a shared workflow, or save it. It arrives switched off."""
    arrived = await routines.receive(body.shared, body.zone, body.save_id)
    known = await workflows.known()
    return ReceiveResponse(
        workflow=arrived.workflow,
        others=[item.title for item in arrived.others],
        assistants=arrived.assistants,
        sentences=_sentences(arrived.workflow, known),
        problems=_problems(arrived.problems),
        warnings=arrived.warnings,
        missing=arrived.missing,
    )


# Runs


@router.post("/workflow-runs")
async def start_run(body: RunRequest, workflows: Flows) -> FlowRunItem:
    """Simulate a workflow, or run it. Only a saved one that was simulated can really run."""
    workflow = body.workflow if body.is_dry else None
    if workflow is None:
        if body.workflow_id is None:
            raise LumiError("Save the workflow first. Without that it can only be simulated.")
        workflow = await workflows.get(body.workflow_id)
    run = await workflows.start(
        workflow, body.save_id, None, body.values, body.is_dry, ask_models=body.ask_models
    )
    return _run(run)


@router.get("/workflow-runs")
async def list_flow_runs(
    workflows: Flows,
    workflow_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> FlowRunsResponse:
    """List the runs, the newest first."""
    found = await workflows.store.of_workflows(workflow_id, limit=limit + 1)
    runs = []
    for run in found[:limit]:
        steps = await workflows.store.steps(run.id)
        runs.append(_run(await workflows.runs.as_it_is(run), steps))
    return FlowRunsResponse(runs=runs, has_more=len(found) > limit)


@router.get("/workflow-runs/{run_id}")
async def show_flow_run(run_id: UUID, workflows: Flows, safety: Protection) -> FlowRunResponse:
    """Show a run with the result of each step."""
    run = await workflows.show(run_id)
    steps = await workflows.store.steps(run_id)
    did = await safety.store.of_source(run_id)
    is_over = run.finished_at is not None
    said_no = bool((run.result or {}).get("said_no"))
    return FlowRunResponse(
        run=_run(run, steps),
        steps=[_step(step) for step in steps],
        asks=as_items([item for item in did if item.status == "waiting"]),
        can_undo=is_over
        and any(
            item.status == "done" and item.made and item.content["do"] not in NO_CHANGE
            for item in did
        ),
        can_resume=run.status in ("failed", "stopped") and not said_no,
    )


@router.post("/workflow-runs/{run_id}/stop")
async def stop_flow_run(run_id: UUID, workflows: Flows) -> FlowRunItem:
    return _run(await workflows.stop(run_id))


@router.post("/workflow-runs/{run_id}/resume")
async def resume_flow_run(run_id: UUID, workflows: Flows) -> FlowRunItem:
    """Go on with a run that failed or was stopped. Finished steps are not done again."""
    return _run(await workflows.resume(run_id))


@router.post("/workflow-runs/{run_id}/undo")
async def undo_flow_run(run_id: UUID, workflows: Flows) -> FlowRunItem:
    """Take back what a run did, the newest change first."""
    return _run(await workflows.undo(run_id))


def _triggers(
    workflow: Workflow, known: Known, problems: dict[tuple[UUID, str], str]
) -> list[TriggerItem]:
    return [
        TriggerItem(
            id=item.id,
            kind=item.kind,
            text=describe_trigger(item, known),
            is_on=item.is_on,
            problem=problems.get((workflow.id, item.id), ""),
        )
        for item in workflow.triggers
    ]


def _problems(found: list[Problem]) -> list[ProblemItem]:
    return [ProblemItem.model_validate(item) for item in found]


def _sentences(workflow: Workflow, known: Known) -> list[SentenceItem]:
    return [SentenceItem.model_validate(item) for item in explain(workflow, known)]


def _run(run: Run, steps: list[RunStep] | None = None) -> FlowRunItem:
    result = run.result or {}
    return FlowRunItem(
        id=run.id,
        workflow_id=run.input["workflow"],
        title=run.title,
        version=run.input["version"],
        trigger=run.input["trigger"],
        is_dry=run.settings["dry"],
        status=run.status,
        problem=run.problem,
        value=result.get("value", ""),
        undone=result.get("undone", []),
        left=result.get("left", []),
        usd=as_dollars(sum(step.cost for step in steps or [])),
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


def _step(step: RunStep) -> FlowStepItem:
    output: dict[str, Any] = step.output if isinstance(step.output, dict) else {}
    *outside, own = step.key.split("/")
    _, _, number = outside[-1].partition("#") if outside else ("", "", "")
    value = as_text(output.get("value", ""))
    return FlowStepItem(
        key=step.key,
        step=own,
        depth=len(outside),
        round=int(number or 0),
        title=step.title,
        status=step.status,
        tries=step.tries,
        problem=step.problem,
        value=f"{value[:LONGEST_VALUE]}…" if len(value) > LONGEST_VALUE else value,
        cards=[
            CardItem(done=done, title=title, detail=detail)
            for done, title, detail in output.get("cards", [])
        ],
        ms=step.ms,
        model=step.model,
        usd=as_dollars(step.cost),
    )
