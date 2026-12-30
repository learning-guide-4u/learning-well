"""Offers a few of Lumi's services to other programs of the user, over MCP.

The other program starts `python -m app mcp` and talks to it in lines of JSON. That command holds no
data. It passes each call on to the running Lumi, where the rules decide as for every assistant:
the other program is called "Other programs (MCP)" there. It can only read.
"""

import json
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.core.errors import LumiError
from app.core.records import Event, Moment, Task, TaskStatus
from app.repositories.records import Query, RecordStore, Sort
from app.services.calendar import read_calendar
from app.services.safety import Acting, HeldError, Safety
from app.services.workflows import event_line, task_line

MOST = 50
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _form(**fields: str) -> dict[str, Any]:
    kinds = {name: {"type": "string", "description": text} for name, text in fields.items()}
    return {"type": "object", "properties": kinds}


TOOLS: dict[str, tuple[str, dict[str, Any]]] = {
    "list_tasks": ("List the open tasks, one per line.", _form(words="Only with these words")),
    "read_calendar": ("List the events of the next days.", _form(days="How many days, 1 to 31")),
    "search_notes": ("Search the notes.", _form(words="What to look for")),
}


async def answer(name: str, values: dict[str, str], records: RecordStore, safety: Safety) -> str:
    """Do one call of another program, if the rules allow it."""
    if name not in TOOLS:
        raise LumiError("There is no such tool.")
    words = values.get("words", "")[:200]
    with safety.acting(Acting("outside", str(uuid4()), asked=f"{name} {words}".strip())):
        if name == "read_calendar":
            days = values.get("days") or "7"
            if not days.isdigit() or not 1 <= int(days) <= 31:
                raise LumiError("Give the days as a number from 1 to 31.")
            zone = await _zone(records)
            today = datetime.now(ZoneInfo(zone)).date()
            last = today + timedelta(days=int(days) - 1)
            await safety.read("calendar", f"Look at {today} to {last}")
            events = await read_calendar(records, today, last, zone)
            lines = [event_line(item, zone) for item in events[:MOST]]
        elif name == "list_tasks":
            await safety.read("tasks", f"List tasks {words}".strip())
            query = Query(
                words=words, kinds=("task",), status=TaskStatus.OPEN, sort=Sort.DUE,
                descending=False, limit=MOST,
            )  # fmt: skip
            found = [item.record for item in (await records.find(query)).items]
            lines = [task_line(task) for task in found if isinstance(task, Task)]
        else:
            if not words:
                raise LumiError("Say what to look for.")
            await safety.read("notes", f"Search notes for {words}")
            query = Query(words=words, kinds=("note",), sort=Sort.BEST, limit=10)
            page = await records.find(query)
            lines = [
                f"{getattr(item.record, 'title', '')}: {''.join(p.text for p in item.extract)}"
                for item in page.items
            ]
    return "\n".join(lines) or "Nothing was found."


async def _zone(records: RecordStore) -> str:
    """The zone of the user. Another program does not know it, but the newest event does."""
    page = await records.find(Query(kinds=("event",), sort=Sort.CHANGED, limit=1))
    event = page.items[0].record if page.items else None
    if isinstance(event, Event) and isinstance(event.start, Moment):
        return event.start.zone
    return "UTC"


def refusal(error: LumiError) -> str:
    return f"Lumi's rules hold this back. {error}" if isinstance(error, HeldError) else str(error)


def serve(ask: Callable[[str, dict[str, Any]], tuple[str, bool]]) -> None:
    """Speak MCP on the standard input and output, until the other program closes them."""
    source, target = sys.stdin.buffer, sys.stdout.buffer
    for line in source:
        try:
            message = json.loads(line)
        except ValueError:
            reply: dict[str, Any] = {"id": None, "error": {"code": -32700, "message": "No JSON"}}
        else:
            if not isinstance(message, dict) or "id" not in message or "method" not in message:
                continue  # A notification needs no answer.
            reply = {"id": message["id"], **_reply(message, ask)}
        target.write(json.dumps({"jsonrpc": "2.0", **reply}).encode() + b"\n")
        target.flush()


def _reply(
    message: dict[str, Any], ask: Callable[[str, dict[str, Any]], tuple[str, bool]]
) -> dict[str, Any]:
    given = message.get("params")
    given = given if isinstance(given, dict) else {}
    match message["method"]:
        case "initialize":
            wanted = given.get("protocolVersion")
            return {
                "result": {
                    "protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Lumi", "version": "1"},
                }
            }
        case "ping":
            return {"result": {}}
        case "tools/list":
            tools = [
                {
                    "name": name,
                    "description": about,
                    "inputSchema": form,
                    "annotations": {"readOnlyHint": True},
                }
                for name, (about, form) in TOOLS.items()
            ]
            return {"result": {"tools": tools}}
        case "tools/call":
            values = given.get("arguments")
            text, is_wrong = ask(str(given.get("name")), values if isinstance(values, dict) else {})
            return {"result": {"content": [{"type": "text", "text": text}], "isError": is_wrong}}
    return {"error": {"code": -32601, "message": "Lumi does not know this method"}}
