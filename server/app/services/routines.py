"""Makes a workflow out of a sentence, and carries workflows from one computer to another.

A model only writes a draft. The same check as for every workflow says what is missing, and nothing
runs before the user has saved and simulated it.

A shared file holds no folders and no data of the user. What the other computer does not have is
named there, and everything arrives switched off.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.errors import LumiError
from app.core.records import (
    ActionStep,
    AssistantStep,
    CallStep,
    Moment,
    OwnAssistant,
    RecordError,
    Role,
    Workflow,
    every_step,
    new_record,
)
from app.core.workflows import ACTIONS, Known, Problem
from app.repositories.records import RecordStore
from app.services.extensions import Extensions
from app.services.gateway import Call, Gateway
from app.services.router import ABOUT
from app.services.runs import data, read_json
from app.services.shield import cut_orders
from app.services.workflows import Workflows

FORMAT = 1
TRIES = 3
FOLDER = re.compile(r"^\s*(?:[A-Za-z]:[\\/]|\\\\|/)")
OWN_FIELDS = ("id", "version", "created_at", "updated_at")

LANGUAGE = """\
You turn what the user says into a workflow for Lumi, an assistant on the user's own computer.
Reply with one JSON object and nothing else:
{{"title": "...", "description": "...", "triggers": [...], "steps": [...]}}

Triggers say what starts it. Leave the list empty if the user names nothing.
- {{"kind": "time", "start": "2026-03-06T17:00",
  "repeat": {{"every": "week", "weekdays": ["fri"]}}}}
  start is the first time from now on. every is day, week, month or year. Without a clock time in
  the user's words, take 09:00. Leave out repeat for a single time.
- {{"kind": "file", "folder": "D:\\\\Reports", "pattern": "*.pdf"}} when a file changes.
- {{"kind": "inbox", "folder": "", "pattern": "*"}} when a new file arrives. If the user has not
  named the folder, leave it empty.
- {{"kind": "event", "when": "starts", "words": "steering", "before": 15}} for the calendar. when is
  starts, ends or added.
- {{"kind": "workflow", "workflow": "<id>", "result": "done"}} after another workflow.

Steps come one after the other. Each has a "kind", and may have a short "title":
- {{"kind": "assistant", "assistant": "personal", "ask": "Summarise my week", "save_as": "summary"}}
  Only for work that needs understanding or writing. It cannot ask the user back.
- {{"kind": "action", "do": "add_task", "values": {{"title": "..."}}, "save_as": ""}}
- {{"kind": "condition", "left": "{{{{summary}}}}", "test": "contains", "right": "budget",
  "then": [steps], "otherwise": [steps]}} test is is, is_not, contains, is_empty, not_empty, more
  or less.
- {{"kind": "loop", "how": "each", "over": "{{{{files}}}}", "item": "file", "most": 20,
  "steps": [steps]}}
- {{"kind": "loop", "how": "until", "left": "...", "test": "...", "right": "...", "steps": [steps]}}
- {{"kind": "variable", "name": "limit", "value": "10"}}
- {{"kind": "workflow", "workflow": "<id>", "values": {{}}}} runs another one.
- {{"kind": "approval", "text": "May I ...?", "minutes": 60, "remind": 30, "then": "stop"}} asks the
  user before the next step. then says what happens without an answer: stop, skip or go_on.
- {{"kind": "parallel", "steps": [steps]}} for independent steps.

A result is used later as {{{{name}}}}. There are also {{{{today}}}}, {{{{tomorrow}}}},
{{{{trigger.path}}}}, {{{{trigger.name}}}}, {{{{trigger.title}}}} and {{{{trigger.text}}}}.
Ask with an approval before anything that cannot be taken back, and wherever the user wants it.
Lumi never sends an email. For "email it", make a draft with the action draft.

Assistants:
{assistants}
Actions with their values, * is needed:
{actions}
Tools for the action use_tool, with "tool": "<name>":
{tools}
Other workflows:
{workflows}

It is {now} for the user.
"""


@dataclass(frozen=True)
class Draft:
    workflow: Workflow
    problems: list[Problem]


@dataclass(frozen=True)
class Arrived:
    """A shared workflow, before or after it is saved."""

    workflow: Workflow
    others: list[Workflow]
    assistants: list[OwnAssistant]
    problems: list[Problem]
    warnings: list[str]
    missing: list[str] = field(default_factory=list)


class Routines:
    def __init__(
        self,
        workflows: Workflows,
        records: RecordStore,
        gateway: Gateway,
        extensions: Extensions,
    ) -> None:
        self._workflows, self._records = workflows, records
        self._gateway, self._extensions = gateway, extensions

    # From a sentence

    async def describe(self, text: str, zone: str, now_as: Workflow | None = None) -> Draft:
        """Make a workflow, or change one, from what the user says. Nothing is saved."""
        if not await self._gateway.is_ready():
            raise LumiError("This needs a language model. You can also build the workflow by hand.")
        known = await self._workflows.known()
        told = f"What the user says:\n{data(text)}"
        if now_as:
            saved = now_as.model_dump(mode="json", exclude={*OWN_FIELDS, "kind", "zone"})
            told += (
                f"\n\nChange this workflow, and return all of it. Keep the id of every step and "
                f"trigger that stays:\n{data(json.dumps(saved, ensure_ascii=False))}"
            )
        messages = [SystemMessage(self._explain(known, zone)), HumanMessage(told)]
        call, draft = Call("workflow", assistant="workflow"), None
        for _ in range(TRIES):
            answer = await self._gateway.ask(call, messages)
            said = read_json(answer.text)
            try:
                if said is None:
                    raise LumiError("That was not a JSON object in the right form.")
                workflow = _build(said, zone, now_as)
                checked = await self._workflows.look_at(workflow, known)
                draft = Draft(workflow, checked.problems)
                # What the user has to choose is no mistake of the model.
                wrong = [
                    f"{p.step}: {p.text}"
                    for p in checked.problems
                    if not p.is_warning and p.field not in ("folder", "workflow", "")
                ]
            except LumiError as error:
                wrong = [str(error)]
            if not wrong:
                break
            again = "This is not right yet:\n" + "\n".join(wrong[:10]) + "\nSend all of it again."
            messages = [*messages, AIMessage(answer.text), HumanMessage(again)]
        if draft is None:
            raise LumiError("No workflow came out of this. Try other words, or build it by hand.")
        return draft

    def _explain(self, known: Known, zone: str) -> str:
        own = self._extensions.own
        assistants = "\n".join(
            f"- {name}: {ABOUT.get(name) or f'{title}. {own[name].purpose}'}"
            for name, title in known.assistants.items()
        )
        actions = "\n".join(
            f"- {name}: "
            + (", ".join(f"{f.name}{'*' if f.is_needed else ''}" for f in item.fields) or "its own")
            + (f". It gives {item.gives}" if item.gives else "")
            for name, item in ACTIONS.items()
        )
        tools = "\n".join(
            f"- {name}: {', '.join(tool.needed) or 'no values needed'}"
            for name, tool in known.tools.items()
            if not tool.problem
        )
        workflows = "\n".join(f"- {key}: {item.title}" for key, item in known.workflows.items())
        now = f"{datetime.now(ZoneInfo(zone)):%A, %Y-%m-%d, %H:%M}"
        return LANGUAGE.format(
            assistants=assistants, actions=actions, tools=tools or "- none",
            workflows=workflows or "- none", now=now,
        )  # fmt: skip

    # Sharing

    async def share(self, workflow_id: UUID) -> dict[str, Any]:
        """Return a workflow with all that belongs to it, but without what is private."""
        known = await self._workflows.known()
        first = await self._workflows.get(workflow_id)
        found: dict[UUID, Workflow] = {}

        def follow(workflow: Workflow) -> None:
            found[workflow.id] = workflow
            for step in every_step(workflow.steps):
                if isinstance(step, CallStep) and step.workflow and step.workflow not in found:
                    if other := known.workflows.get(step.workflow):
                        follow(other)

        follow(first)
        steps = [step for item in found.values() for step in every_step(item.steps)]
        names = {step.assistant for step in steps if isinstance(step, AssistantStep)}
        assistants = [self._extensions.own[name] for name in names if name in self._extensions.own]
        tools = sorted({step.tool for step in steps if isinstance(step, ActionStep) and step.tool})
        workflow, *others = [
            _without_places(item.model_dump(mode="json")) for item in found.values()
        ]
        return {
            "lumi_workflow": FORMAT,
            "workflow": workflow,
            "others": others,
            "assistants": [
                _without_places(item.model_dump(mode="json")) | {"tools": []} for item in assistants
            ],
            "tools": tools,
        }

    async def receive(self, shared: Any, zone: str, save_id: UUID | None = None) -> Arrived:
        """Look at a shared workflow. With a `save_id`, save it with new ids, switched off."""
        if not isinstance(shared, dict) or shared.get("lumi_workflow") != FORMAT:
            raise LumiError("This is not a workflow that Lumi has shared.")
        ids: dict[str, str] = {}
        everything = [
            shared.get("workflow"),
            *_list(shared, "others"),
            *_list(shared, "assistants"),
        ]
        for item in everything:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise LumiError("This file is damaged, so nothing was taken over.")
            ids[item["id"]] = str(uuid5(save_id or UUID(int=0), item["id"]))
        # The new ids are put in everywhere at once, also where one workflow calls another.
        text = json.dumps(shared)
        for old, new in ids.items():
            if not re.fullmatch(r"[0-9a-f-]{36}", old):
                raise LumiError("This file is damaged, so nothing was taken over.")
            text = text.replace(old, new)
        fresh = json.loads(text)
        try:
            workflows = [
                _arrive(item, zone) for item in (fresh["workflow"], *_list(fresh, "others"))
            ]
            assistants = [
                new_record("assistant", _plain(item) | {"is_on": False, "tools": []})
                for item in _list(fresh, "assistants")
            ]
        except RecordError as error:
            raise LumiError(f"This file is damaged, so nothing was taken over. {error}") from None
        own = [item for item in assistants if isinstance(item, OwnAssistant)]
        warnings = [
            f"“{quote[:200]}”"
            for quote in cut_orders(
                "\n".join([w.model_dump_json() for w in workflows] + [a.instructions for a in own])
                .replace("\\n", "\n").replace('","', "\n")
            )[1]
        ]  # fmt: skip
        if save_id:
            for record in (*own, *workflows[1:], workflows[0]):
                await self._records.create(record, Role.USER, f"{save_id} {record.id}")
        known = await self._workflows.known()
        known = Known(
            known.assistants, known.tools,
            {**known.workflows, **{item.id: item for item in workflows}}, known.folder_problem,
        )  # fmt: skip
        checked = await self._workflows.look_at(workflows[0], known)
        missing = [
            f"The tool {tool}"
            for tool in _list(fresh, "tools")
            if isinstance(tool, str) and tool not in known.tools
        ]
        missing += [f"The assistant “{item.title}”, which arrives switched off" for item in own]
        return Arrived(workflows[0], workflows[1:], own, checked.problems, warnings, missing)


def _build(said: Mapping[str, Any], zone: str, now_as: Workflow | None) -> Workflow:
    """Read what a model wrote. Ids that are missing are made up."""
    used: set[str] = set()

    def name(item: dict[str, Any], letter: str) -> str:
        wanted = str(item.get("id") or "")
        number = 1
        while not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", wanted) or wanted in used:
            wanted, number = f"{letter}{number}", number + 1
        used.add(wanted)
        return wanted

    def steps(value: Any) -> list[dict[str, Any]]:
        made = []
        for item in value if isinstance(value, list) else []:
            if not isinstance(item, dict):
                raise LumiError("Each step must be a JSON object.")
            step = {key: part for key, part in item.items() if part is not None}
            step["id"] = name(step, "s")
            for inside in ("steps", "then", "otherwise"):
                if isinstance(step.get(inside), list):
                    step[inside] = steps(step[inside])
            if isinstance(step.get("values"), dict):
                step["values"] = {key: str(part) for key, part in step["values"].items()}
            made.append(step)
        return made

    triggers = []
    for item in _list(said, "triggers"):
        if not isinstance(item, dict):
            continue
        trigger = {key: part for key, part in item.items() if part not in (None, "")}
        trigger["id"] = name(trigger, "t")
        if isinstance(start := trigger.get("start"), str):
            try:
                at = datetime.fromisoformat(start)
            except ValueError:
                raise LumiError(f"{start[:40]} is not a time like 2026-03-06T17:00.") from None
            at = at if at.tzinfo else at.replace(tzinfo=ZoneInfo(zone))
            trigger["start"] = Moment(at=at, zone=zone)
        triggers.append(trigger)
    values: dict[str, Any] = {
        "title": str(said.get("title") or "New workflow")[:200],
        "description": str(said.get("description") or "")[:2000],
        "triggers": triggers,
        "steps": steps(said.get("steps")),
        "zone": zone,
    }
    if now_as:
        kept = now_as.model_dump(mode="json", include={*OWN_FIELDS, "variables", "on_failure"})
        values = {**kept, **values}
    if isinstance(said.get("variables"), dict):
        values["variables"] = {str(k): str(v) for k, v in said["variables"].items()}
    made = new_record("workflow", values)
    assert isinstance(made, Workflow)
    return made


def _without_places(value: Any) -> Any:
    """Leave out folders and files, because they say something about the user's computer."""
    if isinstance(value, str):
        return "" if FOLDER.match(value) else value
    if isinstance(value, list):
        return [_without_places(item) for item in value]
    if isinstance(value, dict):
        return {name: _without_places(item) for name, item in value.items()}
    return value


def _plain(item: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in item.items() if name not in OWN_FIELDS[1:]}


def _arrive(item: dict[str, Any], zone: str) -> Workflow:
    """Make a workflow fit for this computer: off, and at the same time on the clock here."""
    values = _plain(item) | {"zone": zone}
    triggers = []
    for trigger in _list(values, "triggers"):
        if isinstance(trigger, dict):
            trigger = trigger | {"is_on": False}
            start = trigger.get("start")
            if isinstance(start, dict) and isinstance(start.get("at"), str):
                at = datetime.fromisoformat(start["at"]).replace(tzinfo=ZoneInfo(zone))
                trigger["start"] = {"at": at.isoformat(), "zone": zone}
            triggers.append(trigger)
    made = new_record("workflow", {**values, "triggers": triggers})
    assert isinstance(made, Workflow)
    # Another version of a sub-workflow does not exist here.
    text = re.sub(r'("workflow":"[^"]{36}","version":)\d+', r"\1null", made.model_dump_json())
    fresh = new_record("workflow", json.loads(text))
    assert isinstance(fresh, Workflow)
    return fresh


def _list(value: Mapping[str, Any], name: str) -> list[Any]:
    found = value.get(name)
    return found if isinstance(found, list) else []
