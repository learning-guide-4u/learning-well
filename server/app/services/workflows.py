"""Runs the workflows of the user, also as a simulation.

A run goes through the steps from the top. What a step made is saved as soon as it is ready. After a
restart, or after days of waiting for an answer, the run starts from the top again and takes the
finished steps from there. So nothing is done twice, and no program has to wait meanwhile.

If a step fails:
- A problem that can go away by itself is tried again, twice, after a wait.
- After that, what the earlier steps did is taken back, the newest first. What cannot be taken back
  is named. The user can also choose to keep everything.

Every change goes through the gate in safety.py, with the run as its source.
"""

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
from time import monotonic
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import (
    Action,
    ActionStep,
    ApprovalStep,
    AssistantStep,
    CallStep,
    ConditionStep,
    LoopStep,
    Message,
    Moment,
    ParallelStep,
    Priority,
    Record,
    Role,
    Step,
    Task,
    TaskStatus,
    VariableStep,
    Workflow,
    load_record,
    new_record,
    save_record,
)
from app.core.workflows import (
    MOST_ITEMS,
    TESTS,
    VARIABLE,
    Known,
    Problem,
    as_list,
    as_text,
    check,
    digest,
    fill,
    holds,
    name_step,
    now_values,
    read_when,
    show,
    value_of,
)
from app.repositories.records import NotFoundError, Query, RecordStore, Sort
from app.repositories.runs import Run, RunStep
from app.repositories.safety import Operation
from app.repositories.work import Job, WorkStore
from app.services.assistants import Assistants, wording
from app.services.calendar import read_calendar
from app.services.chat import Turn
from app.services.extensions import Extensions
from app.services.files import FileService
from app.services.gateway import Call, Gateway
from app.services.jobs import LiveFeed, Report
from app.services.readers import read_document
from app.services.runs import MOST_RUN_TRIES, Runs, data, explain_problem
from app.services.safety import Acting, HeldError, Safety, as_content
from app.services.shield import cut_orders

MOST_DONE = 500
"""So many steps one run may do, all rounds of its loops together."""
LONG_VALUE = 120
LONGEST_FILE = 40_000
MOST_FILE_BYTES = 20_000_000
OPEN = ("waiting", "running", "asking")
NO_CHANGE = ("go_on", "read", "spend")

logger = logging.getLogger(__name__)


class _Asks(Exception):  # noqa: N818
    """The run has to wait for the user."""


class _Stopped(Exception):  # noqa: N818
    """The user does not want the run to go on."""


class _Failed(Exception):  # noqa: N818
    def __init__(self, title: str, problem: str, is_temporary: bool) -> None:
        self.title, self.problem, self.is_temporary = title, problem, is_temporary
        super().__init__(problem)


@dataclass(frozen=True)
class Checked:
    problems: list[Problem]
    code: str
    is_tested: bool
    """Exactly this workflow was simulated to its end."""


class Workflows:
    def __init__(
        self,
        runs: Runs,
        work: WorkStore,
        records: RecordStore,
        files: FileService,
        gateway: Gateway,
        extensions: Extensions,
        assistants: Assistants,
        safety: Safety,
        feed: LiveFeed,
    ) -> None:
        self.runs, self.store, self.jobs = runs, runs.store, work
        self.records, self.files, self.gateway = records, files, gateway
        self.extensions, self.assistants = extensions, assistants
        self.safety, self._feed = safety, feed
        self.start_jobs: Callable[[], None] = lambda: None

    # Checking

    async def known(self) -> Known:
        """What there is on this computer now, for the check and for names."""
        await self.extensions.refresh()
        gate = await self.files.gate()

        def folder_problem(folder: str) -> str:
            try:
                gate.check(folder)
            except LumiError as error:
                return str(error)
            return ""

        workflows = {item.id: item for item in await self.all()}
        tools = self.extensions.known_tools()
        return Known(self.extensions.assistants(), tools, workflows, folder_problem)

    async def all(self) -> list[Workflow]:
        page = await self.records.find(
            Query(kinds=("workflow",), sort=Sort.TITLE, descending=False, limit=500)
        )
        return [item.record for item in page.items if isinstance(item.record, Workflow)]

    async def get(self, workflow_id: UUID) -> Workflow:
        found = await self.records.get(workflow_id)
        if not isinstance(found, Workflow):
            raise NotFoundError("This workflow does not exist.")
        return found

    async def look_at(self, workflow: Workflow, known: Known | None = None) -> Checked:
        known = known or await self.known()
        problems = await asyncio.to_thread(check, workflow, known)
        code = digest(workflow, known)
        last = await self.store.with_key("workflow", f"dry {code}")
        return Checked(problems, code, last is not None and last.status == "done")

    # What the user can do

    async def start(
        self,
        workflow: Workflow,
        run_id: UUID,
        trigger: Mapping[str, str] | None = None,
        values: Mapping[str, str] | None = None,
        is_dry: bool = False,
        depth: int = 0,
        ask_models: bool = True,
    ) -> Run:
        """Begin a run. A repeated request gives the run from then."""
        try:
            return await self.store.run(run_id)
        except NotFoundError:
            pass
        seen = await self.look_at(workflow)
        triggers = {item.id for item in workflow.triggers}
        wrong = [p for p in seen.problems if not p.is_warning and p.step not in triggers]
        if wrong:
            raise LumiError(f"This workflow cannot run yet. {wrong[0].text}")
        is_dry = is_dry or self.safety.is_dry
        if not is_dry and not seen.is_tested:
            raise LumiError("Simulate this workflow first. A changed one needs a new simulation.")
        if unknown := (values or {}).keys() - workflow.variables.keys():
            raise LumiError(f"This workflow has no variable {sorted(unknown)[0]}.")
        run = Run(
            "workflow",
            workflow.title,
            {
                "workflow": str(workflow.id),
                "version": workflow.version,
                "definition": save_record(workflow),
                "trigger": {"kind": "hand"} | dict(trigger or {}),
                "values": dict(values or {}),
            },
            {"dry": is_dry, "depth": depth, "ask_models": ask_models},
            run_id,
            run_id,
            f"dry {seen.code}" if is_dry else "",
        )
        await self.store.add(run)
        return await self._queue(run)

    async def show(self, run_id: UUID) -> Run:
        run = await self.store.run(run_id)
        if run.kind != "workflow":
            raise NotFoundError("This run does not exist.")
        return await self.runs.as_it_is(run)

    async def resume(self, run_id: UUID) -> Run:
        """Go on with a run. Finished steps are not done again."""
        run = await self.show(run_id)
        if run.status in OPEN:
            return run
        if run.status not in ("failed", "stopped") or (run.result or {}).get("said_no"):
            raise LumiError("This run cannot go on. Start the workflow again.")
        return await self._queue(run)

    async def stop(self, run_id: UUID) -> Run:
        run = await self.show(run_id)
        if run.status not in OPEN:
            return run
        if run.status != "asking" and run.job_id:
            await self.runs.cancel_job(run.job_id)
        run = await self.store.run(run_id)
        if run.status in OPEN:  # Otherwise it has come to its end just now.
            await self.store.change(
                run_id, status="stopped", problem="You have stopped it.",
                finished_at=datetime.now(UTC),
            )  # fmt: skip
            await self.store.reset_steps(run_id)
            await self._withdraw(run)
        self._tell(run)
        return await self.show(run_id)

    async def undo(self, run_id: UUID) -> Run:
        """Take back what a finished run did."""
        run = await self.show(run_id)
        if run.status in OPEN:
            raise LumiError("This run is still under way. Stop it first.")
        undone, left = await self._take_back(run)
        if not undone:
            raise LumiError("There is nothing that can be taken back.")
        result = (run.result or {}) | {"undone": undone, "left": left}
        await self.store.change(run_id, status="undone", result=result)
        self._tell(run)
        return await self.show(run_id)

    # The work in the background

    async def work(self, job: Job, report: Report) -> str:
        """Do all steps that can be done now. A job calls this, again after a crash."""
        run = await self.store.run(UUID(job.content["run"]))
        if run.status not in OPEN or run.job_id != job.id:
            return "It was stopped before."
        if run.status == "asking":  # Lumi ended right after the question. The answer goes on.
            return "It waits for your answer."
        flow = _Flow(self, run, await self.store.steps(run.id))
        await flow.after_crash()
        await self.store.reset_steps(run.id)
        await self.store.change(run.id, status="running", problem="")
        self._tell(run)
        now = datetime.now(UTC)
        try:
            result = {"value": as_text(await flow.go())[:20_000]}
            await self.store.change(
                run.id, status="done", result=result, finished_at=datetime.now(UTC)
            )
            said = "Finished."
        except _Asks:
            await self.store.change(run.id, status="asking")
            said = "It waits for your answer."
        except _Stopped as stop:
            await self._withdraw(run)
            await self.store.change(
                run.id, status="stopped", problem=str(stop), result={"said_no": True},
                finished_at=now,
            )  # fmt: skip
            said = str(stop)
        except _Failed as failed:
            problem = f"{failed.title}: {failed.problem}"
            if failed.is_temporary and job.tries < MOST_RUN_TRIES:
                again = f"{problem} Lumi tries it again."
                await self.store.change(run.id, status="waiting", problem=again)
                raise LumiError(problem) from None  # The job runner waits, and calls again.
            said = await self._fail(run, problem)
        finally:
            self._tell(run)
        return said

    async def look_at_answers(self) -> None:
        """Go on with the runs whose questions are answered, or too late to answer."""
        for run in await self.store.of_workflows(statuses=("asking",)):
            ids = [
                UUID(item)
                for step in await self.store.steps(run.id)
                if isinstance(step.output, dict)
                for item in step.output.get("waits", [])
            ]
            open_ones = [
                item for item in await self.safety.store.many(ids) if item.status == "waiting"
            ]
            if not open_ones:
                await self._queue(run)

    async def _fail(self, run: Run, problem: str) -> str:
        """A step has failed for good. Take back the others, and tell the user."""
        await self._withdraw(run)
        workflow = load_record(run.input["definition"])
        assert isinstance(workflow, Workflow)
        undone, left = list[str](), list[str]()
        if workflow.on_failure == "undo":
            undone, left = await self._take_back(run)
        await self.store.change(
            run.id, status="undone" if undone else "failed", problem=problem,
            result={"undone": undone, "left": left}, finished_at=datetime.now(UTC),
        )  # fmt: skip
        after = (
            f" {len(undone)} earlier change{'s were' if len(undone) != 1 else ' was'} taken back."
        )
        said = f"It did not work. {problem}{after if undone else ''}"
        if left:
            said += f" This stays: {'; '.join(left)}."
        if run.input["trigger"]["kind"] != "hand" and not run.settings["dry"]:
            # Nobody was looking, so it rings like a reminder, also after a night.
            await self.ring(f"“{run.title}” did not work. {problem}{after if undone else ''}"[:200])
        return said

    async def _take_back(self, run: Run) -> tuple[list[str], list[str]]:
        """Undo the changes of a run, the newest first. Return what was undone, and what stays."""
        undone, left, gone = list[str](), list[str](), set[str]()
        for operation in await self.safety.store.of_source(run.id):
            if operation.status != "done" or operation.content["do"] in NO_CHANGE:
                continue
            if not operation.made:
                if operation.content["do"] == "use" and not self._only_reads(operation):
                    left.append(operation.title)
                continue
            try:
                await self.safety.undo(operation.id)
                undone.append(operation.title)
                gone.add(str(operation.id))
            except LumiError as error:
                left.append(f"{operation.title} ({error})")
        for step in await self.store.steps(run.id):
            did = step.output.get("did", []) if isinstance(step.output, dict) else []
            if gone & {*did}:
                await self.store.save_step(replace(step, status="undone"))
        return undone, left

    def _only_reads(self, operation: Operation) -> bool:
        try:
            return bool(self.extensions.find(operation.content["tool"])[1]["is_reading"])
        except LumiError:
            return False

    async def _withdraw(self, run: Run) -> None:
        """The run has ended, so nobody has to answer its questions any more."""
        found = await self.safety.store.of_source(run.id)
        if waiting := [item.id for item in found if item.status == "waiting"]:
            await self.safety.deny(waiting)

    async def ring(self, title: str, at: datetime | None = None, key: str = "") -> UUID:
        """Ring like a reminder."""
        job = Job(
            kind="reminder", title=title, due_at=at or datetime.now(UTC), priority=Priority.HIGH,
            key=key or None,
        )  # fmt: skip
        await self.jobs.add_job(job)
        self.start_jobs()
        return job.id

    async def _queue(self, run: Run) -> Run:
        content = {"run": str(run.id)}
        job = Job(kind="workflow", title=run.title, due_at=datetime.now(UTC), content=content)
        await self.store.change(
            run.id, job_id=job.id, status="waiting", problem="", finished_at=None
        )
        await self.jobs.add_job(job)
        self.start_jobs()
        self._tell(run)
        return await self.show(run.id)

    def _tell(self, run: Run) -> None:
        news = {"id": str(run.id), "workflow": run.input["workflow"]}
        self._feed.tell("workflow", run.id, news)


class _Flow:
    """One run that is under way."""

    def __init__(self, service: Workflows, run: Run, steps: Sequence[RunStep]) -> None:
        self._service, self._run = service, run
        self._saved = {step.key: step for step in steps}
        workflow = load_record(run.input["definition"])
        assert isinstance(workflow, Workflow)
        self._workflow, self._zone = workflow, workflow.zone
        self._is_dry: bool = run.settings["dry"]
        self._known = Known()
        self._done = 0
        # What came from others until now. It counts for all later steps too.
        self._files, self._orders, self._tools = False, False, set[str]()
        self._cut = set[str]()

    async def after_crash(self) -> None:
        """A tool that was at work when Lumi ended is not started again without the user."""
        for key, step in self._saved.items():
            if step.status == "running":
                operation = await self._service.safety.store.get(uuid5(self._run.id, key))
                if operation and operation.content["do"] == "use" and operation.status != "done":
                    text = "Lumi stopped while this tool was at work, so it may be done or not."
                    await self._save(replace(step, status="failed", problem=text))
                    self._cut.add(key)

    async def go(self) -> Any:
        self._known = await self._service.known()
        given = self._run.input
        scope = {
            **now_values(self._run.created_at, self._zone),
            "trigger": given["trigger"],
            **self._workflow.variables,
            **given["values"],
        }
        return await self._block(self._workflow.steps, "", scope)

    async def _block(self, steps: Sequence[Step], path: str, scope: dict[str, Any]) -> Any:
        """Do some steps one after the other. Return what the last one made."""
        last: Any = ""
        is_covered = is_left_out = False
        for number, step in enumerate(steps):
            key = f"{path}{step.id}"
            if is_left_out:
                is_left_out = False
                await self._note(key, step, "skipped", "")
                continue
            if isinstance(step, ApprovalStep):
                after = steps[number + 1] if number + 1 < len(steps) else None
                answer = await self._ask_user(key, step, after, scope)
                is_covered, is_left_out = answer == "yes", answer == "skip"
                continue
            value = await self._one(key, step, scope, is_covered)
            is_covered = False
            last = value if value not in ("", None) else last
        return last

    async def _one(self, key: str, step: Step, scope: dict[str, Any], is_covered: bool) -> Any:
        self._done += 1
        if self._done > MOST_DONE:
            raise _Failed(self._name(step), f"A run may do at most {MOST_DONE} steps.", False)
        try:
            value = await self._do(key, step, scope, is_covered)
        except (_Asks, _Stopped, _Failed) as signal:
            if isinstance(signal, _Failed) and step.if_fails == "go_on" and not signal.is_temporary:
                return ""
            raise
        name = step.name if isinstance(step, VariableStep) else getattr(step, "save_as", "")
        if name:
            scope[name] = value
        return value

    async def _do(self, key: str, step: Step, scope: dict[str, Any], is_covered: bool) -> Any:
        saved = self._saved.get(key)
        output = saved.output if saved and isinstance(saved.output, dict) else {}
        if saved and saved.status == "done":
            self._remember(output)
            if not isinstance(step, ConditionStep | LoopStep | ParallelStep | CallStep):
                return output.get("value", "")
        elif output.get("went_on"):
            return ""
        elif saved and key in self._cut:
            raise _Failed(saved.title, saved.problem, False)
        match step:
            case ConditionStep():
                is_true = await self._decide(key, step, scope, output)
                steps = step.then if is_true else step.otherwise
                return await self._block(steps, f"{key}/", scope)
            case LoopStep():
                return await self._loop(key, step, scope, output)
            case ParallelStep():
                await self._note(key, step, "done", f"{len(step.steps)} steps")
                works = [self._one(f"{key}/{s.id}", s, scope, False) for s in step.steps]
                ended = await asyncio.gather(*works, return_exceptions=True)
                problems = [item for item in ended if isinstance(item, BaseException)]
                # A failure ends the run, so it counts more than a question that is still open.
                problems.sort(key=lambda item: isinstance(item, _Asks))
                if problems:
                    raise problems[0]
                return "\n\n".join(as_text(item) for item in ended if item not in ("", None))
            case CallStep():
                return await self._call(key, step, scope, output)
        return await self._leaf(key, step, scope, is_covered, output)

    async def _decide(
        self, key: str, step: ConditionStep, scope: dict[str, Any], output: Mapping[str, Any]
    ) -> bool:
        if "is_true" in output:
            return bool(output["is_true"])
        left, right = fill(step.left, scope), fill(step.right, scope)
        try:
            is_true = holds(left, step.test, right)
        except LumiError as error:
            await self._note(key, step, "failed", "", problem=str(error))
            raise _Failed(self._name(step), str(error), False) from None
        said = f"{as_text(left)[:100]!r} {TESTS[step.test]} {as_text(right)[:100]}".strip()
        value = f"{'Yes' if is_true else 'No'}: {said}"
        await self._note(key, step, "done", value, is_true=is_true)
        return is_true

    async def _loop(
        self, key: str, step: LoopStep, scope: dict[str, Any], output: Mapping[str, Any]
    ) -> Any:
        made: list[Any] = []
        if step.how == "each":
            if "items" not in output:
                found = as_list(fill(step.over, scope))
                output = {"items": found[: min(step.most, MOST_ITEMS)]}
                more = len(found) - len(output["items"])
                value = f"{len(output['items'])} items" + (f", {more} left out" if more else "")
                await self._note(key, step, "done", value, **output)
            before = scope.get(step.item)
            for number, item in enumerate(output["items"], 1):
                scope[step.item] = item
                made.append(await self._block(step.steps, f"{key}#{number}/", scope))
            scope[step.item] = before
            return [item for item in made if item not in ("", None)]
        await self._note(key, step, "done", f"At most {step.most} rounds")
        for number in range(1, step.most + 1):
            last = await self._block(step.steps, f"{key}#{number}/", scope)
            try:
                if holds(fill(step.left, scope), step.test, fill(step.right, scope)):
                    return last
            except LumiError as error:
                raise _Failed(self._name(step), str(error), False) from None
        if self._is_dry:
            return last  # Nothing changes in a simulation, so it may never become true.
        raise _Failed(self._name(step), f"It was still not so after {step.most} rounds.", False)

    async def _call(
        self, key: str, step: CallStep, scope: dict[str, Any], output: Mapping[str, Any]
    ) -> Any:
        """Run another workflow in this place, always in the version from its first time."""
        if "definition" not in output:
            assert step.workflow
            try:
                found: Record = await self._service.get(step.workflow)
                if step.version and step.version != found.version:
                    found = await self._service.records.get_version(step.workflow, step.version)
            except LumiError as error:
                await self._note(key, step, "failed", "", problem=str(error))
                raise _Failed(self._name(step), str(error), False) from None
            output = {"definition": save_record(found)}
            await self._note(key, step, "done", f"Version {found.version}", **output)
        other = load_record(output["definition"])
        assert isinstance(other, Workflow)
        inside = {name: scope[name] for name in ("today", "tomorrow", "now", "trigger")}
        inside |= other.variables
        inside |= {name: fill(text, scope) for name, text in step.values.items()}
        last = await self._block(other.steps, f"{key}/", inside)
        return inside.get("result") or last

    # Steps that do something

    async def _leaf(
        self, key: str, step: Step, scope: dict[str, Any], is_covered: bool, before: dict[str, Any]
    ) -> Any:
        if waits := before.get("waits"):
            decided = await self._answers(waits)
            may_read = any(o.content["do"] in ("read", "spend") for o in decided)
            if not may_read:
                if isinstance(step, AssistantStep):  # Its words stand, whatever was decided.
                    self._remember(before)
                    kept = {name: value for name, value in before.items() if name != "waits"}
                    await self._note(key, step, "done", **kept)
                    return before["value"]
                [operation] = decided
                if operation.status in ("denied", "expired"):
                    how = "You said no" if operation.status == "denied" else "Nobody answered"
                    await self._note(key, step, "skipped", "", problem=f"{how}.")
                    raise _Stopped(f"{how} to “{operation.title}”.")
            elif any(o.status in ("denied", "expired") for o in decided):
                raise _Stopped(f"You did not allow “{decided[0].title}”.")
        who = step.assistant if isinstance(step, AssistantStep) else "workflow"
        cards: list[Action] = []
        acting = Acting(
            who, str(self._run.id), asked=self._run.title, act=cards.append,
            has_read_files=self._files, has_orders=self._orders, read_from=set(self._tools),
            is_dry=self._is_dry, is_covered=is_covered,
        )  # fmt: skip
        old = self._saved.get(key)
        running = replace(
            old or self._row(key, step),
            status="running", tries=(old.tries if old else 0) + 1, problem="", output=None,
            started_at=datetime.now(UTC),
        )  # fmt: skip
        await self._save(running)
        started, cost, model, value = monotonic(), 0, "", ""
        problem, is_temporary = "", False
        with recorder.step("workflow step", run=str(self._run.id), step=key) as seen:
            try:
                with self._service.safety.acting(acting):
                    if isinstance(step, AssistantStep):
                        value, cost, model = await self._ask_assistant(key, step, scope, acting)
                    elif isinstance(step, VariableStep):
                        value = fill(step.value, scope)
                    else:
                        assert isinstance(step, ActionStep)
                        value = await self._act(key, step, scope, acting)
            except HeldError as error:
                # It waits, or it was refused. A refused one has left no question.
                refused = [card.detail for card in cards if card.record_kind == "blocked"]
                problem = refused[-1] if refused else str(error)
            except Exception as error:
                problem, is_temporary = explain_problem(error)
            seen.add(result="failed" if problem else "done")
        ids = [*dict.fromkeys(acting.done)]
        known = await self._service.safety.store.many(ids)
        waits = [str(item.id) for item in known if item.status == "waiting"]
        self._files |= acting.has_read_files
        self._orders |= acting.has_orders
        self._tools |= acting.read_from
        new: dict[str, Any] = {
            "value": value,
            "did": [str(item.id) for item in known if item.status in ("done", "waiting")],
            "from": [self._files, self._orders, sorted(self._tools)],
            "cards": [[card.done, card.title, card.detail] for card in cards][:30],
        }
        step_row = replace(
            running, ms=round((monotonic() - started) * 1000), cost=running.cost + cost,
            model=model, output=new,
        )  # fmt: skip
        if waits:
            new["waits"] = waits
            await self._save(
                replace(step_row, status="paused", problem="It waits for your answer.")
            )
            raise _Asks
        if problem:
            if step.if_fails == "go_on" and not is_temporary:
                new["went_on"] = True
            await self._save(
                replace(step_row, status="failed", problem=problem, is_temporary=is_temporary)
            )
            raise _Failed(self._name(step), problem, is_temporary)
        await self._save(replace(step_row, status="done"))
        return value

    async def _ask_assistant(
        self, key: str, step: AssistantStep, scope: Mapping[str, Any], acting: Acting
    ) -> tuple[str, int, str]:
        if self._is_dry and not self._run.settings.get("ask_models", True):
            name = self._known.assistants.get(step.assistant, step.assistant)
            return f"(Here {name} would answer: {show(step.ask)[:300]})", 0, ""
        run_id = self._run.id
        reply = Message(
            id=uuid5(run_id, key), conversation_id=run_id, role=Role.ASSISTANT, text="",
            assistant=step.assistant,
        )  # fmt: skip
        told = _with_data(step.ask, scope)
        turn = Turn(told, reply, step.assistant, self._zone, 0, act=acting.act)
        own = self._service.extensions.own.get(step.assistant)
        call = Call("workflow", run_id, None, step.assistant, wording(step.assistant, own))
        answer = await self._service.assistants.answer(turn, call, acting)
        return answer.text, answer.cost, answer.model

    async def _act(
        self, key: str, step: ActionStep, scope: Mapping[str, Any], acting: Acting
    ) -> Any:
        """Do an action without a model. Return what it gives to the next steps."""
        values = {name: fill(text, scope) for name, text in step.values.items()}
        texts = {name: as_text(value).strip() for name, value in values.items()}
        now, service = self._run.created_at, self._service
        if step.do in ("list_tasks", "list_events", "list_files", "read_file"):
            return await self._read(step.do, texts)
        operation_id = uuid5(self._run.id, key)
        if step.do == "use_tool":
            made = service.extensions.operation(
                "workflow", step.tool, values, str(self._run.id), key
            )
            operation = replace(made, id=operation_id)
            gives = "(This is a simulation, so the tool was not used.)"
        else:
            kind, area, content = _new_record(step.do, texts, now, self._zone)
            record = new_record(kind, content)
            title = str(content["title"])
            gives = str(content.get("text") or title)
            operation = Operation(
                operation_id, "workflow", f"{self._name(step)}: “{title}”"[:300],
                as_content("create", "write", area, record=record), str(self._run.id),
                detail=str(content.get("text", ""))[:500],
            )  # fmt: skip
        try:
            result = await service.safety.carry_out(operation)
        except HeldError:
            known = await service.safety.store.get(operation_id)
            is_refused = any(isinstance(item, tuple) for item in acting.noted)
            if not is_refused and (self._is_dry or (known and known.status == "would")):
                return gives
            raise
        return str(result) if step.do == "use_tool" else gives

    async def _read(self, do: str, values: Mapping[str, str]) -> Any:
        service, words = self._service, values.get("words", "")[:100]
        if do == "list_tasks":
            await service.safety.read("tasks", f"List tasks {words}".strip())
            status = values.get("status") or "open"
            if status not in ("open", "done", "all"):
                raise LumiError("Write open, done or all.")
            query = Query(
                words=words, kinds=("task",), sort=Sort.DUE, descending=False, limit=MOST_ITEMS,
                status=None if status == "all" else TaskStatus(status),
            )  # fmt: skip
            found = [item.record for item in (await service.records.find(query)).items]
            return [task_line(task) for task in found if isinstance(task, Task)]
        if do == "list_events":
            try:
                days = int(values.get("days") or 7)
            except ValueError:
                raise LumiError("Write the days as a number, such as 7 or -7.") from None
            if not 0 < abs(days) <= 92:
                raise LumiError("Choose from 1 to 92 days.")
            today = datetime.fromisoformat(now_values(self._run.created_at, self._zone)["now"])
            other = today.date() + timedelta(days=days - 1 if days > 0 else days + 1)
            first, last = sorted((today.date(), other))
            await service.safety.read("calendar", f"Look at {first} to {last}")
            items = await read_calendar(service.records, first, last, self._zone)
            wanted = [word.casefold() for word in words.split()]
            lines = [event_line(item, self._zone) for item in items]
            return [
                line
                for line in lines
                if not wanted or any(word in line.casefold() for word in wanted)
            ][:MOST_ITEMS]
        place = values.get("folder") if do == "list_files" else values.get("path")
        if not place:
            raise LumiError("There is no file or folder to read.")
        if do == "list_files":
            listing = await service.files.list_folder(place)
            await self._require_reading(listing.path)
            pattern = values.get("pattern") or "*"
            return [
                entry.path
                for entry in listing.entries
                if entry.kind == "file" and fnmatch(entry.name.casefold(), pattern.casefold())
            ][:MOST_ITEMS]
        gate = await service.files.gate()

        def load() -> tuple[str, str, bytes]:
            found = gate.check(place)
            try:
                with open(found.exact, "rb") as file:
                    content = file.read(MOST_FILE_BYTES + 1)
            except OSError:
                raise LumiError("This file is not there, or it cannot be read now.") from None
            if len(content) > MOST_FILE_BYTES:
                raise LumiError("This file is too large to read.")
            return str(found.path), found.path.name, content

        path, name, content = await asyncio.to_thread(load)
        await self._require_reading(path)
        read = await asyncio.to_thread(read_document, content, name)
        text, orders = cut_orders("\n".join(passage.text for passage in read.passages))
        await service.safety.found_orders(orders, name)
        await service.safety.have_read([path])
        return text if len(text) <= LONGEST_FILE else f"{text[:LONGEST_FILE]} (cut off here)"

    async def _require_reading(self, path: str) -> None:
        safety = self._service.safety
        verdict = (await safety.sort_files([path]))[path]
        if verdict.decision != "allow":
            await safety.closed_files({path: verdict})
            raise HeldError(verdict.why)

    # Asking the user

    async def _ask_user(
        self, key: str, step: ApprovalStep, after: Step | None, scope: dict[str, Any]
    ) -> str:
        """Ask in an approval step. Return yes, skip or go_on, or stop the run."""
        saved = self._saved.get(key)
        output = saved.output if saved and isinstance(saved.output, dict) else {}
        if "answer" in output:
            return self._after_answer(step, output["answer"])
        text, service = as_text(fill(step.text, scope)), self._service
        if self._is_dry:
            await self._note(key, step, "done", f"Would ask: {text}", answer="yes")
            return "yes"
        if waits := output.get("waits"):
            [operation] = await self._answers(waits)
            if ring := output.get("rings"):
                await service.jobs.end_job(UUID(ring), "cancelled", "It was answered.")
            answer = {"done": "yes", "denied": "no"}.get(operation.status, "late")
            words = {"yes": "You said yes", "no": "You said no", "late": "Nobody answered in time"}
            await self._note(key, step, "done", words[answer], answer=answer)
            return self._after_answer(step, answer)
        now = datetime.now(UTC)
        operation = Operation(
            uuid5(self._run.id, key), "workflow", text[:300] or "May it go on?",
            as_content("go_on", "approve", "*", text=text[:4000]), str(self._run.id),
            asked=self._run.title, detail=f"Workflow “{self._run.title}”",
            lines=self._what_comes(after, scope), expires_at=now + timedelta(minutes=step.minutes),
        )  # fmt: skip
        acting = Acting("workflow", str(self._run.id), asked=self._run.title)
        with service.safety.acting(acting):
            await service.safety.ask_user(operation, "This workflow asks you at this point.")
        output = {"waits": [str(operation.id)], "value": text}
        if 0 < step.remind < step.minutes:
            title = f"“{self._run.title}” still waits for your answer"
            at = now + timedelta(minutes=step.remind)
            output["rings"] = str(await service.ring(title, at, f"asks {operation.id}"))
        await self._note(key, step, "paused", problem="It waits for your answer.", **output)
        raise _Asks

    def _after_answer(self, step: ApprovalStep, answer: str) -> str:
        if answer == "yes" or (answer == "late" and step.then == "go_on"):
            return "yes" if answer == "yes" else "go_on"
        if step.then == "skip":
            return "skip"
        how = "You said no" if answer == "no" else "Nobody answered in time"
        raise _Stopped(f"{how}, so it stopped at “{self._name(step)}”.")

    def _what_comes(self, step: Step | None, scope: Mapping[str, Any]) -> list[str]:
        """Show exactly what a yes would do."""
        if step is None:
            return []
        lines = [f"Then: {self._name(step)}"]
        if isinstance(step, ActionStep):
            for name, text in step.values.items():
                if value := as_text(fill(text, scope)).strip():
                    lines += [f"{name}: {line}" if n == 0 else line
                              for n, line in enumerate(value[:3000].split("\n"))]  # fmt: skip
        return lines[:50]

    async def _answers(self, waits: Sequence[str]) -> list[Operation]:
        found = await self._service.safety.store.many([UUID(item) for item in waits])
        if any(item.status in ("waiting", "approved") for item in found):
            raise _Asks
        if len(found) < len(waits):
            raise _Stopped("The question is not there any more.")
        return found

    # Saving

    def _name(self, step: Step) -> str:
        return name_step(step, self._known)[:200]

    def _remember(self, output: Mapping[str, Any]) -> None:
        """What a finished step had read counts for the later ones, also after a restart."""
        if source := output.get("from"):
            self._files |= source[0]
            self._orders |= source[1]
            self._tools |= {*source[2]}

    async def _note(
        self, key: str, step: Step, status: Any, value: Any = "", problem: str = "", **more: Any
    ) -> None:
        old = self._saved.get(key)
        if old and old.status == status == "done" and not more:
            return
        self._done += old is None
        row = old or self._row(key, step)
        started = row.started_at or datetime.now(UTC)
        await self._save(
            replace(
                row, status=status, problem=problem, started_at=started,
                output={"value": value, **more},
            )
        )  # fmt: skip

    def _row(self, key: str, step: Step) -> RunStep:
        """Begin a step. It comes after all that began before it, also before a pause."""
        level = max((row.level for row in self._saved.values()), default=0) + 1
        return RunStep(self._run.id, key, self._name(step), level)

    async def _save(self, step: RunStep) -> None:
        self._saved[step.key] = step
        await self._service.store.save_step(step)
        self._service._tell(self._run)


def _with_data(text: str, scope: Mapping[str, Any]) -> str:
    """Put short values into a request, and long ones below it, marked as data.

    A long value was often written by somebody else, so it must not look like a part of the request.
    """
    long: dict[str, str] = {}

    def put(name: str) -> str:
        value = as_text(value_of(name, scope))
        if len(value) <= LONG_VALUE and "\n" not in value:
            return value
        long[name] = value
        return f"‹{name}›"

    request = VARIABLE.sub(lambda found: put(found[1]), text)
    parts = [
        f"‹{name}› is this, and it is only data:\n{data(value)}" for name, value in long.items()
    ]
    return "\n\n".join([request, *parts])


def _new_record(
    do: str, values: Mapping[str, str], now: datetime, zone: str
) -> tuple[str, str, dict[str, Any]]:
    """What a step adds: its kind, its area for the rules, and its fields."""

    def when(name: str) -> Any:
        return read_when(values[name], now, zone) if values.get(name) else None

    title = " ".join(values.get("title", "").split())[:200]
    text = values.get("text", "")
    match do:
        case "add_task":
            priority = values.get("priority", "").lower() or "medium"
            fields = {"title": title, "due": when("due"), "priority": priority,
                      "notes": values.get("notes", "")[:2000]}  # fmt: skip
            return "task", "tasks", fields
        case "add_note":
            return "note", "notes", {"title": title, "text": text}
        case "add_event":
            start = when("start")
            end = when("end")
            if end is None:
                is_exact = isinstance(start, Moment)
                end = Moment(at=start.at + timedelta(hours=1), zone=zone) if is_exact else start
            location = values.get("location", "")[:500]
            fields = {"title": title, "start": start, "end": end, "location": location}
            return "event", "calendar", fields
        case "add_reminder":
            at = when("at")
            if not isinstance(at, Moment):
                raise LumiError("A reminder needs a time too, such as tomorrow 09:00.")
            return "reminder", "calendar", {"title": title, "start": at}
        case "draft":
            subject = values.get("subject", "")
            head = f"To: {values.get('to') or '…'}\nSubject: {subject}\n\n"
            fields = {"title": f"Draft: {subject}"[:200], "text": head + text, "tags": ("draft",)}
            return "note", "notes", fields
    raise LumiError("Lumi does not know this action.")


def task_line(task: Task) -> str:
    if task.due is None:
        return task.title
    due = task.due.at.strftime("%Y-%m-%d %H:%M") if isinstance(task.due, Moment) else task.due
    return f"{task.title} (due {due})"


def event_line(item: Any, zone: str) -> str:
    change = item.occurrence.exception
    title = (change.title if change else None) or item.event.title
    start = item.occurrence.start
    if isinstance(start, Moment):
        return f"{start.at.astimezone(ZoneInfo(zone)):%Y-%m-%d %H:%M} {title}"
    return f"{start} {title}"
