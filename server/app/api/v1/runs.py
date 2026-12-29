"""Routes for the assistants that work in several steps, their runs, and the memories."""

import json
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import AssistantRuns, MeetingNotes, Remembered, Store
from app.core.errors import LumiError
from app.repositories.runs import Run, RunKind, RunStep
from app.schemas.runs import (
    AgainRequest,
    ChangeMemoryRequest,
    CleanedResponse,
    CompareResponse,
    DecideMemoryRequest,
    DraftRequest,
    EmailRequest,
    LineItem,
    MeetingRequest,
    MeetingsResponse,
    MemoriesResponse,
    MemoryItem,
    NewMemoryRequest,
    PairItem,
    RunItem,
    RunResponse,
    RunsResponse,
    SlidesRequest,
    StartResponse,
    StepItem,
    WhyResponse,
)
from app.services.emails import read_message
from app.services.gateway import as_dollars
from app.services.meetings import meeting_key

router = APIRouter(tags=["assistants"])

STATES = ("active", "conflict", "merged", "dropped")


# Start an assistant


@router.post("/meetings")
async def read_meeting(body: MeetingRequest, runs: AssistantRuns) -> StartResponse:
    """Work out the notes of a meeting. The same transcript is worked on only once."""
    title = body.title.strip() or f"Meeting on {body.day}"
    given = {"text": body.text, "day": body.day.isoformat()}
    run = Run("meeting", title, given, {"checks": 1}, body.save_id, key=meeting_key(body.text))
    return await _start(run, runs)


@router.get("/meetings")
async def show_meetings(meetings: MeetingNotes) -> MeetingsResponse:
    """What comes up in many meetings, and the promises that are still open."""
    return MeetingsResponse(**await meetings.overview())


@router.post("/slides")
async def make_slides(body: SlidesRequest, runs: AssistantRuns) -> StartResponse:
    """Make a presentation as one HTML file."""
    given = body.model_dump(include={"topic", "text", "use_documents", "count"})
    settings = {"checks": 1, "template": body.template, "wish": body.wish}
    return await _start(Run("slides", body.topic[:200], given, settings, body.save_id), runs)


@router.post("/emails")
async def draft_email(body: EmailRequest, runs: AssistantRuns) -> StartResponse:
    """Prepare the answer to a message. It is a draft, and nothing is ever sent."""
    message = read_message(body.text)
    title = message["subject"] or " ".join(message["text"].split())[:80] or "A message"
    given = {"text": body.text, "use_documents": body.use_documents}
    settings = {"checks": 1, "wish": body.wish}
    return await _start(Run("email", title[:200], given, settings, body.save_id), runs)


# Runs


@router.get("/runs")
async def list_runs(
    runs: AssistantRuns,
    kind: RunKind | None = None,
    only_main: bool = False,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RunsResponse:
    """List runs, the newest first."""
    found, total = await runs.store.runs(kind, only_main, offset, limit)
    return RunsResponse(runs=[_item(await runs.as_it_is(run)) for run in found], total=total)


@router.get("/runs/compare")
async def compare_runs(one: UUID, two: UUID, runs: AssistantRuns) -> CompareResponse:
    """Put two runs of the same assistant side by side."""
    found = await runs.compare(one, two)
    return CompareResponse(
        one=_item(found.one),
        two=_item(found.two),
        steps=[
            PairItem(
                title=pair.title,
                one=_step(pair.one) if pair.one else None,
                two=_step(pair.two) if pair.two else None,
                result=pair.result,  # type: ignore[arg-type]
            )
            for pair in found.steps
        ],
        first=[LineItem.model_validate(line) for line in found.first],
        second=[LineItem.model_validate(line) for line in found.second],
        changed=found.changed,
        new=found.new,
        gone=found.gone,
    )


@router.get("/runs/{run_id}")
async def show_run(run_id: UUID, runs: AssistantRuns) -> RunResponse:
    """Show a run with its steps and what came out so far."""
    run = await runs.get(run_id)
    steps = await runs.store.steps(run_id)
    return RunResponse(
        run=_item(run),
        steps=[_step(step) for step in steps],
        given=str(run.input["text"] or run.input.get("topic", ""))[:400],
        result=run.result,
        family=[_item(await runs.as_it_is(item)) for item in await runs.store.family(run.root_id)],
        usd=as_dollars(sum(step.cost for step in steps)),
        ms=sum(step.ms for step in steps),
    )


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: UUID, runs: AssistantRuns) -> RunItem:
    """Go on with a run that failed or was stopped. Finished steps are not done again."""
    return _item(await runs.resume(run_id))


@router.post("/runs/{run_id}/again")
async def run_again(run_id: UUID, body: AgainRequest, runs: AssistantRuns) -> RunItem:
    """Replay a run from the start, or branch off at a step, perhaps with other settings."""
    changes = body.changes.model_dump(exclude_none=True)
    return _item(await runs.again(run_id, body.save_id, changes, body.from_step))


@router.post("/runs/{run_id}/stop")
async def stop_run(run_id: UUID, runs: AssistantRuns) -> RunItem:
    return _item(await runs.stop(run_id))


@router.post("/runs/{run_id}/keep")
async def keep_run(run_id: UUID, runs: AssistantRuns) -> RunItem:
    """Make a replay the main result. Only then are its tasks added."""
    return _item(await runs.keep(run_id))


@router.put("/runs/{run_id}/draft", status_code=204)
async def save_draft(run_id: UUID, body: DraftRequest, runs: AssistantRuns) -> None:
    """Save what the user has changed in the draft of an email."""
    run = await runs.get(run_id)
    if run.kind != "email" or not run.result or not run.result["draft"]:
        raise LumiError("This run has no draft.")
    draft = {**run.result["draft"], "subject": body.subject, "text": body.text}
    await runs.store.change(run_id, result={**run.result, "draft": draft})


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: UUID, runs: AssistantRuns) -> None:
    """Delete a run for good. If it is the main one, its replays go too. Its tasks stay."""
    await runs.remove(run_id)


# Memories


@router.get("/memories")
async def list_memories(
    memories: Remembered,
    settings: Store,
    q: Annotated[str, Query(max_length=200)] = "",
    state: Annotated[
        list[Literal["active", "conflict", "merged", "dropped"]] | None, Query()
    ] = None,
) -> MemoriesResponse:
    """List what Lumi remembers about the user, conflicts first."""
    everything = await memories.overview(q, STATES)
    counts = {name: sum(item.memory.state == name for item in everything) for name in STATES}
    return MemoriesResponse(
        items=[
            MemoryItem(**vars(item))
            for item in everything
            if item.memory.state in (state or STATES)
        ],
        counts=counts,
        is_learning=settings.current.learn_from_chats,
    )


@router.post("/memories")
async def add_memory(body: NewMemoryRequest, memories: Remembered) -> UUID:
    """Tell Lumi a fact. If it was known already, it only becomes surer."""
    memory, _ = await memories.tell(body.text, "", None, "", str(body.save_id))
    return memory.id


@router.post("/memories/clean")
async def clean_memories(memories: Remembered) -> CleanedResponse:
    """Merge what says the same, drop what is over, and look for conflicts."""
    return CleanedResponse.model_validate(await memories.clean())


@router.get("/memories/{memory_id}")
async def explain_memory(memory_id: UUID, memories: Remembered) -> WhyResponse:
    """Answer "why do you know this?"."""
    return WhyResponse.model_validate(await memories.why(memory_id))


@router.patch("/memories/{memory_id}", status_code=204)
async def change_memory(memory_id: UUID, body: ChangeMemoryRequest, memories: Remembered) -> None:
    """Correct a memory."""
    await memories.change(memory_id, body.base_version, body.text, str(body.save_id))


@router.post("/memories/{memory_id}/decide", status_code=204)
async def decide_memory(memory_id: UUID, body: DecideMemoryRequest, memories: Remembered) -> None:
    """End a conflict, or use a memory again that was merged or dropped."""
    if body.keep == "back":
        await memories.bring_back(memory_id)
    else:
        await memories.decide(memory_id, body.keep)


@router.delete("/memories/{memory_id}", status_code=204)
async def forget_memory(memory_id: UUID, memories: Remembered) -> None:
    """Forget something for good. Lumi does not learn it again from the same words."""
    await memories.forget(memory_id)


async def _start(run: Run, runs: AssistantRuns) -> StartResponse:
    started = await runs.start(run)
    return StartResponse(run=_item(started), is_known=started.id != run.id)


def _item(run: Run) -> RunItem:
    item = RunItem.model_validate(run)
    item.about = _about(run)
    return item


def _about(run: Run) -> str:
    if (result := run.result) is None:
        return ""
    if run.kind == "slides":
        return _count(len(result["slides"]), "slide")
    if run.kind == "email":
        needs_reply = not result["draft"] or result["draft"]["needs_reply"]
        return ", ".join(filter(None, [result["from"], "" if needs_reply else "no reply needed"]))
    day = date.fromisoformat(result["day"])
    length = f"{result['minutes']} min" if result["minutes"] else ""
    people = _count(len(result["people"]), "person", "people") if result["people"] else ""
    return ", ".join(filter(None, [f"{day.day} {day:%b %Y}", length, people]))


def _count(number: int, one: str, many: str = "") -> str:
    return f"{number} {one if number == 1 else many or f'{one}s'}"


def _step(step: RunStep) -> StepItem:
    item = StepItem.model_validate(step)
    item.usd = as_dollars(step.cost)
    item.made = _made(step.output)
    return item


def _made(output: Any) -> str:
    if output is None:
        return ""
    if isinstance(output, dict):  # The page itself is shown elsewhere.
        output = {name: value for name, value in output.items() if name != "html"}
    text = json.dumps(output, ensure_ascii=False, indent=1)
    return f"{text[:800]}…" if len(text) > 800 else text
