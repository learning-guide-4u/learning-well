"""Turns the transcript of a meeting into decisions, tasks and quotes, and follows the promises.

Every decision and every task points to lines of the transcript. The quotes are taken from these
lines and not from the model, so nobody gets words that they did not say.

The same transcript is never worked on twice, and a promise that already has a task gets no second
one, also if the words of the model differ the next time.
"""

import re
from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid5

from app.core.errors import LumiError
from app.core.records import Role, Task, new_record
from app.repositories.index import Passage
from app.repositories.records import RecordStore
from app.repositories.runs import Followed, Promise, Run, RunStore
from app.repositories.safety import Operation
from app.services.connections import find_names
from app.services.retrieval import STOP_WORDS, stem, stems
from app.services.runs import Flow, Given, State, Step, data, items, latest, reviews, words
from app.services.safety import HeldError, Safety, as_content
from app.services.shield import cut_orders

PROMISE_IDS = UUID("7d0f5f0a-3a52-4a53-9d0c-1b7f6f2f9c55")
MOST_MEETINGS = 200
MOST_OPEN = 60
LONG_OPEN = timedelta(days=7)
ALIKE = 0.6
"""From here on, two short texts mean the same. It is the share of words that both have."""

_CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?"
_NAME = r"[^\W\d_][^\s:/<>\[\]]*(?: [^\s:/<>\[\]]+){0,3}"
_TIMING = re.compile(rf"^({_CLOCK})\s*-->\s*{_CLOCK}")
_VOICE = re.compile(r"^<v(?:\.[\w.]+)? ([^>]+)>(.*)$")
_HEADER = re.compile(rf"^({_NAME})\s+[\[(]?({_CLOCK})[\])]?\s*(?:[AaPp][Mm])?$")
_SPOKEN = re.compile(
    rf"^[-*•]?\s*(?:[\[(]?({_CLOCK})[\])]?\s*[-–]?\s*)?(?:({_NAME})\s*(?:[\[(]({_CLOCK})[\])])?\s*:\s+)?"
    r"(.*)$"
)
# These stand before a colon too, but nobody has this name.
_NO_PERSON = set(
    "note notes decision decisions action actions agenda date time topic subject title attendees "
    "participants present location duration summary todo re fyi next question answer ps".split()
)

DECISIONS = """\
You read the transcript of a meeting. Find what was decided.
- A decision is something that the group settled. A proposal without an agreement is not one.
- People change their minds. Only what holds at the end of the meeting counts.
- `lines`: the numbers of the lines that prove it, the most important one first.
Reply in this form: {"decisions": [{"text": "...", "lines": [12, 14]}]}
"""
ACTIONS = """\
You read the transcript of a meeting. Find each piece of work that somebody took on or was given.
- Also find promises in passing, such as "I'll sort that". Say what "that" is, from the context.
- `owner`: who does it, with the name from the transcript. If it changes hands later, only the last
  owner counts. If nobody took it, leave it empty.
- `due`: a day like 2026-03-07, worked out from the day of the meeting. Only if somebody named a
  time. Otherwise leave it empty.
- `is_sure`: false if people talked over each other, or if it is unclear who does what.
- `title`: short, begins with a verb, and is clear without the transcript.
- `lines`: the numbers of the lines that prove it, the most important one first.
- `closed`: open promises from earlier meetings that are done now, by what is said here.
Name each piece of work once, also if it comes up several times.
Reply in this form: {"actions": [{"title": "...", "owner": "...", "due": "", "is_sure": true,
"lines": [12]}], "closed": [{"promise": 3, "lines": [40]}]}
"""
TOPICS = """\
You read the transcript of a meeting. Name the 3 to 8 main topics.
- `topic`: two to five words, such as "Rollback ownership". If a topic is in the list of earlier
  topics, use exactly the same words.
- `is_decided`: true if the open question about it was settled in this meeting.
- `lines`: where it comes up.
Reply in this form: {"topics": [{"topic": "...", "is_decided": false, "lines": [3, 18]}]}
"""
CHECK = """\
It is a list of decisions and actions from the transcript of a meeting. Look for these mistakes:
- a promise that is missing, above all one said in passing
- a wrong owner, because the work changed hands later
- a decision that was only proposed, or taken back later
- a due day that nobody named, or that was worked out wrongly
- the same thing twice, or lines that do not prove it
"""
REVISE = """\
Correct the list of decisions and actions. Change only what the problems are about, if they are
right. Reply with the whole list in the same form:
{"decisions": [{"text": "...", "lines": [12]}], "actions": [{"title": "...", "owner": "...",
"due": "", "is_sure": true, "lines": [12]}]}
"""
SUMMARY = """\
Write a summary of a meeting for somebody who was not there: 2 to 5 short sentences. Say what was
agreed, what is still open, and what happens next. Say plainly if something has no owner.
Reply in this form: {"summary": "..."}
"""


def meeting_key(text: str) -> str:
    """The same words give the same key, also if spaces, signs or line breaks differ."""
    return sha256(" ".join(re.findall(r"\w+", text.casefold())).encode()).hexdigest()


def read_transcript(text: str) -> list[dict[str, Any]]:
    """Split a transcript into what each person said. It knows the usual forms, and subtitles."""
    said: list[dict[str, Any]] = []
    who = at = ""
    is_new = True
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "NOTE ")) or line.isdigit():
            is_new = is_new or not line
            continue
        if timing := _TIMING.match(line):
            at, is_new = _short(timing[1]), True
            continue
        if header := _HEADER.match(line):
            who, at, is_new = _speaker(header[1]) or who, _short(header[2]), True
            continue
        if voice := _VOICE.match(line):
            who, line, is_new = _speaker(voice[1]), voice[2].replace("</v>", ""), True
        else:
            spoken = _SPOKEN.match(line)
            assert spoken
            name = _speaker(spoken[2] or "")
            if time := spoken[1] or spoken[3]:
                at = _short(time)
            if spoken[2] and not name:  # Such as "Decision: ...", which belongs to the text.
                line = line[spoken.end(1) :].lstrip(" ])-–") if spoken[1] else line
            else:
                line = spoken[4]
            if name or spoken[1]:
                who, is_new = name or who, True
        if not (line := re.sub(r"</?[a-z][^>]*>", "", line).strip()):
            continue
        last = said[-1] if said else None
        if last and not is_new and last["who"] == who and len(last["text"]) < 500:
            last["text"] += f" {line}"
        else:
            said.append({"who": who, "at": at, "text": line[:4000]})
        is_new = False
    return said


def _short(time: str) -> str:
    """00:12:40.000 becomes 12:40."""
    short = re.sub(r"[.,]\d+$", "", time)
    return re.sub(r"^(?:00:(?=\d+:))?0?(?=\d)", "", short)


def _speaker(name: str) -> str:
    name = " ".join(name.split())
    first = name.split(" ")[0].lower() if name else ""
    is_name = name and len(name) <= 40 and not name[0].islower() and first not in _NO_PERSON
    return name if is_name else ""


def people_in(said: Sequence[dict[str, Any]]) -> dict[str, str]:
    """Say who is meant by each name. "Rohan" is "Rohan Mehta" if there is only one Rohan."""
    names = dict.fromkeys(line["who"] for line in said if line["who"])
    full = Counter(name.split()[0].casefold() for name in names if " " in name)
    meant: dict[str, str] = {}
    for name in names:
        whole = [n for n in names if " " in n and n.split()[0].casefold() == name.casefold()]
        only = " " not in name and full[name.casefold()] == 1
        same = next((n for n in meant.values() if n.casefold() == name.casefold()), name)
        meant[name] = whole[0] if only else same
    return meant


def alike(one: str, two: str) -> float:
    """How much two short texts have in common, from 0 to 1."""
    first, second = ({s for s in stems(text) if s not in _LITTLE} for text in (one, two))
    return len(first & second) / len(first | second) if first and second else 0.0


_LITTLE = {stem(word) for word in STOP_WORDS}


class Meetings:
    """The recipe for the notes of a meeting, and what Lumi knows over many of them."""

    def __init__(self, store: RunStore, records: RecordStore, safety: Safety) -> None:
        self._store, self._records, self._safety = store, records, safety

    def build(self, flow: Flow) -> Any:
        from langgraph.graph import END, START, StateGraph

        async def add(_: Step, given: Given) -> Any:
            found = latest(given, given["decisions"] | given["actions"])
            if not flow.run.is_main:
                return {"added": [], "waits": True}
            shown = _shown(given["split"], found)

            async def work() -> Any:
                added = await self._add_tasks(flow.run, shown)
                new = [item["task_id"] for item in added if item["state"] == "added"]
                return added, [{"id": task_id, "before": None} for task_id in new]

            try:
                return {"added": await self._safety.carry_out(_to_keep(flow.run, shown), work)}
            except HeldError:
                return {"added": [], "waits": True}

        graph: Any = StateGraph(State)
        graph.add_node("read", flow.node("read", "Read the transcript", 1, self._read))
        graph.add_node("split", flow.node("split", "Split by speaker", 2, _split, ["read"]))
        for name, title, work in (
            ("decisions", "Find decisions", _find_decisions),
            ("actions", "Find actions", self._find_actions),
            ("topics", "Find topics", self._find_topics),
        ):
            graph.add_node(name, flow.node(name, title, 3, work, ["split"]))
            graph.add_edge("split", name)
        graph.add_node("found", _nothing)
        graph.add_node("checked", _nothing)
        graph.add_edge(START, "read")
        graph.add_edge("read", "split")
        graph.add_edge(["decisions", "actions", "topics"], "found")
        needs = ["split", "decisions", "actions"]
        flow.add_review(graph, "found", "checked", 4, needs, _to_check, _revise, _mistakes)
        graph.add_node("tasks", flow.node("tasks", "Add tasks", 20, add, needs, reviews()))
        graph.add_node(
            "summary", flow.node("summary", "Write the summary", 20, _sum_up, needs, reviews())
        )
        for name in ("tasks", "summary"):
            graph.add_edge("checked", name)
            graph.add_edge(name, END)
        return graph

    def result(self, run: Run, results: Given) -> dict[str, Any] | None:
        if not any(name in results for name in ("decisions", "actions", "topics")):
            return None
        split = results["split"]
        first = results.get("decisions", {}) | results.get("actions", {})
        found = _shown(split, latest(results, first))
        tasks = results.get("tasks", {})
        for action, added in zip(found["actions"], tasks.get("added", []), strict=False):
            action |= added
        topics = [
            {**item, "quotes": _quotes(split, item["lines"][:3])}
            for item in results.get("topics", {}).get("topics", [])
        ]
        return {
            "day": run.input["day"],
            "minutes": split["minutes"],
            "people": split["people"],
            "summary": results.get("summary", {}).get("summary", ""),
            **found,
            "closed": results.get("actions", {}).get("closed", []),
            "topics": topics,
            "projects": split["projects"],
            "waits": bool(tasks.get("waits")),
            "open_problems": _still_open(run, results),
        }

    def lines(self, result: Given) -> list[str]:
        lines = [*filter(None, re.split(r"(?<=[.!?])\s+", result.get("summary", "")))]
        lines += [f"Decided: {item['text']}" for item in result.get("decisions", [])]
        for item in result.get("actions", []):
            due = f", due {item['due']}" if item["due"] else ""
            lines.append(f"Action: {item['title']} ({item['owner'] or 'no owner'}{due})")
        return [*lines, *(f"Topic: {item['topic']}" for item in result.get("topics", []))]

    async def keep(self, run: Run) -> dict[str, Any] | None:
        """The tasks of a replay are added only now, when the user has chosen it."""
        result = run.result
        if not result or not result["waits"]:
            return None
        added = await self._add_tasks(run, result)
        for action, item in zip(result["actions"], added, strict=True):
            action |= item
        await self._safety.settle(_to_keep(run, result).id)
        return {**result, "waits": False}

    # The steps

    async def _read(self, step: Step, _: Given) -> Any:
        said = read_transcript(step.run.input["text"])
        if not said:
            raise LumiError("There is nothing in this transcript that Lumi can read.")
        orders = cut_orders("\n".join(line["text"] for line in said))[1]
        await self._safety.found_orders(orders, f"the transcript “{step.run.title}”", is_cut=False)
        return {"said": said}

    async def _find_actions(self, step: Step, given: Given) -> Any:
        split = given["split"]
        followed = [item for item in await self._store.promises() if item.is_open][-MOST_OPEN:]
        known = "\n".join(
            f"{n}. {item.promise.title} ({item.promise.owner or 'no owner'})"
            for n, item in enumerate(followed, 1)
        )
        told = f"Open promises from earlier meetings:\n{data(known or 'none')}\n\n"
        said = await step.ask(ACTIONS, f"{told}{_told(step.run, split)}")
        closed = []
        for item in items(said, "closed"):
            number, lines = item.get("promise"), _lines(item, split)
            if isinstance(number, int) and 0 < number <= len(followed) and lines:
                promise = followed[number - 1].promise
                closed.append(
                    {
                        "task_id": str(promise.task_id),
                        "title": promise.title,
                        "quotes": _quotes(split, lines[:2]),
                    }
                )
        return {"actions": _actions(said, split, step.run.input["day"]), "closed": closed}

    async def _find_topics(self, step: Step, given: Given) -> Any:
        split = given["split"]
        known = Counter(
            topic["topic"]
            for run in await self._all()
            if run.id != step.run.id
            for topic in (run.result or {}).get("topics", [])
        )
        names = "\n".join(name for name, _ in known.most_common(40))
        told = f"Topics of earlier meetings:\n{data(names or 'none')}\n\n{_told(step.run, split)}"
        said = await step.ask(TOPICS, told)
        topics = [
            {
                "topic": words(item.get("topic"), 80),
                "is_decided": item.get("is_decided") is True,
                "lines": lines,
            }
            for item in items(said, "topics")
            if words(item.get("topic")) and (lines := _lines(item, split))
        ]
        return {"topics": topics[:8]}

    async def _add_tasks(self, run: Run, found: dict[str, Any]) -> list[dict[str, Any]]:
        """Make a task for each action, unless the same promise has one already."""
        actions = found["actions"]
        mine = await self._store.promises(run.key)
        others = [
            item
            for item in await self._store.promises()
            if item.is_open and item.promise.meeting_key != run.key
        ]
        partner = _pair(actions, mine)
        added = []
        for place, action in enumerate(actions):
            if known := partner.get(place):
                state = "deleted" if known.is_deleted else "known"
                added.append({"task_id": str(known.promise.task_id), "state": state})
                continue
            earlier = next(
                (
                    item
                    for item in others
                    if alike(action["title"], item.promise.title) >= ALIKE
                    and _may_be_same(action["owner"], item.promise.owner)
                ),
                None,
            )
            quote = action["quotes"][0]["text"] if action["quotes"] else ""
            name = f"{run.key} {action['title'].casefold()} {action['lines']}"
            promise_id = uuid5(PROMISE_IDS, name)
            task_id = earlier.promise.task_id if earlier else uuid5(promise_id, "task")
            if not earlier:
                await self._create_task(run, action, task_id, quote)
            await self._store.add_promise(
                Promise(
                    promise_id,
                    run.key,
                    run.title,
                    date.fromisoformat(run.input["day"]),
                    action["title"],
                    action["owner"],
                    action["lines"],
                    quote,
                    task_id,
                )
            )
            added.append({"task_id": str(task_id), "state": "followed" if earlier else "added"})
        return added

    async def _create_task(
        self, run: Run, action: dict[str, Any], task_id: UUID, quote: str
    ) -> None:
        if await self._records.known_ids([task_id]):
            return  # Lumi ended right after this, or the user has deleted it since.
        owner = action["owner"] or "nobody yet"
        notes = [f"Owner: {owner}", f"From the meeting “{run.title}”, {run.input['day']}"]
        notes += [f"“{quote[:1000]}”"] if quote else []
        notes += [] if action["is_sure"] else ["Please check: this was not clear in the meeting."]
        task = new_record(
            "task",
            {
                "id": task_id,
                "title": action["title"],
                "due": action["due"] or None,
                "notes": "\n".join(notes),
            },
        )
        assert isinstance(task, Task)
        await self._records.create(task, Role.ASSISTANT, str(task_id))

    # Over many meetings

    async def _all(self) -> list[Run]:
        runs, _ = await self._store.runs("meeting", True, 0, MOST_MEETINGS)
        return [run for run in runs if run.result]

    async def overview(self) -> dict[str, Any]:
        """What comes up again and again, and which promises are still open. Always worked out anew,
        so that it is right also after a meeting or a task was deleted."""
        runs = await self._all()
        groups: list[list[tuple[Run, dict[str, Any]]]] = []
        projects: Counter[str] = Counter()
        for run in runs:
            result = run.result or {}
            projects.update(result.get("projects", []))
            for topic in result.get("topics", []):
                name = topic["topic"]
                group = next((g for g in groups if alike(name, g[0][1]["topic"]) >= ALIKE), None)
                if group is None:
                    groups.append([(run, topic)])
                elif group[-1][0].id != run.id:  # Once for each meeting is enough.
                    group.append((run, topic))
        trends = []
        for group in groups:
            is_open = not group[0][1]["is_decided"]  # The newest meeting comes first.
            undecided = sum(not topic["is_decided"] for _, topic in group)
            if len(group) < 2:
                continue
            how = "and is still open" if is_open else "and is settled now"
            how = "without a decision" if undecided == len(group) else how
            trends.append(
                {
                    "topic": group[0][1]["topic"],
                    "meetings": len(group),
                    "of": len(runs),
                    "is_open": is_open,
                    "text": f"came up in {len(group)} of {len(runs)} meetings {how}.",
                    "runs": [str(run.id) for run, _ in group],
                }
            )
        trends.sort(key=lambda item: (not item["is_open"], -int(str(item["meetings"]))))
        return {
            "trends": trends[:12],
            "projects": [
                {"name": name, "meetings": count, "of": len(runs)}
                for name, count in projects.most_common(8)
                if count > 1
            ],
            "promises": self.open_promises(await self._store.promises()),
        }

    async def reminder(self, today: date) -> str:
        """Lines for the briefing: promises that are open for more than a week and have no date.

        Those with a date are in the briefing anyway, as tasks.
        """
        old = (today - LONG_OPEN).isoformat()
        forgotten = [
            f"{item['title']} ({item['owner'] or 'no owner'}, since {item['since']})"
            for item in self.open_promises(await self._store.promises())
            if not item["due"] and item["since"] <= old
        ]
        if not forgotten:
            return ""
        lines = ["", "", f"Promised in meetings, still open: {len(forgotten)}", *forgotten[:10]]
        return "\n".join(lines)

    @staticmethod
    def open_promises(followed: Sequence[Followed]) -> list[dict[str, Any]]:
        """List each open task once, with all meetings in which it was promised, the oldest first"""
        found: dict[UUID, dict[str, Any]] = {}
        for item in followed:
            if not item.is_open:
                continue
            promise = item.promise
            due = item.task["due"]
            entry = found.setdefault(
                promise.task_id,
                {
                    "task_id": str(promise.task_id),
                    "title": item.task["title"],
                    "due": due["at"][:10] if isinstance(due, dict) else due or "",
                    "since": promise.said_on.isoformat(),
                    "meetings": [],
                },
            )
            entry["owner"] = promise.owner  # The last meeting knows best who does it now.
            entry["meetings"].append(promise.meeting)
        return [*found.values()]


async def _nothing(_: State) -> dict[str, Any]:
    """A point where steps meet. Nothing is done here."""
    return {}


def _to_keep(run: Run, found: Given) -> Operation:
    """The tasks of a meeting are one question, not one for each task."""
    titles = [f"{item['title']} ({item['owner'] or 'no owner'})" for item in found["actions"]]
    return Operation(
        uuid5(run.id, "tasks"),
        "meeting",
        f"Add {len(titles)} tasks from “{run.title}”"[:300],
        as_content("keep", "write", "tasks", run=run.id),
        str(run.id),
        lines=titles,
    )


async def _split(step: Step, given: Given) -> Any:
    said = given["read"]["said"]
    meant = people_in(said)
    lines = [{**line, "who": meant.get(line["who"], "")} for line in said]
    count = Counter(line["who"] for line in lines if line["who"])
    text = "\n".join(line["text"] for line in lines)
    # The same rules as for the connections between documents tell what a project is.
    names = find_names("", [Passage(text, "")], ())
    projects = [name for kind, name in names if kind == "project"]
    return {
        "said": lines,
        "people": [{"name": name, "times": times} for name, times in count.most_common(50)],
        "nameless": sum(not line["who"] for line in lines),
        "minutes": _length([line["at"] for line in lines if line["at"]]),
        "projects": projects[:20],
    }


def _length(times: Sequence[str]) -> int:
    """How many minutes it took. 10:15 can be a time of the day, or ten minutes after the start."""
    found = [[int(part) for part in time.split(":")] for time in times]
    if not found:
        return 0
    is_day = all(6 <= parts[0] <= 23 for parts in found)
    minutes = [
        parts[0] * 60 + parts[1] if is_day or len(parts) == 3 else parts[0] for parts in found
    ]
    return max(minutes) - min(minutes)


async def _find_decisions(step: Step, given: Given) -> Any:
    split = given["split"]
    said = await step.ask(DECISIONS, _told(step.run, split))
    return {"decisions": _decisions(said, split)}


async def _revise(step: Step, given: Given) -> Any:
    split = given["split"]
    found = latest(given, given["decisions"] | given["actions"])
    problems = next(given[f"check {n}"] for n in (3, 2, 1) if f"check {n}" in given)
    listed = "\n".join(f"- {problem}" for problem in problems)
    told = f"{_told(step.run, split)}\n\nThe list:\n{data(_listed(found))}\n\nProblems:\n{listed}"
    said = await step.ask(REVISE, told)
    actions = _actions(said, split, step.run.input["day"])
    if not actions and found["actions"] and not items(said, "decisions"):
        raise LumiError("The model lost the list while it corrected it. Resume to try again.")
    return {"decisions": _decisions(said, split), "actions": actions}


async def _sum_up(step: Step, given: Given) -> Any:
    found = latest(given, given["decisions"] | given["actions"])
    told = f"{_told(step.run, given['split'])}\n\nWhat was found:\n{data(_listed(found))}"
    summary = words((await step.ask(SUMMARY, told)).get("summary"), 2000)
    if not summary:
        raise LumiError("The model gave no summary. Resume to try again.")
    return {"summary": summary}


def _to_check(given: Given) -> tuple[str, str]:
    found = latest(given, given["decisions"] | given["actions"])
    told = f"Transcript:\n{data(_numbered(given['split']))}\n\nThe list:\n{data(_listed(found))}"
    return CHECK, told


def _mistakes(given: Given) -> list[str]:
    """Mistakes that need no model to be found."""
    actions = latest(given, given["decisions"] | given["actions"])["actions"]
    return [
        f"“{one['title']}” and “{two['title']}” seem to be the same."
        for place, one in enumerate(actions)
        for two in actions[place + 1 :]
        if alike(one["title"], two["title"]) >= 0.8 and one["owner"] == two["owner"]
    ]


def _still_open(run: Run, results: Given) -> list[str]:
    """Problems of the last check that nobody corrected, because the limit was reached."""
    rounds = int(run.settings.get("checks", 1))
    last = results.get(f"check {rounds}", [])
    return [] if f"revise {rounds}" in results else [*last]


def _numbered(split: Given) -> str:
    return "\n".join(
        f"[{n}] {line['who'] or 'Unknown'}{line['at'] and f' ({line["at"]})'}: {line['text']}"
        for n, line in enumerate(split["said"], 1)
    )


def _told(run: Run, split: Given) -> str:
    day = date.fromisoformat(run.input["day"])
    return f"Day of the meeting: {day:%A}, {day}\nTranscript:\n{data(_numbered(split))}"


def _listed(found: Given) -> str:
    lines = [f"Decision: {item['text']} (lines {item['lines']})" for item in found["decisions"]]
    for item in found["actions"]:
        sure = "" if item["is_sure"] else ", not sure"
        lines.append(
            f"Action: {item['title']} (owner: {item['owner'] or 'nobody'}, due: "
            f"{item['due'] or 'not said'}{sure}, lines {item['lines']})"
        )
    return "\n".join(lines) or "It is empty."


def _lines(item: Given, split: Given) -> list[int]:
    """The numbers of lines that really exist."""
    found = item.get("lines")
    numbers = found if isinstance(found, list) else [found]
    there = range(1, len(split["said"]) + 1)
    return [*dict.fromkeys(n for n in numbers if isinstance(n, int) and n in there)][:12]


def _quotes(split: Given, lines: Sequence[int]) -> list[dict[str, Any]]:
    return [{"line": n, **split["said"][n - 1]} for n in lines]


def _decisions(said: Given, split: Given) -> list[dict[str, Any]]:
    """Without a line that proves it, a decision is not shown."""
    return [
        {"text": text, "lines": lines}
        for item in items(said, "decisions")
        if (text := words(item.get("text"), 500)) and (lines := _lines(item, split))
    ][:50]


def _actions(said: Given, split: Given, day: str) -> list[dict[str, Any]]:
    first, everything = date.fromisoformat(day), _numbered(split).casefold()
    people = {person["name"].casefold(): person["name"] for person in split["people"]}
    found = []
    for item in items(said, "actions"):
        title, lines = words(item.get("title"), 200), _lines(item, split)
        if not title or not lines:
            continue
        owner, is_sure = words(item.get("owner"), 80), item.get("is_sure") is not False
        full = [n for n in people if n.split()[0] == owner.casefold()]
        owner = people.get(owner.casefold()) or (people[full[0]] if len(full) == 1 else owner)
        if owner and owner.casefold() not in everything:  # Nobody with this name is there.
            owner, is_sure = "", False
        due = str(item.get("due") or "")
        try:
            is_possible = first <= date.fromisoformat(due) <= first + timedelta(days=730)
        except ValueError:
            is_possible = not due
        found.append(
            {
                "title": title,
                "owner": owner,
                "due": due if is_possible else "",
                "is_sure": is_sure and is_possible and bool(owner),
                "lines": lines,
            }
        )
    return found[:50]


def _shown(split: Given, found: Given) -> dict[str, Any]:
    return {
        name: [
            {**item, "quotes": _quotes(split, item["lines"][:3])} for item in found.get(name, [])
        ]
        for name in ("decisions", "actions")
    }


def _may_be_same(one: str, two: str) -> bool:
    return not one or not two or one.casefold() == two.casefold()


def _pair(actions: Sequence[dict[str, Any]], known: Sequence[Followed]) -> dict[int, Followed]:
    """Find for each action the promise from an earlier run of the same meeting, the best first.

    The words may differ from run to run. So the lines of the transcript count too.
    """
    rated = []
    for place, action in enumerate(actions):
        for number, item in enumerate(known):
            words_alike = alike(action["title"], item.promise.title)
            is_same_line = bool({*action["lines"]} & {*item.promise.lines})
            if words_alike >= 0.5 or (is_same_line and words_alike >= 0.2):
                rated.append((words_alike + is_same_line, place, number))
    partner: dict[int, Followed] = {}
    taken = set[int]()
    for _, place, number in sorted(rated, key=lambda item: -item[0]):
        if place not in partner and number not in taken:
            partner[place] = known[number]
            taken.add(number)
    return partner
