"""The SQLite database: opening it, and changing its structure safely.

The structure changes in numbered steps, which are the files in app/migrations. The database
remembers its own step, so Lumi knows which steps are still missing.
"""

import asyncio
import os
import sqlite3
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Hashable, Sequence
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Connection, Engine, create_engine, event
from sqlalchemy.exc import DatabaseError as SqlError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.errors import LumiError

DATABASE_NAME = "lumi.db"
BACKUP_FOLDER = "backups"
MIGRATIONS = Path(__file__).parent.parent / "migrations"
PREVIOUS_RELEASE = "0012"
"""The last step of the release before this one. Lumi can go back to it."""
MOST_REUSED = 50
DAILY = "daily"
KEPT_DAILY = 7
EVERY_DAY = timedelta(hours=20)
"""A little less than a day, because Lumi does not start at the same minute each morning."""


def to_text(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="microseconds")


def to_time(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


class DatabaseError(LumiError):
    """The database cannot be opened or changed."""


class Database:
    """Opens sessions for reading and writing. The structure must be up to date already."""

    def __init__(self, data_folder: Path) -> None:
        self.folder = data_folder
        self._engine = create_async_engine(_url("sqlite+aiosqlite", data_folder / DATABASE_NAME))
        _configure(self._engine.sync_engine)
        writing = self._engine.execution_options(writing=True)
        self._readers = async_sessionmaker(self._engine, expire_on_commit=False)
        self._writers = async_sessionmaker(writing, expire_on_commit=False)
        self._watcher: AsyncConnection | None = None
        self._watching = asyncio.Lock()
        self._results: OrderedDict[Hashable, tuple[int, Any]] = OrderedDict()
        self._open = asyncio.Event()
        self._open.set()
        self._active = 0

    @asynccontextmanager
    async def read(self) -> AsyncIterator[AsyncSession]:
        async with self._turn(), self._readers() as session:
            yield session

    @asynccontextmanager
    async def write(self) -> AsyncIterator[AsyncSession]:
        """Save everything at the end, or nothing if an error happens. Writers take turns."""
        async with self._turn(), self._writers.begin() as session:
            yield session

    @asynccontextmanager
    async def _turn(self) -> AsyncIterator[None]:
        await self._open.wait()
        self._active += 1
        try:
            yield
        finally:
            self._active -= 1

    @asynccontextmanager
    async def alone(self) -> AsyncIterator[None]:
        """Let go of the file, so that it can be replaced. Everybody else waits meanwhile."""
        self._open.clear()
        try:
            async with asyncio.timeout(10):
                while self._active:
                    await asyncio.sleep(0.02)
            await self.close()
            yield
        except TimeoutError:
            raise DatabaseError("Lumi is busy with something else. Try again.") from None
        finally:
            self._open.set()

    async def reuse[T](self, key: Hashable, work_out: Callable[[], Awaitable[T]]) -> T:
        """Return the result of last time, unless anything at all was saved since then.

        SQLite itself counts the changes, also those of another program such as `load-samples`. The
        number is read before the work, so a change during the work counts as newer.
        """
        number = await self._change_number()
        saved = self._results.get(key)
        if saved and saved[0] == number:
            self._results.move_to_end(key)
            result: T = saved[1]
            return result
        result = await work_out()
        self._results[key] = (number, result)
        self._results.move_to_end(key)
        if len(self._results) > MOST_REUSED:
            self._results.popitem(last=False)
        return result

    async def _change_number(self) -> int:
        """The number changes when another connection saves, so this one does nothing else."""
        async with self._turn(), self._watching:
            if self._watcher is None:
                self._watcher = await self._engine.connect()
            driver = (await self._watcher.get_raw_connection()).driver_connection
            assert driver is not None
            async with driver.execute("PRAGMA data_version") as cursor:
                [number] = await cursor.fetchone()
            return int(number)

    async def forget_deleted(self) -> None:
        """Empty SQLite's side file, which may still hold text that was just deleted."""
        async with self._turn(), self._engine.connect() as connection:
            driver = (await connection.get_raw_connection()).driver_connection
            assert driver is not None
            await driver.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    async def close(self) -> None:
        if self._watcher:
            await self._watcher.close()
            self._watcher = None
        self._results.clear()
        await self._engine.dispose()


def upgrade_database(data_folder: Path) -> bool:
    """Create the database or bring it up to date. Return True if it changed.

    An existing database is backed up first. All missing steps succeed together, or none is kept.
    """
    file = data_folder / DATABASE_NAME
    steps = ScriptDirectory(str(MIGRATIONS), version_locations=[str(MIGRATIONS)])
    newest = steps.get_current_head()
    engine = create_engine(_url("sqlite", file), execution_options={"writing": True})
    _configure(engine)
    try:
        with engine.begin() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
        if current == newest:
            return False
        if current is not None:
            if current not in {step.revision for step in steps.walk_revisions()}:
                raise DatabaseError(
                    f"{file} was changed by a newer version of Lumi. Update Lumi to use it."
                )
            back_up(data_folder, current)
        with engine.begin() as connection:
            _run_steps(connection, steps, current, newest)
        return True
    except (SqlError, sqlite3.Error, OSError) as error:
        reason = error.orig if isinstance(error, SqlError) else error
        raise DatabaseError(
            f"{file} could not be opened or upgraded ({reason}). Nothing was changed. "
            "To go back to the newest good copy, run: python -m app repair"
        ) from error
    finally:
        engine.dispose()


def undo_upgrade(data_folder: Path) -> Path:
    """Go back to the structure of the release before this one. Return the backup made first.

    A database that is already older goes back one more step.
    """
    file = data_folder / DATABASE_NAME
    steps = ScriptDirectory(str(MIGRATIONS), version_locations=[str(MIGRATIONS)])
    if not file.exists():
        raise DatabaseError(f"There is no database in {data_folder}.")
    engine = create_engine(_url("sqlite", file), execution_options={"writing": True})
    _configure(engine)
    try:
        with engine.begin() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
        step = next((step for step in steps.walk_revisions() if step.revision == current), None)
        if step is None or step.down_revision is None:
            raise DatabaseError("There is no earlier structure to go back to.")
        is_newer = step.revision > PREVIOUS_RELEASE
        target = PREVIOUS_RELEASE if is_newer else str(step.down_revision)
        copy = back_up(data_folder, step.revision)
        with engine.begin() as connection:
            _run_steps(connection, steps, step.revision, target, back=True)
        return copy
    except (SqlError, sqlite3.Error, OSError) as error:
        reason = error.orig if isinstance(error, SqlError) else error
        raise DatabaseError(f"{file} was not changed ({reason}).") from error
    finally:
        engine.dispose()


def remove_old_backups(data_folder: Path, before: datetime) -> int:
    """Delete the backups made before a time, because they still hold deleted data."""
    old = [
        copy
        for copy in (data_folder / BACKUP_FOLDER).glob("*.db*")
        if copy.stat().st_mtime < before.timestamp()
    ]
    for copy in old:
        copy.unlink()
    return len(old)


def forget_in_backups(data_folder: Path, ids: Sequence[str]) -> None:
    """Take records out of all backups too. Otherwise a copy of what is gone would stay there."""
    for copy in (data_folder / BACKUP_FOLDER).glob("lumi-*.db"):
        times = copy.stat()
        with closing(sqlite3.connect(copy)) as database, database:
            for rule in ("foreign_keys", "secure_delete"):
                database.execute(f"PRAGMA {rule} = ON")
            values = [(record_id,) for record_id in ids]
            database.executemany(
                "DELETE FROM records WHERE parent_id = ? AND kind = 'message'", values
            )
            database.executemany("UPDATE records SET parent_id = NULL WHERE parent_id = ?", values)
            database.executemany("DELETE FROM records WHERE id = ?", values)
        # The rule for old backups counts from when a backup was made.
        os.utime(copy, ns=(times.st_atime_ns, times.st_mtime_ns))


def back_up(data_folder: Path, label: str) -> Path:
    """Copy the database, including changes that are still in SQLite's own side files."""
    folder = data_folder / BACKUP_FOLDER
    folder.mkdir(exist_ok=True)
    now = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S-%f")
    copy = folder / f"lumi-{now}-step-{label}.db"
    unfinished = copy.with_suffix(".tmp")
    with (
        closing(sqlite3.connect(data_folder / DATABASE_NAME)) as source,
        closing(sqlite3.connect(unfinished)) as target,
    ):
        source.backup(target)
    unfinished.replace(copy)
    return copy


def back_up_daily(data_folder: Path) -> Path | None:
    """Make today's copy, if there is none, and check it. The seven newest are kept."""
    if (last := last_backup(data_folder)) and datetime.now(UTC) - made_at(last) < EVERY_DAY:
        return None
    if problem := find_damage(data_folder / DATABASE_NAME):
        raise DatabaseError(f"{data_folder / DATABASE_NAME} is damaged ({problem}).")
    copy = back_up(data_folder, DAILY)
    if problem := find_damage(copy):
        copy.unlink()
        raise DatabaseError(f"The copy could not be read ({problem}).")
    copies = sorted((data_folder / BACKUP_FOLDER).glob(f"lumi-*-step-{DAILY}.db"), reverse=True)
    for old in copies[KEPT_DAILY:]:
        old.unlink()
    return copy


def last_backup(data_folder: Path) -> Path | None:
    """The names begin with the time, so the last one is the newest."""
    return max((data_folder / BACKUP_FOLDER).glob("lumi-*.db"), default=None)


def made_at(copy: Path) -> datetime:
    return datetime.fromtimestamp(copy.stat().st_mtime, UTC)


def find_damage(file: Path) -> str:
    """Let SQLite read the whole file. Return what is wrong, or nothing if it is fine."""
    if not file.exists():
        return "it is missing"
    try:
        with closing(sqlite3.connect(file)) as database:
            [state] = database.execute("PRAGMA quick_check(1)").fetchone()
            if state == "ok":
                database.execute("SELECT count(*) FROM records").fetchone()
        return "" if state == "ok" else "its inner structure is broken"
    except sqlite3.Error as error:
        return str(error)


def repair_database(data_folder: Path) -> tuple[Path, Path | None]:
    """Put the newest good copy in the place of a damaged database.

    The damaged files are kept under another name. Return the copy and the damaged file.
    """
    file = data_folder / DATABASE_NAME
    copies = sorted((data_folder / BACKUP_FOLDER).glob("lumi-*.db"), reverse=True)
    good = next((copy for copy in copies if not find_damage(copy)), None)
    if good is None:
        raise DatabaseError(
            f"There is no good copy in {data_folder / BACKUP_FOLDER}. If you have an export, run: "
            "python -m app restore <the zip file> --confirm"
        )
    new = data_folder / "repair.tmp"
    with closing(sqlite3.connect(good)) as source, closing(sqlite3.connect(new)) as target:
        source.backup(target)
    kept = None
    now = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S")
    for end in ("-wal", "-shm", ""):  # The side files first. They belong to the damaged one.
        old = data_folder / f"{DATABASE_NAME}{end}"
        if old.exists():
            kept = old.replace(data_folder / BACKUP_FOLDER / f"damaged-{now}.db{end}")
    new.replace(file)
    return good, kept


@dataclass(frozen=True)
class Fingerprint:
    """A short code for everything in a database. Two databases with equal content share it."""

    code: str
    rows: dict[str, int]
    """How many there are in each table."""
    last_change: str
    """When the newest version of anything was saved."""


def fingerprint(file: Path) -> Fingerprint:
    """Read every row of every table. The order of the rows and the free space do not count."""
    total, rows = sha256(), dict[str, int]()
    with closing(sqlite3.connect(file)) as database:
        query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        names = sorted(row[0] for row in database.execute(query))
        for name in names:
            if name.startswith("search"):  # The word index is made from the other tables.
                continue
            codes = sorted(
                sha256(repr(row).encode()).digest()
                for row in database.execute(f'SELECT * FROM "{name}"')
            )
            rows[name] = len(codes)
            total.update(name.encode())
            for code in codes:
                total.update(code)
        [last] = database.execute("SELECT max(saved_at) FROM versions").fetchone()
    whole = total.hexdigest()[:16]
    return Fingerprint("-".join(whole[n : n + 4] for n in range(0, 16, 4)), rows, last or "")


def _run_steps(
    connection: Connection,
    steps: ScriptDirectory,
    current: str | None,
    target: str | None,
    back: bool = False,
) -> None:
    def find_steps(_revision: Any, _context: Any) -> Any:
        if back:
            return steps._downgrade_revs(str(target), current)
        return steps._upgrade_revs(target or "head", current or "base")

    with EnvironmentContext(Config(), steps, fn=find_steps) as environment:
        environment.configure(connection=connection)
        environment.run_migrations()


def _url(driver: str, file: Path) -> URL:
    return URL.create(driver, database=str(file))


def _configure(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def set_up_connection(connection: Any, _: Any) -> None:
        connection.isolation_level = None  # Lumi starts each transaction itself, see below.
        cursor = connection.cursor()
        for rule in (
            "journal_mode = WAL",  # Reading and writing do not block each other.
            "synchronous = FULL",  # A finished save survives a power cut.
            "foreign_keys = ON",  # A link must lead to a record that exists.
            "busy_timeout = 5000",  # Wait up to 5 seconds for another writer.
            "secure_delete = ON",  # Overwrite what is deleted.
        ):
            cursor.execute(f"PRAGMA {rule}")
        cursor.close()

    @event.listens_for(engine, "begin")
    def begin(connection: Connection) -> None:
        # A writer takes its turn at the start. Two writers could otherwise both read an old value.
        writing = connection.get_execution_options().get("writing")
        connection.exec_driver_sql("BEGIN IMMEDIATE" if writing else "BEGIN")
