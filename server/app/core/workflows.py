"""The language of the workflows: variables in texts, what can be wrong, and what a step means.

Nothing here runs a workflow, that is services/workflows.py. A text may hold variables, such as
"Hello {{name}}". A text that is nothing but one variable keeps its value as it is, also a list.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from hashlib import sha256
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.errors import LumiError
from app.core.records import (
    ActionStep,
    ApprovalStep,
    AssistantStep,
    CallStep,
    ConditionStep,
    LoopStep,
    Moment,
    ParallelStep,
    Step,
    Test,
    Trigger,
    VariableStep,
    Workflow,
    every_step,
    inner_steps,
)

VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_]+)?)\s*\}\}")
GIVEN = ("today", "tomorrow", "now", "trigger")
"""Variables that every run has."""
TRIGGER_PARTS = ("kind", "name", "path", "text", "title")
MOST_ITEMS = 100
DEEPEST_CALL = 5
"""So many workflows can call, or start, one another."""


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    is_needed: bool = False
    hint: str = ""


@dataclass(frozen=True)
class Action:
    """Something that Lumi does itself."""

    title: str
    fields: tuple[Field, ...] = ()
    is_reading: bool = False
    gives: str = ""
    """What the result is."""


_WHEN = "Such as tomorrow 09:00, in 3 days, or 2026-03-07"
ACTIONS: dict[str, Action] = {
    "add_task": Action(
        "Add a task",
        (
            Field("title", "Title", True),
            Field("due", "Due", hint=_WHEN),
            Field("priority", "Priority", hint="low, medium or high"),
            Field("notes", "Notes"),
        ),
        gives="the title",
    ),
    "add_note": Action(
        "Add a note", (Field("title", "Title", True), Field("text", "Text", True)), gives="the text"
    ),
    "add_event": Action(
        "Add an event",
        (
            Field("title", "Title", True),
            Field("start", "Start", True, _WHEN),
            Field("end", "End", hint="Without one, it lasts an hour"),
            Field("location", "Place"),
        ),
        gives="the title",
    ),
    "add_reminder": Action(
        "Remind me", (Field("title", "What", True), Field("at", "When", True, _WHEN)),
        gives="the title",
    ),
    "draft": Action(
        "Draft an email",
        (Field("to", "To"), Field("subject", "Subject", True), Field("text", "Text", True)),
        gives="the text",
    ),
    "list_tasks": Action(
        "List tasks",
        (Field("status", "Which", hint="open, done or all"), Field("words", "With these words")),
        True, "a list with one task per line",
    ),
    "list_events": Action(
        "List events",
        (Field("days", "For how many days", hint="From today. -7 means the last 7 days"),
         Field("words", "With these words")),
        True, "a list with one event per line",
    ),
    "list_files": Action(
        "List files",
        (Field("folder", "Folder", True), Field("pattern", "Names", hint="Such as *.pdf")),
        True, "a list of files",
    ),
    "read_file": Action(
        "Read a file", (Field("path", "File", True, "Such as {{trigger.path}}"),), True, "its text"
    ),
    "use_tool": Action("Use a tool", gives="what the tool answers"),
}  # fmt: skip

TESTS: dict[Test, str] = {
    "is": "is", "is_not": "is not", "contains": "contains", "is_empty": "is empty",
    "not_empty": "is not empty", "more": "is more than", "less": "is less than",
}  # fmt: skip
WITHOUT_RIGHT = ("is_empty", "not_empty")


# Values


def used_names(text: str) -> list[str]:
    return VARIABLE.findall(text)


def value_of(name: str, values: Mapping[str, Any]) -> Any:
    first, _, part = name.partition(".")
    value = values.get(first, "")
    if part:
        return value.get(part, "") if isinstance(value, dict) else ""
    return value


def as_text(value: Any) -> str:
    if isinstance(value, list):
        return "\n".join(as_text(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def fill(text: str, values: Mapping[str, Any]) -> Any:
    """Put the values into a text. If it is only one variable, return the value itself."""
    if only := VARIABLE.fullmatch(text.strip()):
        return value_of(only[1], values)
    # In one go, so that a value that looks like a variable stays as it is.
    return VARIABLE.sub(lambda found: as_text(value_of(found[1], values)), text)


def as_list(value: Any) -> list[Any]:
    """Make a list. Of a text, each line is an item, without its bullet or number."""
    if isinstance(value, list):
        return value
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line) for line in as_text(value).split("\n")]
    return [line.strip() for line in lines if line.strip()]


def holds(left: Any, test: Test, right: Any) -> bool:
    """Work out a condition. Small and capital letters are the same."""
    a, b = as_text(left).strip().casefold(), as_text(right).strip().casefold()
    match test:
        case "is_empty":
            return not a
        case "not_empty":
            return bool(a)
        case "contains":
            return b in a
        case "is" | "is_not":
            is_same = a.rstrip(".!") == b.rstrip(".!")
            return is_same if test == "is" else not is_same
    first, second = (
        len(value) if isinstance(value, list) else _number(value) for value in (left, right)
    )
    return first > second if test == "more" else first < second


def _number(value: Any) -> float:
    text = as_text(value).strip().replace(" ", "")
    text = text.replace(",", ".") if re.fullmatch(r"-?\d+,\d{1,2}", text) else text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        raise LumiError(f"“{as_text(value)[:60]}” is not a number, so it has no size.") from None


def read_when(text: str, now: datetime, zone: str) -> Moment | date:
    """Read a day or a time, such as 2026-03-07T15:00, tomorrow 09:00 or in 3 days."""
    text, here = " ".join(text.split()), now.astimezone(ZoneInfo(zone))
    found = re.fullmatch(
        r"(today|tomorrow|in (\d{1,3}) days?|\d{4}-\d{2}-\d{2})"
        r"(?:(?: at | |T)(\d{1,2}):(\d{2})(?::\d{2})?)?",
        text, re.IGNORECASE,
    )  # fmt: skip
    try:
        if not found:
            return Moment(at=datetime.fromisoformat(text), zone=zone)  # With a zone of its own.
        word = found[1].lower()
        if word[0].isdigit():
            day = date.fromisoformat(word)
        else:
            day = here.date() + timedelta(days=int(found[2] or (word == "tomorrow")))
        if found[3] is None:
            return day
        clock = time(int(found[3]), int(found[4]))
        return Moment(at=datetime.combine(day, clock, ZoneInfo(zone)), zone=zone)
    except ValueError:
        raise LumiError(f"“{text[:60]}” is not a time. {_WHEN}.") from None


# What can be wrong


@dataclass(frozen=True)
class Tool:
    """A tool of a plug-in or a tool server, as a workflow sees it."""

    title: str
    needed: tuple[str, ...] = ()
    is_reading: bool = False
    problem: str = ""
    """Why it cannot be used now."""


@dataclass(frozen=True)
class Known:
    """What there is on this computer."""

    assistants: Mapping[str, str] = field(default_factory=dict)
    tools: Mapping[str, Tool] = field(default_factory=dict)
    workflows: Mapping[UUID, Workflow] = field(default_factory=dict)
    folder_problem: Callable[[str], str] = lambda _: ""


@dataclass(frozen=True)
class Problem:
    text: str
    step: str = ""
    """The id of the step or of the trigger. Empty if it is about the whole workflow."""
    field: str = ""
    is_warning: bool = False
    """The workflow can run in spite of it."""


def check(workflow: Workflow, known: Known) -> list[Problem]:
    """Find everything that is missing or wrong, in the order of the steps."""
    found: list[Problem] = []
    if not workflow.steps:
        found.append(Problem("There is no step yet. Add one."))
    names = {*workflow.variables, *GIVEN}
    _check_steps(workflow.steps, names, known, found)
    if circle := _circle(workflow, known):
        found.append(Problem(f"It would call itself without an end: {circle}.", _caller(workflow)))
    for trigger in workflow.triggers:
        if text := _trigger_problem(trigger, workflow, known):
            found.append(Problem(text[1], trigger.id, text[0]))
    return found


def _check_steps(
    steps: Sequence[Step], names: set[str], known: Known, found: list[Problem]
) -> None:
    """`names` are the variables that have a value at this point. New ones are added to it."""
    for step in steps:

        def wrong(field: str, text: str, is_warning: bool = False, step: Step = step) -> None:
            found.append(Problem(text, step.id, field, is_warning))

        def texts(items: Mapping[str, str], wrong: Any = wrong, names: set[str] = names) -> None:
            for name, text in items.items():
                for used in used_names(text):
                    first, _, part = used.partition(".")
                    if first not in names:
                        wrong(name, f"{{{{{used}}}}} has no value at this point.")
                    elif part and (first != "trigger" or part not in TRIGGER_PARTS):
                        wrong(name, f"There is no {{{{{used}}}}}.")
                if re.search(r"\{\{|\}\}", VARIABLE.sub("", text)):
                    wrong(name, "A variable is written like {{name}}.")

        new = ""
        match step:
            case AssistantStep():
                if step.assistant not in known.assistants:
                    wrong("assistant", "This assistant does not exist here, or is off. Choose one.")
                if not step.ask.strip():
                    wrong("ask", "Say what the assistant should do.")
                texts({"ask": step.ask})
                new = step.save_as
            case ActionStep():
                _check_action(step, known, wrong)
                texts(step.values)
                new = step.save_as
            case ConditionStep():
                _check_test(step, wrong, texts)
                if not step.then and not step.otherwise:
                    wrong("then", "Nothing happens in either case. Add a step.")
                branches = [{*names}, {*names}]
                _check_steps(step.then, branches[0], known, found)
                _check_steps(step.otherwise, branches[1], known, found)
                names |= branches[0] | branches[1]
            case LoopStep():
                if step.how == "each":
                    if not step.over.strip():
                        wrong("over", "Loop has no list to go through. Pick a variable.")
                    if not step.item:
                        wrong("item", "Give the item a name, such as item.")
                    texts({"over": step.over})
                if not step.steps:
                    wrong("steps", "Nothing is repeated. Add a step inside the loop.")
                inside = names | ({step.item} if step.how == "each" and step.item else set())
                _check_steps(step.steps, inside, known, found)
                names |= inside - {step.item}
                if step.how == "until":
                    _check_test(step, wrong, texts)
            case VariableStep():
                if not step.name:
                    wrong("name", "Give the variable a name.")
                texts({"value": step.value})
                new = step.name
            case CallStep():
                other = known.workflows.get(step.workflow) if step.workflow else None
                if other is None:
                    wrong("workflow", "Choose the workflow that should run here.")
                else:
                    for name in step.values.keys() - other.variables.keys():
                        wrong("values", f"“{other.title}” has no variable {name}.", True)
                texts(step.values)
                new = step.save_as
            case ApprovalStep():
                if not step.text.strip():
                    wrong("text", "Say what you want to be asked.")
                if step.remind >= step.minutes:
                    wrong("remind", "It would never ring, because the time is over before.", True)
                texts({"text": step.text})
            case ParallelStep():
                if len(step.steps) < 2:
                    wrong("steps", "Side by side needs at least two steps.")
                after = set[str]()
                for inner in step.steps:  # They do not wait, so none can use what another makes.
                    own = {*names}
                    _check_steps([inner], own, known, found)
                    if twice := (own - names) & after:
                        wrong("steps", f"Two steps side by side set {sorted(twice)[0]}.")
                    after |= own - names
                names |= after
        if new:
            if new in GIVEN:
                wrong("save_as", f"{new} is a name that Lumi uses itself. Choose another.")
            names.add(new)


def _check_test(step: ConditionStep | LoopStep, wrong: Any, texts: Any) -> None:
    if not step.left.strip():
        wrong("left", "Say what should be compared.")
    if step.test not in WITHOUT_RIGHT and not step.right.strip():
        wrong("right", "Say what it should be compared with.")
    texts({"left": step.left, "right": step.right})


def _check_action(step: ActionStep, known: Known, wrong: Any) -> None:
    action = ACTIONS.get(step.do)
    if action is None:
        wrong("do", "Lumi does not know this action. Choose another.")
        return
    needed = [(item.name, item.label) for item in action.fields if item.is_needed]
    if step.do == "use_tool":
        tool = known.tools.get(step.tool)
        if tool is None:
            wrong("tool", "Choose a tool." if not step.tool else f"{step.tool} is not connected.")
            return
        if tool.problem:
            wrong("tool", tool.problem)
        needed = [(name, name) for name in tool.needed]
    for name, label in needed:
        if not step.values.get(name, "").strip():
            wrong(name, f"{label} is missing.")
    if folder := step.values.get("folder", "") if step.do == "list_files" else "":
        if not used_names(folder) and (problem := known.folder_problem(folder)):
            wrong("folder", problem)


def _trigger_problem(trigger: Trigger, workflow: Workflow, known: Known) -> tuple[str, str] | None:
    match trigger.kind:
        case "time" if trigger.start is None:
            return "start", "Say when it should start."
        case "file" | "inbox":
            if not trigger.folder.strip():
                return "folder", "Choose a folder."
            if problem := known.folder_problem(trigger.folder):
                return "folder", problem
        case "workflow":
            other = known.workflows.get(trigger.workflow) if trigger.workflow else None
            if other is None:
                return "workflow", "Choose the workflow after which this one starts."
            if _leads_to(other, workflow.id, known, 0):
                return "workflow", "The two would start each other without an end."
    return None


def _leads_to(start: Workflow, goal: UUID, known: Known, depth: int) -> bool:
    if start.id == goal or depth > 20:
        return True
    before = [item.workflow for item in start.triggers if item.kind == "workflow" and item.is_on]
    others = [known.workflows[one] for one in before if one and one in known.workflows]
    return any(_leads_to(other, goal, known, depth + 1) for other in others)


def _calls(workflow: Workflow) -> list[CallStep]:
    return [step for step in every_step(workflow.steps) if isinstance(step, CallStep)]


def _caller(workflow: Workflow) -> str:
    calls = _calls(workflow)
    return calls[0].id if calls else ""


def _circle(workflow: Workflow, known: Known) -> str:
    """Name the workflows of a circle, or of a chain that is too long."""

    def follow(now: Workflow, way: tuple[Workflow, ...]) -> str:
        if way and now.id == workflow.id or len(way) >= DEEPEST_CALL:
            return " → ".join(item.title for item in (*way, now))
        for call in _calls(now):
            if call.workflow and (other := known.workflows.get(call.workflow)):
                if circle := follow(other, (*way, now)):
                    return circle
        return ""

    return follow(workflow, ())


def digest(workflow: Workflow, known: Known) -> str:
    """A code for everything that a run would do. A simulation holds for this code only."""
    parts: list[Any] = []

    def add(now: Workflow, depth: int) -> None:
        saved = now.model_dump(mode="json", include={"steps", "variables", "on_failure"})
        for step in _steps_of(saved["steps"]):
            step.pop("title", None)
        parts.append(saved)
        for call in _calls(now):
            other = known.workflows.get(call.workflow) if call.workflow else None
            if other and depth < DEEPEST_CALL:
                add(other, depth + 1)

    add(workflow, 0)
    return sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:24]


def _steps_of(steps: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for step in steps:
        yield step
        for name in ("steps", "then", "otherwise"):
            if isinstance(step.get(name), list):  # In an approval, "then" is a word.
                yield from _steps_of(step[name])


# In words


def show(text: str) -> str:
    """Write variables as a reader wants them: Hello ‹name›."""
    return " ".join(VARIABLE.sub(lambda found: f"‹{found[1]}›", text).split())


def name_step(step: Step, known: Known) -> str:
    """The title of a step, or a short one that says what it does."""
    if step.title:
        return step.title
    match step:
        case AssistantStep():
            return f"Ask {known.assistants.get(step.assistant, 'an assistant')}"
        case ActionStep(do="use_tool"):
            tool = known.tools.get(step.tool)
            return f"Use {tool.title if tool else step.tool or 'a tool'}"
        case ActionStep():
            return ACTIONS[step.do].title if step.do in ACTIONS else "Do something"
        case ConditionStep():
            return f"If {_in_words(step)}"
        case LoopStep():
            if step.how == "until":
                return f"Repeat until {_in_words(step)}"
            return f"For each {step.item or 'item'} in {_short(step.over) or '…'}"
        case VariableStep():
            return f"Set {step.name or 'a variable'}"
        case CallStep():
            other = known.workflows.get(step.workflow) if step.workflow else None
            return f"Run “{other.title}”" if other else "Run a workflow"
        case ApprovalStep():
            return "Ask me"
    return "Side by side"


def _in_words(step: ConditionStep | LoopStep) -> str:
    right = "" if step.test in WITHOUT_RIGHT else f" {_short(step.right)}"
    return f"{_short(step.left) or '…'} {TESTS[step.test]}{right}"


def _short(text: str, most: int = 40) -> str:
    text = show(text)
    return f"{text[: most - 1]}…" if len(text) > most else text


THEN = {"stop": "it stops", "skip": "the next step is left out", "go_on": "it goes on"}


@dataclass(frozen=True)
class Sentence:
    step: str
    number: str
    """Such as 2.1 for the first step inside the second one."""
    text: str


def explain(workflow: Workflow, known: Known) -> list[Sentence]:
    """Say in plain words what a run will do, step by step."""
    said: list[Sentence] = []

    def add(steps: Sequence[Step], before: str, first: int = 1) -> None:
        for number, step in enumerate(steps, first):
            place = f"{before}{number}"
            said.append(Sentence(step.id, place, _describe(step, known)))
            if isinstance(step, ConditionStep):
                add(step.then, f"{place}.")
                if step.otherwise:
                    said.append(Sentence(step.id, place, "Otherwise:"))
                    add(step.otherwise, f"{place}.", len(step.then) + 1)
            else:
                add(inner_steps(step), f"{place}.")

    add(workflow.steps, "")
    return said


def _describe(step: Step, known: Known) -> str:
    keep = getattr(step, "save_as", "")
    end = f" Keep the result as ‹{keep}›." if keep else ""
    if step.if_fails == "go_on":
        end += " If this fails, go on."
    match step:
        case AssistantStep():
            who = known.assistants.get(step.assistant, "An assistant that is missing")
            return f"{who}: {_short(step.ask, 200)}{end}"
        case ActionStep():
            values = "; ".join(f"{k}: {_short(v, 80)}" for k, v in step.values.items() if v)
            return f"{name_step(step, known)}{f' ({values})' if values else ''}.{end}"
        case ConditionStep():
            return f"If {_in_words(step)}, then:"
        case LoopStep():
            how = f"Repeat until {_in_words(step)}"
            if step.how == "each":
                how = f"For each ‹{step.item}› in {_short(step.over)}"
            return f"{how}, at most {step.most} times:"
        case VariableStep():
            return f"Set ‹{step.name}› to “{_short(step.value, 80)}”.{end}"
        case ApprovalStep():
            asked = f"Ask you: “{_short(step.text, 200)}”"
            return f"{asked} Without an answer in {minutes(step.minutes)}, {THEN[step.then]}."
        case ParallelStep():
            return "Do these side by side:"
    return f"{name_step(step, known)}.{end}"


def minutes(count: int) -> str:
    for size, name in ((1440, "day"), (60, "hour")):
        if count % size == 0:
            return f"{count // size} {name}{'s' if count != size else ''}"
    return f"{count} minute{'s' if count != 1 else ''}"


def describe_trigger(trigger: Trigger, known: Known) -> str:
    match trigger.kind:
        case "time":
            if trigger.start is None:
                return "At a time"
            at, repeat = trigger.start.at, trigger.repeat
            if repeat is None:
                return f"Once on {at.day} {at:%b %Y} at {at:%H:%M}"
            every = f"Every {repeat.interval} {repeat.every}s" if repeat.interval > 1 else ""
            if repeat.every == "week":
                long = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
                        "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}  # fmt: skip
                days = ", ".join(long[day] for day in repeat.weekdays) or f"{at:%A}"
                return f"{every} on {days} {at:%H:%M}" if every else f"Every {days} {at:%H:%M}"
            return f"{every or f'Every {repeat.every}'} at {at:%H:%M}"
        case "file":
            return f"When {_files(trigger)} changes in {trigger.folder or '…'}"
        case "inbox":
            return f"When {_files(trigger)} arrives in {trigger.folder or '…'}"
        case "event":
            about = f" with “{trigger.words}”" if trigger.words else ""
            if trigger.when == "added":
                return f"When an event{about} is added to the calendar"
            before = f"{minutes(trigger.before)} before" if trigger.before else "When"
            return f"{before} an event{about} {trigger.when}"
    other = known.workflows.get(trigger.workflow) if trigger.workflow else None
    how = {"done": "is done", "failed": "has failed", "any": "has ended"}[trigger.result]
    return f"After “{other.title if other else '…'}” {how}"


def _files(trigger: Trigger) -> str:
    return "a file" if trigger.pattern in ("", "*") else f"a file {trigger.pattern}"


# Comparing two versions


@dataclass(frozen=True)
class Difference:
    change: str
    """added, removed, changed or moved."""
    what: str
    """step, trigger or workflow."""
    title: str
    before: str = ""
    after: str = ""
    step: str = ""


def compare(old: Workflow, new: Workflow, known: Known) -> list[Difference]:
    """Say what is different, by the ids of the steps. A new title alone is a change too."""
    found: list[Difference] = []
    for name in ("title", "description", "on_failure", "variables"):
        before, after = getattr(old, name), getattr(new, name)
        if before != after:
            words = [as_text(value)[:300] for value in (before, after)]
            found.append(Difference("changed", "workflow", name.replace("_", " "), *words))
    triggers = [{item.id: item for item in one.triggers} for one in (old, new)]
    for key in dict.fromkeys([*triggers[0], *triggers[1]]):
        a, b = triggers[0].get(key), triggers[1].get(key)
        if a != b:
            said = [
                ""
                if item is None
                else describe_trigger(item, known) + ("" if item.is_on else " (off)")
                for item in (a, b)
            ]
            change = "added" if a is None else "removed" if b is None else "changed"
            if change == "changed" and said[0] == said[1]:
                said = [
                    json.dumps(x.model_dump(mode="json"), ensure_ascii=False) for x in (a, b) if x
                ]
            found.append(Difference(change, "trigger", said[1] or said[0], said[0], said[1], key))
    first, second = _places(old.steps), _places(new.steps)
    order = [[key for key in one if key in first and key in second] for one in (first, second)]
    kept = {
        order[0][n]
        for block in SequenceMatcher(None, order[0], order[1], autojunk=False).get_matching_blocks()
        for n in range(block.a, block.a + block.size)
    }
    for key in dict.fromkeys([*first, *second]):
        if key not in second:
            step = first[key][0]
            text = _describe(step, known)
            found.append(Difference("removed", "step", name_step(step, known), text, step=key))
        elif key not in first:
            step = second[key][0]
            text = _describe(step, known)
            found.append(Difference("added", "step", name_step(step, known), "", text, key))
        else:
            (a_step, a_place), (b_step, b_place) = first[key], second[key]
            title = name_step(b_step, known)
            for before, after in _changed_fields(a_step, b_step, known):
                found.append(Difference("changed", "step", title, before, after, key))
            if a_place != b_place or key not in kept:
                found.append(Difference("moved", "step", title, a_place, b_place, key))
    return found


def _places(
    steps: Sequence[Step], inside: str = "On the first level"
) -> dict[str, tuple[Step, str]]:
    found: dict[str, tuple[Step, str]] = {}
    for step in steps:
        found[step.id] = step, inside
        name = step.title or step.kind
        if isinstance(step, ConditionStep):
            found |= _places(step.then, f"In {name}, if it is true")
            found |= _places(step.otherwise, f"In {name}, otherwise")
        else:
            found |= _places(inner_steps(step), f"In {name}")
    return found


def _changed_fields(a: Step, b: Step, known: Known) -> list[tuple[str, str]]:
    if a.kind != b.kind:
        return [(_describe(a, known), _describe(b, known))]
    inside = {"steps", "then", "otherwise"} if a.kind != "approval" else set()
    one, two = (step.model_dump(mode="json", exclude=inside | {"id", "kind"}) for step in (a, b))
    flat = [
        {**{k: v for k, v in x.items() if k != "values"}, **x.get("values", {})} for x in (one, two)
    ]
    changed = []
    for name in dict.fromkeys([*flat[0], *flat[1]]):
        before, after = (as_text(x.get(name)) for x in flat)
        if before != after:
            label = name.replace("_", " ")
            changed.append((f"{label}: {before or 'nothing'}", f"{label}: {after or 'nothing'}"))
    return changed


def now_values(at: datetime, zone: str) -> dict[str, Any]:
    """The time as variables. It stays the same for a whole run, also after a long break."""
    here = at.astimezone(ZoneInfo(zone))
    return {
        "today": here.date().isoformat(),
        "tomorrow": (here.date() + timedelta(days=1)).isoformat(),
        "now": here.strftime("%Y-%m-%dT%H:%M"),
    }
