"""Starts workflows: at a time, for a changed or new file, for an event, or after another workflow.

Lumi looks once a second. What each trigger has seen is saved, so the same thing never starts a
workflow twice, and what happened while Lumi was off is noticed at the next start. Times that were
missed follow the same rules as a reminder. New events come through the hooks of M3, which are saved
in the same moment as the event itself.

When a trigger is switched on or changed, everything that is there already counts as seen.
"""

import asyncio
import logging
import os
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from app.core.boundary import Boundary
from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import Event, Moment, Reminder, Trigger, Workflow, new_record
from app.repositories.hooks import HookError, HookMessage, HookStore
from app.repositories.records import RecordStore
from app.repositories.work import Plan
from app.repositories.workflows import WorkflowStore
from app.services.calendar import read_calendar
from app.services.schedules import make_plan
from app.services.workflows import Workflows

LOOK_EVERY_SECONDS = 1.0
FILES_EVERY, EVENTS_EVERY = 3, 15
"""Looks between two looks at the folders and at the calendar."""
MOST_FILES, MOST_NEW = 2000, 20
"""So many files a watched folder may hold, and so many starts one look can bring."""
MOST_PER_HOUR = 60
DEEPEST_CHAIN = 5
SAVE_EVERY = timedelta(minutes=5)
LATE = timedelta(days=1)
"""An event that began while Lumi was off still counts for so long."""
HOOK, INTERNAL = "Workflows of Lumi", "lumi:workflows"
UNFINISHED = (".tmp", ".part", ".partial", ".crdownload", ".download")

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Start:
    """A reason to start a workflow."""

    key: str
    """Names the reason. The same one never counts twice."""
    about: dict[str, str]
    depth: int = 0


class Triggers:
    def __init__(
        self,
        workflows: Workflows,
        store: WorkflowStore,
        records: RecordStore,
        hooks: HookStore,
    ) -> None:
        self._workflows, self._store = workflows, store
        self._records, self._hooks = records, hooks
        self._look = 0
        self._sizes: dict[str, str] = {}
        """Files that are new since the last look. One that still grows is not ready."""
        self._starts: dict[UUID, list[datetime]] = {}

    async def watch(self) -> None:
        while True:
            try:
                await self._workflows.look_at_answers()
                await self.look(datetime.now(UTC))
            except Exception:
                logger.exception("Lumi could not look after the workflows. It tries again")
            await asyncio.sleep(LOOK_EVERY_SECONDS)

    async def look(self, now: datetime) -> None:
        """Look at all triggers once, and start what is due."""
        workflows = await self._records.reuse("workflows", self._workflows.all)
        states = await self._store.trigger_states()
        there = {
            (workflow.id, trigger.id): (workflow, trigger)
            for workflow in workflows
            for trigger in workflow.triggers
            if trigger.is_on
        }
        for workflow_id, trigger_id in states.keys() - there.keys():
            await self._store.forget_trigger(workflow_id, trigger_id)
        await self._want_events([trigger for _, trigger in there.values()])
        gate = None
        for key, (workflow, trigger) in there.items():
            is_files = trigger.kind in ("file", "inbox")
            wait = FILES_EVERY if is_files else EVENTS_EVERY if trigger.kind == "event" else 1
            state = states.get(key)
            rule = _rule(workflow, trigger)
            is_new = state is None or state.get("rule") != rule
            if not is_new and self._look % wait:
                continue
            if is_files and gate is None:
                gate = await self._workflows.files.gate()
            old = {} if is_new or state is None else state
            try:
                new, starts = await self._find(workflow, trigger, old, now, gate)
            except LumiError as error:  # Such as a folder that is not allowed any more.
                new, starts = {**old, "problem": str(error)}, []
            new["rule"] = rule
            if starts and len(self._recent(workflow.id, now)) >= MOST_PER_HOUR:
                new = {
                    **old,
                    "rule": rule,
                    "problem": "It started too often in this hour, so it waits.",
                }
                starts = []
            for start in starts:
                self._recent(workflow.id, now).append(now)
                await self._start(workflow, trigger, start)
            # Saved after the starts. If Lumi ends in between, the ids of the runs are the same.
            if new != state:
                await self._store.save_trigger(workflow.id, trigger.id, new)
        self._look += 1

    async def hear(self, message: HookMessage) -> tuple[bool, str]:
        """An event was added to the calendar. The hooks tell this, and repeat it if it fails."""
        event = new_record("event", message.content["record"])
        assert isinstance(event, Event)
        count = 0
        for workflow in await self._workflows.all():
            for trigger in workflow.triggers:
                if trigger.kind == "event" and trigger.when == "added" and trigger.is_on:
                    if _has_words(event.title, trigger.words):
                        about = _about_event(event.title, event.notes, event.location)
                        await self._start(workflow, trigger, Start(str(event.id), about))
                        count += 1
        return True, f"Started {count} workflows."

    async def problems(self) -> dict[tuple[UUID, str], str]:
        states = await self._store.trigger_states()
        return {key: state["problem"] for key, state in states.items() if state.get("problem")}

    async def next_times(self) -> dict[UUID, datetime]:
        """When the clock starts each workflow next."""
        found: dict[UUID, datetime] = {}
        for (workflow_id, _), state in (await self._store.trigger_states()).items():
            if at := state.get("next_at"):
                time = datetime.fromisoformat(at)
                found[workflow_id] = min(time, found.get(workflow_id, time))
        return found

    # Finding reasons

    async def _find(
        self,
        workflow: Workflow,
        trigger: Trigger,
        old: Mapping[str, Any],
        now: datetime,
        gate: Boundary | None,
    ) -> tuple[dict[str, Any], list[Start]]:
        """Return what the trigger has seen now, and the reasons that are new."""
        match trigger.kind:
            case "time":
                return _find_times(workflow, trigger, old, now)
            case "event":
                return await self._find_events(workflow, trigger, old, now)
            case "workflow":
                return await self._find_ends(trigger, old, now)
        assert gate
        return await asyncio.to_thread(self._find_files, trigger, old, gate)

    def _find_files(
        self, trigger: Trigger, old: Mapping[str, Any], gate: Boundary
    ) -> tuple[dict[str, Any], list[Start]]:
        """Compare the files with those of the last look."""
        there = _list_files(gate, trigger)
        if "seen" not in old:
            return {"seen": there}, []
        seen, starts = dict(old["seen"]), list[Start]()
        for path, code in there.items():
            is_known = path in seen
            if seen.get(path) == code or (trigger.kind == "inbox" and is_known):
                continue
            if self._sizes.get(path) != code:
                self._sizes[path] = code  # It must stay the same for one look, so that it is whole.
                continue
            if len(starts) < MOST_NEW:
                del self._sizes[path]
                seen[path] = code
                name = Path(path).name
                starts.append(Start(f"{path} {code}", {"path": path, "name": name, "title": name}))
        # A file that is gone counts as new if it comes back.
        return {"seen": {path: code for path, code in seen.items() if path in there}}, starts

    async def _find_events(
        self, workflow: Workflow, trigger: Trigger, old: Mapping[str, Any], now: datetime
    ) -> tuple[dict[str, Any], list[Start]]:
        """Events that have begun or ended since the last look."""
        if trigger.when == "added":
            return {}, []
        since = datetime.fromisoformat(old["until"]) if "until" in old else now
        since = max(since, now - LATE)
        ahead = timedelta(minutes=trigger.before)
        first, last = (since + ahead).date(), (now + ahead).date()
        day = timedelta(days=1)
        starts = []
        for item in await read_calendar(self._records, first - day, last + day, workflow.zone):
            if not isinstance(item.occurrence.start, Moment):
                continue  # A whole day has no moment at which it begins.
            change = item.occurrence.exception
            title = (change.title if change else None) or item.event.title
            at = (item.begins if trigger.when == "starts" else item.ends) - ahead
            if since < at <= now and _has_words(title, trigger.words):
                about = _about_event(title, item.event.notes, item.event.location)
                starts.append(Start(f"{item.event.id} {at.isoformat()}", about))
        if not starts and "until" in old and now - since < SAVE_EVERY:
            return {**old}, []  # Nothing happened. Each save costs, so this one can wait.
        return {"until": now.isoformat()}, starts[:MOST_NEW]

    async def _find_ends(
        self, trigger: Trigger, old: Mapping[str, Any], now: datetime
    ) -> tuple[dict[str, Any], list[Start]]:
        """Runs of another workflow that have ended since the last look."""
        if "until" not in old or trigger.workflow is None:
            return {"until": now.isoformat()}, []
        since = datetime.fromisoformat(old["until"])
        wanted = {"done": ("done",), "failed": ("failed", "undone"),
                  "any": ("done", "failed", "undone", "stopped")}[trigger.result]  # fmt: skip
        starts, newest = [], since
        found = await self._workflows.store.of_workflows(trigger.workflow, (), since)
        for run in sorted(found, key=lambda run: run.finished_at or since):
            assert run.finished_at
            newest = max(newest, run.finished_at)
            depth = int(run.settings.get("depth", 0)) + 1
            if run.settings["dry"] or run.status not in wanted or depth > DEEPEST_CHAIN:
                continue
            text = str((run.result or {}).get("value", ""))[:4000] or run.problem
            about = {"title": run.title, "name": run.title, "text": text}
            starts.append(Start(str(run.id), about, depth))
        return {"until": newest.isoformat()}, starts

    # Helpers

    async def _start(self, workflow: Workflow, trigger: Trigger, start: Start) -> None:
        run_id = uuid5(workflow.id, f"{trigger.id} {start.key}")
        about = {"kind": trigger.kind, **start.about}
        with recorder.run("trigger", workflow=str(workflow.id), kind=trigger.kind) as run:
            try:
                await self._workflows.start(workflow, run_id, about, depth=start.depth)
                run.add(result="started")
            except LumiError as error:
                # Nobody is looking, so the user has to hear about it.
                run.add(result="refused")
                title = f"“{workflow.title}” could not start. {error}"[:200]
                key = f"refused {workflow.id} {workflow.version} {datetime.now(UTC).date()}"
                await self._workflows.ring(title, key=key)

    async def _want_events(self, triggers: Sequence[Trigger]) -> None:
        """Hear about new events, but only if a trigger wants to know."""
        wants = any(item.kind == "event" and item.when == "added" for item in triggers)
        has = any(hook.name == HOOK for hook in await self._records.reuse("hooks", self._hooks.all))
        try:
            if wants and not has:
                await self._hooks.add(HOOK, ["event.created"], [INTERNAL])
            elif has and not wants:
                await self._hooks.remove(HOOK)
        except HookError:
            logger.warning("The hook for workflows could not be changed")

    def _recent(self, workflow_id: UUID, now: datetime) -> list[datetime]:
        kept = [at for at in self._starts.get(workflow_id, []) if at > now - timedelta(hours=1)]
        self._starts[workflow_id] = kept
        return kept


def _rule(workflow: Workflow, trigger: Trigger) -> str:
    """If this changes, the trigger begins anew."""
    text = trigger.model_dump_json(exclude={"is_on", "missed"}) + workflow.zone
    return sha256(text.encode()).hexdigest()[:16]


def _find_times(
    workflow: Workflow, trigger: Trigger, old: Mapping[str, Any], now: datetime
) -> tuple[dict[str, Any], list[Start]]:
    """Work out the times in the same way as for a reminder, also those that were missed."""
    if trigger.start is None:
        return {}, []
    reminder = Reminder(
        id=workflow.id, title=workflow.title, start=trigger.start, repeat=trigger.repeat,
        missed=trigger.missed, updated_at=now - timedelta(seconds=1),
    )  # fmt: skip
    plan = None
    if "plan" in old:
        next_at = old.get("next_at")
        plan = Plan(
            workflow.id, 1, old["plan"], trigger.start.zone,
            datetime.fromisoformat(next_at) if next_at else None, None,
        )  # fmt: skip
    new, jobs = make_plan(reminder, False, plan, now)
    starts = []
    for job in jobs:
        if job.status != "dropped":
            at = job.due_at.astimezone(ZoneInfo(workflow.zone))
            text = f"{at:%Y-%m-%d %H:%M}"
            starts.append(Start(job.due_at.isoformat(), {"title": text, "text": job.missed}))
    return {"plan": new.rule, "next_at": new.next_at and new.next_at.isoformat()}, starts


def _list_files(gate: Boundary, trigger: Trigger) -> dict[str, str]:
    """The files that a trigger watches, each with a code that changes with it."""
    place = gate.check(trigger.folder)
    try:
        if stat.S_ISREG(os.stat(place.exact).st_mode):
            return {str(place.path): _code(os.stat(place.exact))}
        found: dict[str, str] = {}
        pattern = (trigger.pattern or "*").casefold()
        with os.scandir(place.exact) as entries:
            for entry in entries:
                name = entry.name.casefold()
                if name.startswith((".", "~$")) or name.endswith(UNFINISHED):
                    continue
                if not entry.is_file(follow_symlinks=False) or not fnmatch(name, pattern):
                    continue
                if len(found) >= MOST_FILES:
                    raise LumiError(f"This folder holds more than {MOST_FILES} files.")
                found[str(place.path / entry.name)] = _code(entry.stat())
        return found
    except OSError:
        raise LumiError("This folder is not there now, or Windows does not open it.") from None


def _code(info: os.stat_result) -> str:
    return f"{info.st_mtime_ns} {info.st_size}"


def _has_words(title: str, words: str) -> bool:
    """Whether one of the words is in the title. No words mean every title."""
    wanted = words.casefold().replace(",", " ").split()
    return not wanted or any(word in title.casefold() for word in wanted)


def _about_event(title: str, notes: str, location: str) -> dict[str, str]:
    return {"title": title, "name": title, "text": notes[:4000], "path": location}
