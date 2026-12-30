"""What the user adds to Lumi: own assistants, plug-ins and tool servers.

Nothing here may do more than its card on the screen shows. Each use of a tool goes through the
gate in safety.py. A plug-in or server that has changed since the user looked at it is switched off
until the user looks again.
"""

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.core.errors import LumiError
from app.core.records import BUILT_IN, OwnAssistant
from app.core.rules import OWN_NAMES, WHO, Verdict
from app.core.workflows import Tool
from app.repositories.records import NotFoundError, Query, RecordStore, Sort
from app.repositories.safety import Operation
from app.repositories.workflows import ToolMode, ToolSet, WorkflowStore
from app.services.files import FileService
from app.services.safety import Safety, as_content
from app.services.shield import cut_orders
from app.services.tools import (
    QUIET_SECONDS,
    Connection,
    ToolError,
    convert,
    find_program,
    read_plugin,
    run_plugin,
    split_command,
)

LOOK_EVERY_SECONDS = 30.0
WITH_TOOLS = ("general", "personal", "research")
"""The assistants of Lumi that may use all tools. An own assistant has only those it was given."""
CHANGED = "It has changed since you looked at it. Look at it again, and then switch it on."

logger = logging.getLogger(__name__)


class Extensions:
    def __init__(
        self, store: WorkflowStore, records: RecordStore, files: FileService, safety: Safety
    ) -> None:
        self.store, self._records = store, records
        self._files, self._safety = files, safety
        self._sets: dict[str, ToolSet] = {}
        self._open: dict[str, Connection] = {}
        self._opening = Lock()
        safety.use_tool, safety.look_at_tool = self.use, self._look_at

    async def refresh(self) -> None:
        """Read again what the user has made. It costs nothing if nothing was saved since."""

        async def load() -> tuple[dict[str, OwnAssistant], dict[str, ToolSet]]:
            page = await self._records.find(
                Query(kinds=("assistant",), sort=Sort.TITLE, descending=False, limit=200)
            )
            own = [item.record for item in page.items if isinstance(item.record, OwnAssistant)]
            sets = {item.id: item for item in await self.store.tool_sets()}
            return {item.name: item for item in own}, sets

        own, self._sets = await self._records.reuse("extensions", load)
        self._safety.own = own
        # A name stays known after its assistant is gone, because the log still speaks of it.
        OWN_NAMES.update({name: item.title for name, item in own.items()})

    # Assistants

    @property
    def own(self) -> dict[str, OwnAssistant]:
        return self._safety.own

    def assistants(self) -> dict[str, str]:
        """All assistants that can be asked now, with their names."""
        own = {name: item.title for name, item in self.own.items() if item.is_on}
        return {name: WHO[name] for name in BUILT_IN} | own

    # Tools

    @property
    def sets(self) -> list[ToolSet]:
        return [*self._sets.values()]

    def find(self, ref: str) -> tuple[ToolSet, dict[str, Any]]:
        """Find a tool by its name, such as weather/forecast."""
        set_id, _, name = ref.partition("/")
        found = self._sets.get(set_id)
        tool = next((t for t in found.tools if t["name"] == name), None) if found else None
        if found is None or tool is None:
            raise ToolError(f"There is no tool {ref[:150]}.")
        return found, tool

    def _look_at(self, ref: str, verdict: Verdict) -> Verdict:
        """Combine the rules with what the user chose for this tool. The careful one wins."""
        try:
            found, tool = self.find(ref)
        except ToolError as error:
            return Verdict("block", "Tool", str(error))
        if verdict.decision == "block":
            return verdict
        if not found.is_on:
            return Verdict("block", "Tool", f"{found.title} is switched off.")
        if found.mode == "read" and not tool["is_reading"]:
            why = f"You let {found.title} only read, and this tool may change something."
            return Verdict("block", "Tool", why)
        if found.mode == "ask":
            is_rule = verdict.decision == "ask" and verdict.rule != "No rule"
            why = f"You want to be asked before {found.title} is used."
            return verdict if is_rule else Verdict("ask", "Tool", why)
        if verdict.rule == "No rule":
            return Verdict("allow", "Tool", f"You let {found.title} work without asking.")
        return verdict

    def standing(self, item: ToolSet, who: str = "personal") -> tuple[str, str]:
        """How a plug-in or server may be used now: free, read, ask, blocked or off, and why."""
        if not item.is_on:
            return "off", item.problem or "You have switched it off."
        verdict = self._safety.ask_rules(who, "use", f"tools\\{item.id}")
        if verdict.decision == "block":
            return "blocked", verdict.why
        if verdict.decision == "ask" and verdict.rule != "No rule":
            return "ask", verdict.why
        return item.mode, ""

    def known_tools(self) -> dict[str, Tool]:
        """All tools, for the check of a workflow."""
        found = {}
        for item in self._sets.values():
            standing, why = self.standing(item, "workflow")
            for tool in item.tools:
                problem = f"{item.title}: {why}" if standing in ("off", "blocked") else ""
                if item.mode == "read" and not tool["is_reading"]:
                    problem = f"You let {item.title} only read, and this tool may change something."
                found[f"{item.id}/{tool['name']}"] = Tool(
                    f"{item.title}: {tool['name']}", tuple(tool["form"]["required"]),
                    tool["is_reading"], problem,
                )  # fmt: skip
        return found

    def offered(self, who: str) -> list[tuple[str, ToolSet, dict[str, Any]]]:
        """The tools that an assistant gets for a reply, with a name that every model accepts."""
        own = self.own.get(who)
        if own is None and who not in WITH_TOOLS:
            return []
        offered = []
        for item in self._sets.values():
            if (own and item.id not in own.tools) or self.standing(item, who)[0] in (
                "off", "blocked",
            ):  # fmt: skip
                continue
            for tool in item.tools:
                if item.mode != "read" or tool["is_reading"]:
                    name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{item.id}__{tool['name']}")[:64]
                    offered.append((name, item, tool))
        return offered

    def operation(
        self, who: str, ref: str, values: Mapping[str, Any], source: str, step: str
    ) -> Operation:
        """Describe one use of a tool for the gate."""
        found, tool = self.find(ref)
        plain = convert(values, tool["form"])
        text = json.dumps(plain, sort_keys=True, ensure_ascii=False)
        place = f"tools\\{found.id}\\{tool['name']}"
        shown = "; ".join(f"{name}: {value}" for name, value in plain.items())
        return Operation(
            uuid5(NAMESPACE_URL, f"use {source} {step} {ref} {text}"),
            who,
            f"Use {found.title}: {tool['name']}",
            as_content("use", "use", place, tool=ref, values=plain),
            source,
            detail=shown[:500],
        )

    async def use(self, ref: str, values: dict[str, Any]) -> str:
        """Start a tool. Only the gate calls this, after it has said yes."""
        await self.refresh()
        found, tool = self.find(ref)
        if not found.is_on:
            raise ToolError(f"{found.title} is switched off.")
        if found.kind == "plugin":
            folder, may_write = await self._folder_of(found.source["folder"])
            manifest, _, code = await asyncio.to_thread(read_plugin, folder)
            if code != found.code:
                await self._switch_off(found)
            work = asyncio.to_thread(
                run_plugin, folder, manifest.script, tool["name"], values, may_write
            )
        else:
            connection = await self._connect(found)
            work = asyncio.to_thread(connection.use, tool["name"], values)
        answer, orders = cut_orders(await work)
        if acting := self._safety.now:
            acting.read_from.add(found.id)
            await self._safety.found_orders(orders, found.title)
        return answer

    # What the user does on the screen

    async def add_plugin(self, folder: str) -> ToolSet:
        """Add the plug-in in a folder. Adding it again takes over what has changed in it."""
        real, _ = await self._folder_of(folder)
        manifest, tools, code = await asyncio.to_thread(read_plugin, real)
        before = self._sets.get(manifest.name)
        if before and before.source != {"folder": str(real)}:
            raise ToolError(f"There is something with the name {manifest.name} already.")
        item = ToolSet(
            manifest.name, "plugin", manifest.title, {"folder": str(real)},
            cut_orders(manifest.description)[0], before.mode if before else "ask",
            code=code, tools=tools,
        )  # fmt: skip
        return await self._save(item, "added")

    async def add_server(self, title: str, command: str) -> ToolSet:
        """Start a tool server for the first time, and keep the list of its tools."""
        set_id = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
        if not set_id:
            raise ToolError("Give the server a name with letters.")
        if set_id in self._sets:
            raise ToolError(f"There is something with the name {title} already.")
        parts = await asyncio.to_thread(find_program, split_command(command))
        item = ToolSet(set_id, "server", title.strip(), {"command": parts})
        try:
            await self._load_tools(item)
        except LumiError:
            await self._close(set_id)
            raise
        return await self._save(item, "connected")

    async def look_again(self, set_id: str) -> ToolSet:
        """The user has looked at what has changed, and takes it over."""
        await self.refresh()
        item = self._get(set_id)
        if item.kind == "plugin":
            return await self.add_plugin(item.source["folder"])
        await self._close(set_id)
        await self._load_tools(item)
        return await self._save(replace(item, is_on=True, problem=""), "looked at again")

    async def change(self, set_id: str, is_on: bool | None, mode: ToolMode | None) -> ToolSet:
        await self.refresh()
        item = self._get(set_id)
        if is_on and item.problem:
            raise ToolError(item.problem)
        item = replace(item, is_on=item.is_on if is_on is None else is_on, mode=mode or item.mode)
        if not item.is_on:
            await self._close(set_id)
        how = {"ask": "asks first", "read": "may only read", "free": "works without asking"}
        return await self._save(item, how[item.mode] if item.is_on else "is off")

    async def remove(self, set_id: str) -> None:
        await self.refresh()
        item = self._get(set_id)
        await self._close(set_id)
        await self.store.remove_tools(set_id)
        await self._safety.note("rules", f"{item.title} was removed")

    async def close_all(self) -> None:
        for set_id in [*self._open]:
            await self._close(set_id)

    async def watch(self) -> None:
        """Stop tool servers that nobody has used for a while."""
        while True:
            await asyncio.sleep(LOOK_EVERY_SECONDS)
            for set_id, connection in [*self._open.items()]:
                if monotonic() - connection.used_at > QUIET_SECONDS or not connection.is_alive:
                    await self._close(set_id)

    # Helpers

    def _get(self, set_id: str) -> ToolSet:
        if set_id not in self._sets:
            raise NotFoundError("This plug-in or tool server is not there any more.")
        return self._sets[set_id]

    async def _folder_of(self, folder: str) -> tuple[Path, bool]:
        """Let the folder of a plug-in through the gate. Return whether it may write there."""
        gate = await self._files.gate()
        place = await asyncio.to_thread(gate.check, folder)
        if not await asyncio.to_thread(place.path.is_dir):
            raise ToolError("Choose the folder of the plug-in.")
        may_write = place.folder.can_write
        for deed in ("read", "write"):
            verdict = self._safety.ask_rules("workflow", deed, str(place.path))
            if verdict.decision == "block" and deed == "read":
                raise ToolError(f"{verdict.why} So the plug-in cannot run.")
            may_write = may_write and verdict.decision == "allow"
        return place.path, may_write

    async def _load_tools(self, item: ToolSet) -> None:
        connection = await self._connect(item, is_new=True)
        item.tools = await asyncio.to_thread(connection.tools)
        item.code = _code(item.tools)
        if not item.tools:
            raise ToolError("This server offers no tools that Lumi can use.")

    async def _connect(self, item: ToolSet, is_new: bool = False) -> Connection:
        """Return the running server, or start it. Its tools must be those that the user saw."""

        def work() -> tuple[Connection, bool]:
            with self._opening:
                known = self._open.get(item.id)
                if known and known.is_alive:
                    return known, True
                connection = Connection(item.source["command"])
                self._open[item.id] = connection
                if is_new:
                    return connection, True
                try:
                    return connection, _code(connection.tools()) == item.code
                except LumiError:
                    connection.close()
                    raise

        connection, is_same = await asyncio.to_thread(work)
        if not is_same:
            await self._switch_off(item)
        return connection

    async def _switch_off(self, item: ToolSet) -> None:
        await self._close(item.id)
        await self.store.save_tools(replace(item, is_on=False, problem=CHANGED))
        await self._safety.note("rules", f"{item.title} was switched off", why=CHANGED)
        raise ToolError(f"{item.title}: {CHANGED}")

    async def _close(self, set_id: str) -> None:
        if connection := self._open.pop(set_id, None):
            await asyncio.to_thread(connection.close)

    async def _save(self, item: ToolSet, how: str) -> ToolSet:
        await self.store.save_tools(item)
        await self._safety.note("rules", f"{item.title}: {how}")
        await self.refresh()
        return item


def _code(tools: Iterable[Mapping[str, Any]]) -> str:
    listed = sorted(json.dumps(tool, sort_keys=True) for tool in tools)
    return sha256("\n".join(listed).encode()).hexdigest()
