"""Runs one tool of a plug-in in a process of its own. Lumi starts this file, nobody else.

Python tells a guard about every file, connection and program that the plug-in wants to open. The
guard lets it read its own folder and the files of Python itself, and write only in its folder
"data". Everything else ends in an error. A guard cannot be removed again.

This stops mistakes and simple misuse. It is no wall against a skilled attacker, so Lumi also gives
the process no keys, little time, and asks the user before.
"""

import importlib.util
import io
import json
import os
import sys
from typing import Any

CLOSED = (
    "socket.", "subprocess.", "ctypes.", "winreg.", "_winapi.", "os.system", "os.exec", "os.spawn",
    "os.posix_spawn", "os.fork", "os.startfile", "os.kill", "signal.", "smtplib.", "ftplib.",
    "urllib.", "http.", "webbrowser.", "msvcrt.", "syslog.", "pty.", "os.putenv", "os.unsetenv",
    "sys.setprofile", "sys.settrace", "gc.", "cpython._PySys_ClearAuditHooks",
    "code.__new__", "function.__new__", "object.__setattr__", "object.__delattr__",
    "sys.remote_exec",
)  # fmt: skip
"""The first letters of what a plug-in may never do."""
CLOSED_MODULES = ("ctypes", "_ctypes", "_posixsubprocess", "gc", "_testcapi")
READING = ("os.listdir", "os.scandir", "os.walk", "glob.glob", "glob.glob/2", "pathlib.Path.glob",
           "os.chdir", "os.listdrives", "os.listvolumes")  # fmt: skip
CHANGING = ("os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.link", "os.symlink", "os.chmod",
            "os.truncate", "os.utime", "os.chown", "shutil.")  # fmt: skip
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def guard(folder: str, may_write: bool) -> None:
    """From now on, only the folder is open."""
    real, inside, separator = os.path.realpath, os.path.normcase, os.sep
    own = inside(real(folder)) + separator
    data = own + "data" + separator
    python = tuple({inside(real(path)) + separator for path in (sys.base_prefix, sys.prefix)})
    is_busy = False

    def place(path: Any) -> str:
        return inside(real(os.fsdecode(path))) + separator

    def refuse(what: str) -> None:
        raise PermissionError(f"A plug-in may not do this: {what}")

    def look(event: str, values: tuple[Any, ...]) -> None:
        nonlocal is_busy
        if is_busy:
            return
        if event == "import" and str(values[0]).split(".")[0] in CLOSED_MODULES:
            refuse(f"use the module {values[0]}")
        if event.startswith(CLOSED):
            refuse(event)
        is_open = event == "open"
        if not (is_open or event in READING or event.startswith(CHANGING)):
            return
        is_busy = True
        try:
            if is_open:
                path, mode, flags = values
                if isinstance(path, int):
                    return
                wants_write = any(sign in (mode or "") for sign in "wax+") or (
                    isinstance(flags, int) and bool(flags & WRITE_FLAGS)
                )
                places = [place(path)]
            else:
                wants_write = event not in READING
                texts = [value for value in values if isinstance(value, str | bytes | os.PathLike)]
                places = [place(text) for text in texts[: 2 if wants_write else 1]] or [place(".")]
            for found in places:
                if wants_write:
                    if not may_write or not found.startswith(data):
                        refuse("change something outside its folder data")
                elif not found.startswith((own, *python)):
                    refuse("read outside its folder")
        finally:
            is_busy = False

    sys.addaudithook(look)


def main() -> None:
    folder, script, may_write = sys.argv[1], sys.argv[2], sys.argv[3] == "write"
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    asked = json.loads(sys.stdin.read())
    answer, sys.stdout = sys.stdout, io.StringIO()  # What the plug-in prints is no answer.
    answer.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    os.chdir(folder)
    sys.path.insert(0, folder)
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("plugin", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    guard(folder, may_write)
    try:
        spec.loader.exec_module(module)
        work = getattr(module, asked["tool"], None)
        if not callable(work):
            raise LookupError(f"There is no function {asked['tool']} in the plug-in")
        said = {"result": work(**asked["values"])}
        text = json.dumps(said, ensure_ascii=False, default=str)
    except BaseException as error:
        text = json.dumps({"problem": f"{type(error).__name__}: {error}"[:500]})
    answer.write(text)
    answer.flush()
    os._exit(0)  # Nothing of the plug-in may go on.


if __name__ == "__main__":
    main()
