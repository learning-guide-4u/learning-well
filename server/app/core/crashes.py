"""Remembers what went wrong inside Lumi, on this computer only.

A report is built from the names in Lumi's own code: the kind of error, and the functions that were
at work. It never holds the message of an error, because that can repeat what the user wrote. The
same error is counted instead of saved again.

A second small file says that Lumi is running. If it is still there at the next start, Lumi ended
without being stopped, for example in a power cut.
"""

import json
import logging
import platform
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock
from types import TracebackType
from urllib.request import Request, urlopen

from app.core.errors import LumiError
from app.core.settings import VERSION

CRASH_FOLDER = "crashes"
RUNNING_NAME = "running.json"
STATE_NAME = "health.json"
MOST_REPORTS = 50
OUR_CODE = Path(__file__).parent.parent
STOPPED = "StoppedSuddenly"


@dataclass(frozen=True)
class CrashReport:
    """Everything that is in a report. This is also exactly what would be sent."""

    id: str
    """Made from the error and its place, so it says nothing about the user or the computer."""
    error: str
    steps: list[str]
    """The functions of Lumi that were at work, the failed one last."""
    lumi: str
    python: str
    system: str
    first_at: str
    last_at: str
    count: int = 1


class CrashReports(logging.Handler):
    """Listens to the log. Every unexpected error is written there, so none is missed."""

    def __init__(self, data_folder: Path) -> None:
        super().__init__(logging.ERROR)
        self.folder = data_folder / CRASH_FOLDER
        self._lock = Lock()
        self.waiting: set[str] = set()
        """Reports that were not sent yet, if the user wants them to be sent."""

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        if error and not isinstance(error, LumiError):  # Those are expected, and explained.
            self.note(error)

    def note(self, error: BaseException) -> CrashReport:
        return self._save(type(error).__name__, _steps(error.__traceback__))

    def note_sudden_stop(self) -> CrashReport:
        return self._save(STOPPED, [])

    def all(self) -> list[CrashReport]:
        """List the reports, the latest first. One that is damaged is left out."""
        found = []
        for file in self.folder.glob("*.json"):
            with suppress(OSError, ValueError, TypeError):
                found.append(CrashReport(**json.loads(file.read_text(encoding="utf-8"))))
        return sorted(found, key=lambda report: report.last_at, reverse=True)

    def clear(self) -> None:
        for file in self.folder.glob("*.json"):
            file.unlink(missing_ok=True)
        self.waiting.clear()

    def send(self, address: str) -> int:
        """Send what is waiting. The caller has checked that the user wants this."""
        sent = 0
        for report in self.all():
            if report.id in self.waiting:
                body = json.dumps(asdict(report)).encode()
                request = Request(address, body, {"Content-Type": "application/json"})
                with urlopen(request, timeout=10):  # The settings allow only https.
                    self.waiting.discard(report.id)
                    sent += 1
        return sent

    def _save(self, error: str, steps: list[str]) -> CrashReport:
        """Failing here must never hide the error itself, or stop Lumi."""
        code = sha256("\n".join([VERSION, error, *steps]).encode()).hexdigest()[:12]
        file, now = self.folder / f"{code}.json", datetime.now(UTC).isoformat(timespec="seconds")
        system = f"{platform.system()} {platform.release()}"
        report = CrashReport(
            code, error, steps, VERSION, platform.python_version(), system, now, now
        )
        with self._lock, suppress(OSError):
            self.folder.mkdir(exist_ok=True)
            with suppress(OSError, ValueError, TypeError):
                old = CrashReport(**json.loads(file.read_text(encoding="utf-8")))
                report = CrashReport(
                    code, error, steps, VERSION, report.python, system, old.first_at, now,
                    old.count + 1,
                )  # fmt: skip
            file.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
            for forgotten in self.all()[MOST_REPORTS:]:
                (self.folder / f"{forgotten.id}.json").unlink(missing_ok=True)
        self.waiting.add(code)
        return report


def _steps(trace: TracebackType | None) -> list[str]:
    """Name the functions of Lumi, such as services.gateway.ask. Others are left out."""
    steps = []
    while trace:
        code = trace.tb_frame.f_code
        with suppress(ValueError):
            place = Path(code.co_filename).relative_to(OUR_CODE).with_suffix("")
            steps.append(f"{'.'.join(place.parts)}.{code.co_name}:{trace.tb_lineno}")
        trace = trace.tb_next
    return steps[-12:]


# Noticing a sudden stop


def mark_running(data_folder: Path) -> bool:
    """Say that Lumi is running. Return True if it ended suddenly the last time."""
    file = data_folder / RUNNING_NAME
    was_running = file.exists()
    now = datetime.now(UTC).isoformat(timespec="seconds")
    file.write_text(json.dumps({"since": now}) + "\n", encoding="utf-8")
    return was_running


def mark_stopped(data_folder: Path) -> None:
    (data_folder / RUNNING_NAME).unlink(missing_ok=True)


def read_state(data_folder: Path) -> dict[str, str]:
    """What happened last, such as the last recovery. It is only for showing."""
    try:
        state = json.loads((data_folder / STATE_NAME).read_text(encoding="utf-8"))
        return {str(name): str(value) for name, value in state.items()}
    except OSError, ValueError, AttributeError:
        return {}


def add_state(data_folder: Path, **values: str) -> None:
    file = data_folder / STATE_NAME
    unfinished = file.with_suffix(".tmp")
    with suppress(OSError):
        unfinished.write_text(json.dumps(read_state(data_folder) | values, indent=2) + "\n")
        unfinished.replace(file)
