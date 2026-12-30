"""Lets the user take everything with them, and erase everything.

The export is one zip file. It holds a copy of the database, from which another Lumi can go on, and
the same content in forms that a person and other programs can read.

Erasing goes through these steps:
1. A mark on the disk says that erasing has begun. If Lumi ends in the middle, the next start
   finishes it before anything else.
2. Lumi takes samples of the data into its memory, and stops everything that runs.
3. Every file with data is overwritten and deleted: the database, the index, backups, uploads, logs
   and the activity record. The settings go back to their defaults.
4. Lumi searches all its files for the samples. Only if none is found, it says that all is gone.
"""

import asyncio
import csv
import io
import json
import logging
import os
import random
import re
import sqlite3
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from app.core.crashes import CRASH_FOLDER, STATE_NAME, add_state
from app.core.data_folder import MARKER_NAME
from app.core.database import (
    BACKUP_FOLDER,
    DATABASE_NAME,
    Database,
    Fingerprint,
    back_up,
    fingerprint,
    upgrade_database,
)
from app.core.errors import LumiError
from app.core.observability import FOLDER_NAME as ACTIVITY_FOLDER
from app.core.records import (
    Conversation,
    Event,
    Memory,
    Message,
    Note,
    Record,
    Reminder,
    Task,
    load_record,
)
from app.core.settings import SettingsStore
from app.repositories.index import INDEX_NAME, Index
from app.repositories.safety import FIRST_SEAL
from app.services.calendar_files import write_file
from app.services.safety import HEAD_NAME, Safety

WORD = "ERASE"
MARK_NAME = "erasing.json"
EXPORT_FOLDER = "exports"
PRINT_NAME = "fingerprint.json"
KEPT_SETTINGS = ("data_folder", "api_port", "allowed_origins", "log_level")
"""Without these, Lumi would not start or not be reached any more. They say nothing private."""
KEPT_FILES = (".env", MARKER_NAME)
MOST_SAMPLES = 400
PIECE = 4_000_000

_SAMPLE = re.compile(r"[A-Za-z0-9.,@:_-]+(?: [A-Za-z0-9.,@:_-]+)+")
READ_ME = """\
This is everything that Lumi kept about you.

To read it:
- notes, chats   Markdown files. Any text editor opens them.
- tasks.csv, memories.csv, reminders.csv   Tables. Excel and similar programs open them.
- calendar.ics   Google Calendar, Outlook and others can import it.
- everything.json   All items with every detail, also those in the trash.
- audit-log.json   What the assistants did. To check that nobody has changed it, run in the
                   folder "server" of Lumi: python -m app verify-log audit-log.json

To go on with another Lumi, run there: python -m app restore <this zip file>
This brings back everything, with all versions.

Keys are not in here, because Lumi never saves them. Your own documents are not in here either.
They are still where they were.

Anybody who has this file can read it. Keep it in a safe place.
"""

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Erased:
    files: int
    """How many files were deleted."""
    samples: int
    """How many pieces of the data Lumi has looked for afterwards."""
    searched: int
    left: list[str] = field(default_factory=list)
    """Files in which something was found, or that could not be deleted. This must be empty."""


class Leaving:
    def __init__(
        self,
        database: Database,
        settings: SettingsStore,
        index: Index,
        safety: Safety,
        stop: Callable[[], Awaitable[None]],
        start: Callable[[], None],
    ) -> None:
        self._database, self._settings, self._index = database, settings, index
        self._safety, self._stop, self._start = safety, stop, start
        self._lock = asyncio.Lock()
        self._erasing: asyncio.Task[Erased] | None = None

    # Counting

    async def counts(self) -> dict[str, int]:
        """What would go, for the question before it."""
        return await asyncio.to_thread(self._count)

    def _count(self) -> dict[str, int]:
        folder = self._settings.current.data_folder
        found: dict[str, int] = {}
        with closing(sqlite3.connect(folder / DATABASE_NAME)) as database:
            names = {"task": "tasks", "note": "notes", "event": "events", "memory": "memories"}
            names |= {"conversation": "chats", "reminder": "reminders", "project": "projects"}
            names |= {"workflow": "workflows", "assistant": "assistants"}
            query = "SELECT kind, count(*) FROM records GROUP BY kind"
            for kind, count in database.execute(query):
                if kind in names:
                    found[names[kind]] = count
            for table, name in (("runs", "runs"), ("audit", "log_entries"), ("hidden", "hidden")):
                [found[name]] = database.execute(f"SELECT count(*) FROM {table}").fetchone()
        found["backups"] = len([*(folder / BACKUP_FOLDER).glob("*")])
        return found

    # Taking it along

    async def export(self) -> Path:
        """Write everything into a zip file. The caller deletes it after sending it."""
        async with self._lock:
            await self._safety.note("export", "Exported all data", "allowed")
            log = await self._log()
            folder = self._settings.current.data_folder / EXPORT_FOLDER
            settings = self._settings.saved.model_dump(mode="json")
            file = await asyncio.to_thread(_write_export, folder, settings, log)
            now = datetime.now(UTC).isoformat(timespec="seconds")
            add_state(folder.parent, last_export=now)
            return file

    async def log(self) -> dict[str, object]:
        """The whole log in the form that `verify-log` can check without Lumi's data."""
        rows = await self._log()
        seal = rows[-1]["seal"] if rows else FIRST_SEAL
        now = datetime.now(UTC).isoformat()
        return {"made_by": "Lumi", "made_at": now, "last_seal": seal, "entries": rows}

    async def _log(self) -> list[dict[str, Any]]:
        everything: list[dict[str, Any]] = []
        while rows := await self._safety.store.rows(len(everything)):
            everything += rows
        return everything

    # Erasing

    async def erase(self) -> Erased:
        if self._settings.waiting_for_restart:
            raise LumiError("Restart Lumi first, because its data folder or port was changed.")
        async with self._lock:
            home, folder = self._settings.file.parent, self._settings.current.data_folder
            _write_mark(home, folder)
            samples = await asyncio.to_thread(take_samples, folder)
            stays = f"{home} {folder} {MARK_NAME}".encode()  # The names of its own folders stay.
            samples = [sample for sample in samples if sample not in stays]
            self._safety.is_quiet = True
            await self._stop()
            try:
                await self._safety.saved()
                async with self._database.alone():
                    files, stuck = await asyncio.to_thread(self._erase_files, home, folder)
                self._safety.forget()
                self._settings.reset(KEPT_SETTINGS)
                searched, found = await asyncio.to_thread(look_for, samples, [home, folder])
            finally:
                self._safety.is_quiet = False
                self._start()
            left = sorted({*stuck, *found})
            if not left:
                (home / MARK_NAME).unlink(missing_ok=True)
            what = "Everything before this line was erased by the user"
            await self._safety.note("erase", what, "failed" if left else "allowed")
            return Erased(files, len(samples), searched, left)

    async def erase_safely(self) -> Erased:
        """The same, but nobody can stop it halfway."""
        self._erasing = asyncio.create_task(self.erase())
        return await asyncio.shield(self._erasing)

    def _erase_files(self, home: Path, folder: Path) -> tuple[int, list[str]]:
        self._index.delete()  # It forgets what it holds in the memory too.
        result = erase_files(home, folder)
        upgrade_database(folder)
        return result


def finish_erasing(home: Path) -> bool:
    """At the start: go on with erasing if Lumi ended in the middle of it."""
    mark = home / MARK_NAME
    if not mark.exists():
        return False
    folder = Path(json.loads(mark.read_text(encoding="utf-8"))["data_folder"])
    if folder.is_dir():
        _, stuck = erase_files(home, folder)
        if stuck:
            listed = "\n".join(stuck)
            raise LumiError(
                "You have erased your data, but these files are open in another program. "
                f"Close it, and start Lumi again:\n{listed}"
            )
    settings = home / "settings.json"
    if settings.exists():
        try:
            values = json.loads(settings.read_text(encoding="utf-8-sig"))
        except ValueError:
            values = {}
        kept = {name: values[name] for name in KEPT_SETTINGS if name in values}
        _wipe(settings)
        settings.write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
    mark.unlink()
    return True


def clear_exports(folder: Path) -> None:
    """Remove export files that were not sent to their end."""
    for file in (folder / EXPORT_FOLDER).glob("*"):
        _wipe(file)


def erase_files(home: Path, folder: Path) -> tuple[int, list[str]]:
    """Overwrite and delete every file with data. Return how many, and those that are stuck."""
    chosen = [
        *(folder / f"{name}{end}" for name in (DATABASE_NAME, INDEX_NAME)
          for end in ("", "-wal", "-shm", "-journal")),
        home / HEAD_NAME,
        home / "audit-head.tmp",
        home / "settings.tmp",
        folder / STATE_NAME,
    ]  # fmt: skip
    for name in (BACKUP_FOLDER, ACTIVITY_FOLDER, EXPORT_FOLDER, CRASH_FOLDER, "uploads", "logs"):
        chosen += [path for path in (folder / name).rglob("*") if path.is_file()]
    count, stuck = 0, []
    with _closed_logs():
        for file in chosen:
            if file.exists():
                if _wipe(file):
                    count += 1
                else:
                    stuck.append(str(file))
    for name in (BACKUP_FOLDER, ACTIVITY_FOLDER, EXPORT_FOLDER, "uploads"):
        for place in sorted((folder / name).rglob("*"), reverse=True):
            if place.is_dir() and not any(place.iterdir()):
                place.rmdir()
    return count, stuck


def _wipe(file: Path) -> bool:
    """Overwrite a file and delete it. On an SSD, the drive itself may still keep an old copy."""
    for _ in range(50):
        try:
            with file.open("r+b") as opened:
                left = opened.seek(0, os.SEEK_END)
                opened.seek(0)
                while left > 0:
                    opened.write(bytes(min(left, PIECE)))
                    left -= PIECE
                opened.flush()
                os.fsync(opened.fileno())
            file.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(0.1)  # Somebody has it open at this moment, such as a virus scanner.
    return False


class _closed_logs:  # noqa: N801
    """Windows does not delete a file that is open. The log opens a new one by itself."""

    def __enter__(self) -> None:
        handlers = logging.getLogger().handlers
        self._files = [item for item in handlers if isinstance(item, RotatingFileHandler)]
        for item in self._files:
            item.acquire()
            if item.stream:
                item.stream.close()
                item.stream = None

    def __exit__(self, *_: object) -> None:
        for item in self._files:
            item.release()


def _write_mark(home: Path, folder: Path) -> None:
    (home / MARK_NAME).write_text(json.dumps({"data_folder": str(folder)}), encoding="utf-8")


# Checking


def take_samples(folder: Path) -> list[bytes]:
    """Pick pieces of text from everywhere in the data, to look for them afterwards."""
    found: set[str] = set()
    for name in (DATABASE_NAME, INDEX_NAME):
        if not (folder / name).exists():
            continue
        with closing(sqlite3.connect(folder / name)) as database:
            database.text_factory = lambda raw: raw.decode("utf-8", "replace")
            query = "SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE '%fts5%'"
            tables = [row[0] for row in database.execute(query)]
            for table in tables:
                if table.startswith(("search", "words", "sqlite_", "alembic")):
                    continue
                query = f"SELECT * FROM {table} ORDER BY random() LIMIT 40"
                for row in database.execute(query):
                    for value in row:
                        if isinstance(value, str) and (pieces := _SAMPLE.findall(value[:20_000])):
                            found.add(max(pieces, key=len)[:40].strip())
    texts = [text for text in found if len(text) >= 12]
    random.shuffle(texts)
    return [text.encode() for text in texts[:MOST_SAMPLES]]


def look_for(samples: Sequence[bytes], folders: Sequence[Path]) -> tuple[int, list[str]]:
    """Search all files of Lumi for the samples, also in the form with two bytes for each letter."""
    files = {
        file
        for folder in folders
        for file in folder.rglob("*")
        if file.is_file() and file.name not in KEPT_FILES and "models" not in file.parts
    }
    if not samples:
        return len(files), []
    wide = [sample.decode().encode("utf-16-le") for sample in samples]
    pattern = re.compile(b"|".join(re.escape(item) for item in [*samples, *wide]))
    return len(files), [str(file) for file in files if _holds(file, pattern)]


def _holds(file: Path, pattern: re.Pattern[bytes]) -> bool:
    for _ in range(50):
        try:
            with file.open("rb") as opened:
                before = b""
                while piece := opened.read(PIECE):
                    if pattern.search(before + piece):
                        return True
                    before = piece[-100:]
            return False
        except FileNotFoundError:
            return False
        except OSError:
            time.sleep(0.1)  # Such as a virus scanner, or Windows still removing the file.
    return True  # What cannot be read is not checked, so it does not count as clean.


# The export


def _write_export(folder: Path, settings: dict[str, object], log: list[dict[str, object]]) -> Path:
    folder.mkdir(exist_ok=True)
    data, name = folder.parent, uuid4().hex
    copy, unfinished = folder / f"{name}.db", folder / f"{name}.tmp"
    try:
        with (
            closing(sqlite3.connect(data / DATABASE_NAME)) as source,
            closing(sqlite3.connect(copy)) as target,
        ):
            source.backup(target)
        with ZipFile(unfinished, "w", ZIP_DEFLATED) as archive:
            archive.writestr("read me.txt", READ_ME)
            archive.write(copy, DATABASE_NAME)
            archive.writestr(PRINT_NAME, json.dumps(asdict(fingerprint(copy)), indent=2))
            archive.writestr("settings.json", json.dumps(settings, indent=2))
            entries = {"made_by": "Lumi", "entries": log}
            archive.writestr("audit-log.json", json.dumps(entries, ensure_ascii=False, indent=1))
            with closing(sqlite3.connect(copy)) as database:
                for path, text in _readable(database):
                    archive.writestr(path, text)
        ready = folder / f"{name}.zip"
        unfinished.replace(ready)
        return ready
    finally:
        for file in (copy, unfinished):
            if file.exists():
                _wipe(file)


def _readable(database: sqlite3.Connection) -> Iterator[tuple[str, str]]:
    """Write the content for people and for other programs."""
    query = "SELECT content, deleted_at FROM records ORDER BY created_at"
    rows = database.execute(query).fetchall()
    everything = [json.loads(content) | {"deleted_at": deleted} for content, deleted in rows]
    yield "everything.json", json.dumps(everything, ensure_ascii=False, indent=1)
    records: list[Record] = [load_record(json.loads(row[0])) for row in rows if row[1] is None]
    tasks = [item for item in records if isinstance(item, Task)]
    yield (
        "tasks.csv",
        _table(
            ("title", "status", "priority", "due", "notes"),
            [(t.title, t.status.value, t.priority.value, _day(t.due), t.notes) for t in tasks],
        ),
    )
    memories = [item for item in records if isinstance(item, Memory)]
    yield (
        "memories.csv",
        _table(
            ("fact", "state", "your words", "said on"),
            [(m.text, m.state, m.proof, _day(m.said_at)) for m in memories],
        ),
    )
    reminders = [item for item in records if isinstance(item, Reminder)]
    yield (
        "reminders.csv",
        _table(
            ("title", "details"),
            [(r.title, r.model_dump_json(exclude={"id", "kind"})) for r in reminders],
        ),
    )
    yield "calendar.ics", write_file(item for item in records if isinstance(item, Event))
    used: set[str] = set()
    for note in (item for item in records if isinstance(item, Note)):
        yield f"notes/{_file_name(note.title, used)}.md", f"# {note.title}\n\n{note.text}\n"
    said: dict[object, list[Message]] = {}
    for message in (item for item in records if isinstance(item, Message)):
        said.setdefault(message.conversation_id, []).append(message)
    used = set()
    for chat in (item for item in records if isinstance(item, Conversation)):
        parts = [
            f"**{'You' if m.role.value == 'user' else 'Lumi'}**, {_day(m.created_at)}\n\n{m.text}"
            for m in said.get(chat.id, [])
        ]
        text = "\n\n---\n\n".join([f"# {chat.title}", *parts])
        yield f"chats/{_file_name(chat.title, used)}.md", f"{text}\n"


def _table(names: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(names)
    for row in rows:
        # A cell that begins like this would be a formula in Excel, also if somebody else wrote it.
        writer.writerow([f"'{cell}" if cell.startswith(("=", "+", "-", "@")) else cell
                         for cell in row])  # fmt: skip
    return "\ufeff" + text.getvalue()


def _day(value: object) -> str:
    if value is None:
        return ""
    at = getattr(value, "at", value)
    return f"{at.astimezone():%Y-%m-%d %H:%M}" if isinstance(at, datetime) else str(at)


def _file_name(title: str, used: set[str]) -> str:
    """A name that Windows accepts, and that no other file has."""
    name = " ".join(re.sub(r"[^\w (),&-]+", " ", title).split())[:80].strip() or "Untitled"
    name = f"{name} file" if re.fullmatch(r"(?i)con|prn|aux|nul|(?:com|lpt)\d", name) else name
    chosen, number = name, 2
    while chosen.casefold() in used:
        chosen, number = f"{name} ({number})", number + 1
    used.add(chosen.casefold())
    return chosen


@dataclass(frozen=True)
class Restored:
    backup: Path | None
    """What was here before."""
    content: Fingerprint
    is_same: bool | None
    """The content is exactly what was exported. None if the export is too old to say it."""


def restore(home: Path, store: SettingsStore, file: Path, confirmed: bool) -> Restored:
    """Go on with an export. What was here before is kept as a backup.

    The export carries a fingerprint of the database. So Lumi can say if what comes back is
    exactly what was saved.
    """
    folder = store.current.data_folder
    try:
        with ZipFile(file) as archive:
            content = archive.read(DATABASE_NAME)
            values = json.loads(archive.read("settings.json"))
            known = json.loads(archive.read(PRINT_NAME)) if PRINT_NAME in archive.namelist() else {}
    except (OSError, KeyError, ValueError, BadZipFile) as error:
        raise LumiError(f"{file} is not an export of Lumi.") from error
    here, backup = folder / DATABASE_NAME, None
    if here.exists():
        with closing(sqlite3.connect(here)) as database:
            [count] = database.execute("SELECT count(*) FROM records").fetchone()
        if count and not confirmed:
            raise LumiError(
                f"There are {count} items in Lumi already. They would be replaced. A backup is "
                "made first. If you are sure, add --confirm."
            )
        if count:
            backup = back_up(folder, "before-restore")
    new = folder / "restore.tmp"
    new.write_bytes(content)
    with closing(sqlite3.connect(new)) as database:
        [state] = database.execute("PRAGMA quick_check(1)").fetchone()
    if state != "ok":
        new.unlink()
        raise LumiError("The database in this export is damaged. Nothing was changed.")
    found = fingerprint(new)
    is_same = found.code == known["code"] if "code" in known else None
    if is_same is False:
        new.unlink()
        raise LumiError(
            "The content of this export is not what Lumi has saved in it. Somebody or something "
            "has changed the file. Nothing was changed."
        )
    for end in ("-wal", "-shm"):
        (folder / f"{DATABASE_NAME}{end}").unlink(missing_ok=True)
    new.replace(here)
    upgrade_database(folder)
    store.update({name: value for name, value in values.items() if name not in KEPT_SETTINGS})
    (home / HEAD_NAME).unlink(missing_ok=True)
    return Restored(backup, found, is_same)
