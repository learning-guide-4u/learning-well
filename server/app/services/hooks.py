"""Starts local scripts when a task or an event has changed, and notes how it went.

A script gets one message as JSON on its input. It has 30 seconds, and three tries. After a crash
of Lumi a message can arrive a second time, with the same id, so that the script can recognise it.
A slow or broken script never holds up the user, or another script.
"""

import asyncio
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID

from app.core.observability import recorder
from app.core.redaction import Redactor, find_secrets, without_secrets
from app.core.settings import SettingsStore, load_environment
from app.repositories.hooks import CHANGES, Hook, HookError, HookMessage, HookStore

LOOK_EVERY_SECONDS = 1.0
TIME_LIMIT_SECONDS = 30.0
# How long to wait before the second and the third try.
WAITS = (timedelta(seconds=10), timedelta(minutes=1))
LONGEST_ANSWER = 500

logger = logging.getLogger(__name__)


async def add_hook(
    store: HookStore, name: str, changes: Sequence[str], command: Sequence[str]
) -> Hook:
    """Check and save a hook. Only the command line calls this, never the API."""
    wanted = [full for full in CHANGES if full in changes or full.split(".")[0] in changes]
    known = {*CHANGES, "task", "event"}
    if not wanted or not known.issuperset(changes):
        raise HookError(f"Choose from: task, event, {', '.join(CHANGES)}.")
    if not name.strip() or not command:
        raise HookError("Give a name, and the script to start.")
    # A script that is given with its short name must still be found from another folder.
    parts = [str(Path(part).resolve()) if Path(part).is_file() else part for part in command]
    if parts[0].lower().endswith(".py"):
        parts.insert(0, sys.executable)
    program = shutil.which(parts[0])
    if program is None:
        raise HookError(f"{parts[0]} was not found, or is not a program.")
    parts[0] = program
    await store.add(name.strip(), wanted, parts)
    return next(hook for hook in await store.all() if hook.name == name.strip())


def script_folders(hooks: Sequence[Hook]) -> list[Path]:
    """Lumi must not write in these folders, or it could be made to run anything."""
    files = [Path(part) for hook in hooks for part in hook.command if Path(part).is_absolute()]
    return [file.parent for file in files if file.is_file()]


class HookRunner:
    def __init__(
        self,
        store: HookStore,
        settings: SettingsStore,
        inside: Callable[[HookMessage], Awaitable[tuple[bool, str]]] | None = None,
    ) -> None:
        self._store = store
        self._inside = inside
        """A part of Lumi that hears about changes in the same way as a script."""
        self._settings = settings
        self._busy: dict[UUID, asyncio.Task[None]] = {}
        self._processes: set[subprocess.Popen[bytes]] = set()
        self._is_stopping = False
        self._tidied: date | None = None

    async def run(self) -> None:
        """Look for new messages until Lumi stops."""
        try:
            while True:
                try:
                    await self._start_due()
                    await self._tidy()
                except Exception:
                    logger.exception("The scripts could not be told. Lumi tries again")
                await asyncio.sleep(LOOK_EVERY_SECONDS)
        finally:
            self._is_stopping = True
            for process in [*self._processes]:
                _stop(process)
            await asyncio.gather(*self._busy.values(), return_exceptions=True)

    async def _start_due(self) -> None:
        """Tell each script its next message, all at the same time but one message each."""
        # A script that ends while the list is read would get the same message again.
        busy = {*self._busy}
        for hook, message in await self._store.due(datetime.now(UTC)):
            if hook.id not in busy:
                self._busy[hook.id] = asyncio.create_task(self._tell(hook, message))

    async def _tell(self, hook: Hook, message: HookMessage) -> None:
        try:
            with recorder.run("tell a script", hook=hook.name, change=message.change) as run:
                if hook.command[0].startswith("lumi:"):
                    assert self._inside
                    worked, answer = await self._inside(message)
                else:
                    worked, answer = await asyncio.to_thread(self._start, hook.command, message)
                if self._is_stopping:
                    return  # It was cut off, so it is told again after the next start.
                next_try = None
                if worked:
                    status = "done"
                elif message.tries < len(WAITS):
                    status, next_try = "waiting", datetime.now(UTC) + WAITS[message.tries]
                else:
                    status = "failed"
                run.add(result=status)
                if not worked:
                    logger.warning("The script of the hook %s did not work", hook.name)
                await self._store.note(message.id, status, answer, next_try)
        except Exception:
            logger.exception("What a script answered could not be saved")
        finally:
            del self._busy[hook.id]

    def _start(self, command: list[str], message: HookMessage) -> tuple[bool, str]:
        """Run the script once. Return whether it worked, and what it wrote."""
        # Only plain letters, because programs on Windows do not agree on how to read others.
        content = json.dumps(message.content).encode("ascii")
        with TemporaryFile() as output:
            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    cwd=Path.home(),
                    env=without_secrets(os.environ),
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                    start_new_session=sys.platform != "win32",
                )
            except OSError:
                return False, "The program could not be started. Was it moved?"
            self._processes.add(process)
            try:
                process.communicate(content, timeout=TIME_LIMIT_SECONDS)
            except subprocess.TimeoutExpired:
                _stop(process)
                return False, f"It was stopped after {TIME_LIMIT_SECONDS:.0f} seconds."
            finally:
                self._processes.discard(process)
            output.seek(max(0, output.seek(0, os.SEEK_END) - 4 * LONGEST_ANSWER))
            text = output.read().decode("utf-8", "replace").strip()
        secrets = find_secrets(load_environment(self._settings.file.parent))
        answer = Redactor(secrets).redact(text)[-LONGEST_ANSWER:]
        if process.returncode:
            return False, answer or f"It ended with the error number {process.returncode}."
        return True, answer

    async def _tidy(self) -> None:
        """Once a day, forget old messages, together with the activity of the same days."""
        now = datetime.now(UTC)
        if self._tidied != now.date():
            days = self._settings.current.activity_days
            await self._store.remove_old(now - timedelta(days=days))
            self._tidied = now.date()


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop the script, and the programs that it has started itself."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()
