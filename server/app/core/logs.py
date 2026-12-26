"""Logging: readable lines in the terminal and structured lines on disk."""

import json
import logging
import re
import sys
import traceback
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.errors import LumiError
from app.core.observability import current_run_id
from app.core.redaction import Redactor

LOG_NAME = "lumi.log"
MAX_FILE_BYTES = 5_000_000
OLD_FILES_KEPT = 3
MAX_MESSAGE_LENGTH = 2_000

# Other libraries stay at "warning", because their details can include private data.
LUMI_LOGGERS = ("app", "uvicorn")

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def configure_logging(data_folder: Path, level: str, redactor: Redactor) -> None:
    """Send all log messages to the terminal and to the data folder."""
    folder = data_folder / "logs"
    folder.mkdir(exist_ok=True)
    terminal = logging.StreamHandler(sys.stderr)
    terminal.setFormatter(TerminalFormatter(redactor))
    file = RotatingFileHandler(
        folder / LOG_NAME, maxBytes=MAX_FILE_BYTES, backupCount=OLD_FILES_KEPT, encoding="utf-8"
    )
    file.setFormatter(FileFormatter(redactor))
    logging.basicConfig(level=logging.WARNING, handlers=[terminal, file], force=True)
    # Python would otherwise print the original, unhidden message when writing fails.
    logging.raiseExceptions = False
    set_log_level(level)


def set_log_level(level: str) -> None:
    for name in LUMI_LOGGERS:
        logging.getLogger(name).setLevel(level.upper())


class SafeFormatter(logging.Formatter):
    """Prepares messages and errors so that they contain nothing sensitive."""

    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redactor = redactor

    def safe_message(self, record: logging.LogRecord) -> str:
        try:
            message = record.getMessage()
        except TypeError, ValueError:
            message = f"{record.msg} (the details could not be added)"
        message = _CONTROL_CHARACTERS.sub(" ", self._redactor.redact(message))
        if len(message) > MAX_MESSAGE_LENGTH:
            message = f"{message[:MAX_MESSAGE_LENGTH]}... ({len(message)} characters)"
        return message

    def safe_error(self, record: logging.LogRecord) -> str | None:
        error = record.exc_info[1] if record.exc_info else None
        return self._redactor.redact(describe_error(error)) if error else None


class TerminalFormatter(SafeFormatter):
    def format(self, record: logging.LogRecord) -> str:
        time = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        line = f"{time} {record.levelname:<7} {self.safe_message(record)}"
        error = self.safe_error(record)
        return f"{line}\n{error}" if error else line


class FileFormatter(SafeFormatter):
    def format(self, record: logging.LogRecord) -> str:
        time = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
        entry = {
            "time": time,
            "level": record.levelname.lower(),
            "source": record.name,
            "message": self.safe_message(record),
        }
        run_id = current_run_id()
        if run_id:
            entry["run_id"] = run_id
        error = self.safe_error(record)
        if error:
            entry["error"] = error
        return json.dumps(entry)


def describe_error(error: BaseException) -> str:
    """Show where an error happened. Leave out its message unless we wrote it.

    Messages from other libraries can repeat what the user typed.
    """
    parts = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        name = type(current).__name__
        if isinstance(current, LumiError):
            name = f"{name}: {current}"
        elif isinstance(current, OSError) and current.strerror:
            name = f"{name}: {current.strerror}"
        parts.append("".join(traceback.format_tb(current.__traceback__)) + name)
        hidden = None if current.__suppress_context__ else current.__context__
        current = current.__cause__ or hidden
    return "\nCaused by:\n".join(parts)
