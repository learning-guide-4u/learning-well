"""Starts the plug-ins and the tool servers, and speaks with them.

A plug-in is a folder with a file plugin.json and a Python script. It runs in a process of its own
under the guard of plugin_guard.py, once for each use.

A tool server is a program that speaks MCP, the Model Context Protocol: one JSON message in each
line, over its standard input and output. Lumi starts it when it is needed, and stops it after some
quiet minutes. Neither of them gets the keys of Lumi.
"""

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread
from time import monotonic
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import LumiError
from app.core.redaction import without_secrets
from app.core.settings import VERSION
from app.services.shield import cut_orders

GUARD = Path(__file__).parent.parent / "plugin_guard.py"
MANIFEST = "plugin.json"
PLUGIN_SECONDS, START_SECONDS, TOOL_SECONDS, QUIET_SECONDS = 30.0, 60.0, 60.0, 300.0
MOST_TOOLS, LONGEST_ABOUT, LONGEST_ANSWER = 50, 1000, 50_000
MOST_LINE = 4_000_000
PROTOCOL = "2025-06-18"
KNOWN_PROTOCOLS = ("2025-11-25", PROTOCOL, "2025-03-26", "2024-11-05")
HIDE_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

logger = logging.getLogger(__name__)


class ToolError(LumiError):
    """A plug-in or a tool server cannot be used, or did not do what was asked."""


def clean_tool(name: Any, about: Any, form: Any, is_reading: bool) -> dict[str, Any] | None:
    """Keep what Lumi needs of a tool. Its description is a text of somebody else."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", name):
        return None
    said, orders = cut_orders(str(about or "")[:LONGEST_ABOUT])
    form = form if isinstance(form, dict) and form.get("type") == "object" else {}
    needed = form.get("required")
    fields = form.get("properties")
    return {
        "name": name,
        "about": said,
        "form": {
            "type": "object",
            "properties": _shorten(fields) if isinstance(fields, dict) else {},
            "required": [str(item) for item in needed] if isinstance(needed, list) else [],
        },
        "is_reading": is_reading,
        "had_orders": bool(orders),
    }


def _shorten(value: Any) -> Any:
    """Every text in the form also reaches the model, so orders are cut out there too."""
    if isinstance(value, str):
        return cut_orders(value[:300])[0]
    if isinstance(value, list):
        return [_shorten(item) for item in value[:50]]
    if isinstance(value, dict):
        return {str(name)[:100]: _shorten(item) for name, item in [*value.items()][:50]}
    return value


def convert(values: Mapping[str, Any], form: Mapping[str, Any]) -> dict[str, Any]:
    """Turn texts, as a workflow has them, into the kinds of values that the tool wants."""
    fields, done = form.get("properties", {}), {}
    for name, value in values.items():
        kind = fields.get(name, {}).get("type") if isinstance(fields.get(name), dict) else None
        if isinstance(value, str) and value == "" and name not in form.get("required", []):
            continue
        if isinstance(value, str) and kind in ("integer", "number", "boolean", "array", "object"):
            try:
                value = json.loads(value.strip().lower() if kind == "boolean" else value)
            except ValueError:
                if kind != "array":
                    raise ToolError(f"“{value[:60]}” does not fit the field {name}.") from None
                value = [line for line in value.split("\n") if line.strip()]
        done[name] = value
    return done


# Plug-ins


class _PluginTool(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,59}$")
    description: str = Field(default="", max_length=LONGEST_ABOUT)
    input: dict[str, Any] = {}
    reads_only: bool = False


class Manifest(BaseModel):
    """What plugin.json says."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(pattern=r"^[a-z][a-z0-9-]{0,39}$")
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    script: str = Field(default="main.py", pattern=r"^[A-Za-z0-9_-]{1,60}\.py$")
    tools: list[_PluginTool] = Field(min_length=1, max_length=MOST_TOOLS)


def read_plugin(folder: Path) -> tuple[Manifest, list[dict[str, Any]], str]:
    """Return what a plug-in says about itself, its tools, and a code for all its files."""
    try:
        manifest = Manifest.model_validate_json((folder / MANIFEST).read_bytes())
    except FileNotFoundError:
        raise ToolError(f"There is no file {MANIFEST} in this folder.") from None
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(map(str, first["loc"]))
        raise ToolError(f"{MANIFEST} is not right. {where}: {first['msg']}") from None
    except OSError:
        raise ToolError(f"{MANIFEST} could not be read.") from None
    if not (folder / manifest.script).is_file():
        raise ToolError(f"The script {manifest.script} is not in this folder.")
    found = [clean_tool(t.name, t.description, t.input, t.reads_only) for t in manifest.tools]
    return manifest, [tool for tool in found if tool], _code_of(folder)


def _code_of(folder: Path) -> str:
    """If a file is changed, added or removed, the code is another one. Its data does not count."""
    whole, files = sha256(), 0
    for file in sorted(folder.rglob("*")):
        parts = file.relative_to(folder).parts
        if parts[0] == "data" or "__pycache__" in parts or not file.is_file():
            continue
        files += 1
        if files > 500 or file.stat().st_size > 5_000_000:
            raise ToolError("This folder holds too much for a plug-in.")
        whole.update("/".join(parts).encode() + b"\0" + sha256(file.read_bytes()).digest())
    return whole.hexdigest()


def run_plugin(folder: Path, script: str, tool: str, values: Any, may_write: bool) -> str:
    """Start the plug-in for one use, and return its answer. This blocks, so use a thread."""
    if may_write:
        (folder / "data").mkdir(exist_ok=True)
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-B", str(GUARD), str(folder), str(folder / script),
             "write" if may_write else "read"],
            input=json.dumps({"tool": tool, "values": values}).encode(),
            capture_output=True,
            timeout=PLUGIN_SECONDS,
            cwd=folder,
            env=_environment(),
            creationflags=HIDE_WINDOW,
            check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise ToolError(f"The plug-in was stopped after {PLUGIN_SECONDS:.0f} seconds.") from None
    except OSError:
        raise ToolError("The plug-in could not be started.") from None
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise ToolError("The plug-in ended without an answer.") from None
    if "problem" in answer:
        raise ToolError(f"The plug-in did not work. {answer['problem']}")
    return _as_answer(answer["result"])


def _as_answer(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= LONGEST_ANSWER else f"{text[:LONGEST_ANSWER]} (cut off here)"


def _environment() -> dict[str, str]:
    """No keys, and nothing that would change how Python starts."""
    kept = without_secrets(os.environ)
    return {name: value for name, value in kept.items() if not name.upper().startswith("PYTHON")}


# Tool servers


def find_program(command: Sequence[str]) -> list[str]:
    """Return the command with the full path of its program, so that it cannot be swapped later."""
    if not command:
        raise ToolError("Enter the command that starts the tool server.")
    program = shutil.which(command[0])
    if program is None:
        raise ToolError(f"{command[0][:100]} was not found, or is not a program.")
    return [str(Path(program).resolve()), *command[1:]]


def split_command(text: str) -> list[str]:
    """Split a command at the spaces. Quotes keep a path with spaces together."""
    parts = re.findall(r'"([^"]*)"|(\S+)', text)
    return [quoted or plain for quoted, plain in parts]


class Connection:
    """One running tool server. Its methods block, so use a thread."""

    def __init__(self, command: Sequence[str]) -> None:
        self.used_at = monotonic()
        self._lock = Lock()
        self._number = 0
        self._news: Queue[dict[str, Any] | None] = Queue()
        try:
            self._process = subprocess.Popen(
                [*command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, cwd=Path.home(), env=_environment(),
                creationflags=HIDE_WINDOW, start_new_session=sys.platform != "win32",
            )  # fmt: skip
        except OSError:
            raise ToolError("The tool server could not be started.") from None
        Thread(target=self._listen, daemon=True).start()
        try:
            about = {"name": "Lumi", "version": VERSION}
            hello = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": about}
            answer = self.ask("initialize", hello, START_SECONDS)
            if answer.get("protocolVersion") not in KNOWN_PROTOCOLS:
                raise ToolError("The tool server speaks a version of MCP that Lumi does not know.")
            self._send({"method": "notifications/initialized"})
        except BaseException:
            self.close()
            raise

    @property
    def is_alive(self) -> bool:
        return self._process.poll() is None

    def tools(self) -> list[dict[str, Any]]:
        """All tools of the server that Lumi can use."""
        found, cursor = list[dict[str, Any]](), None
        for _ in range(20):
            page = self.ask("tools/list", {"cursor": cursor} if cursor else {}, START_SECONDS)
            for tool in page.get("tools") or []:
                hints = tool.get("annotations") or {}
                is_reading = hints.get("readOnlyHint") is True
                if made := clean_tool(
                    tool.get("name"), tool.get("description"), tool.get("inputSchema"), is_reading
                ):
                    found.append(made)
            cursor = page.get("nextCursor")
            if not cursor or len(found) >= MOST_TOOLS:
                break
        return found[:MOST_TOOLS]

    def use(self, tool: str, values: Any) -> str:
        answer = self.ask("tools/call", {"name": tool, "arguments": values}, TOOL_SECONDS)
        parts = [
            item["text"] if item.get("type") == "text" else f"({item.get('type')} left out)"
            for item in answer.get("content") or []
        ]
        text = "\n".join(map(str, parts)) or json.dumps(answer.get("structuredContent") or "")
        if answer.get("isError"):
            raise ToolError(f"The tool did not work. {cut_orders(text)[0][:500]}")
        return _as_answer(text)

    def ask(self, method: str, values: Mapping[str, Any], seconds: float) -> dict[str, Any]:
        """Send one question and wait for its answer. Other messages of the server come between."""
        with self._lock:
            self.used_at = monotonic()
            self._number += 1
            number, until = self._number, monotonic() + seconds
            self._send({"id": number, "method": method, "params": dict(values)})
            while True:
                try:
                    news = self._news.get(timeout=max(0.01, until - monotonic()))
                except Empty:
                    self.close()
                    raise ToolError(f"The tool server did not answer in {seconds:.0f} s.") from None
                if news is None:
                    raise ToolError("The tool server has ended by itself.")
                if "method" in news:
                    if "id" in news:  # Lumi offers nothing to a server, but it is polite.
                        said: dict[str, Any] = {"error": {"code": -32601, "message": "Not offered"}}
                        said = {"result": {}} if news["method"] == "ping" else said
                        self._send({"id": news["id"], **said})
                    continue
                if news.get("id") != number:
                    continue
                self.used_at = monotonic()
                if "error" in news:
                    problem = str((news["error"] or {}).get("message", ""))[:300]
                    raise ToolError(f"The tool server refused this. {cut_orders(problem)[0]}")
                result = news.get("result")
                return result if isinstance(result, dict) else {}

    def close(self) -> None:
        """Stop the server, and the programs that it has started itself."""
        if not self.is_alive:
            return
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(self._process.pid)],
                capture_output=True, check=False, creationflags=HIDE_WINDOW,
            )  # fmt: skip
        else:
            os.killpg(self._process.pid, signal.SIGKILL)
        self._process.wait()

    def _send(self, message: Mapping[str, Any]) -> None:
        line = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False)
        try:
            assert self._process.stdin
            self._process.stdin.write(line.encode() + b"\n")
            self._process.stdin.flush()
        except OSError, ValueError:
            raise ToolError("The tool server has ended by itself.") from None

    def _listen(self) -> None:
        """Read the lines of the server in a thread of its own, until it ends."""
        assert self._process.stdout
        try:
            while line := self._process.stdout.readline(MOST_LINE):
                try:
                    message = json.loads(line)
                except ValueError:
                    continue  # Some servers also print other things.
                if isinstance(message, dict):
                    self._news.put(message)
        except OSError, ValueError:
            pass
        self._news.put(None)
