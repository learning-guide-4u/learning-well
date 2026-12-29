import asyncio
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, select, text

from app.core import database
from app.core.database import (
    BACKUP_FOLDER,
    DATABASE_NAME,
    Database,
    DatabaseError,
    upgrade_database,
)
from app.models.tables import Base, RecordRow

NEWEST = "0007"


def row(name: str, parent: str | None = None) -> RecordRow:
    now = "2026-03-02T09:00:00.000000+00:00"
    return RecordRow(
        id=name,
        kind="note",
        version=1,
        created_at=now,
        updated_at=now,
        parent_id=parent,
        content={"title": "कल की मीटिंग 🎉"},
    )


async def add(folder: Path, *rows: RecordRow) -> None:
    db = Database(folder)
    try:
        async with db.write() as session:
            session.add_all(rows)
    finally:
        await db.close()


def ids(folder: Path) -> list[str]:
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as connection:
        return [found for (found,) in connection.execute("SELECT id FROM records ORDER BY id")]


def add_step(folder: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    """Pretend that the next release has one more step."""
    steps = folder / "steps"
    shutil.copytree(database.MIGRATIONS, steps, ignore=shutil.ignore_patterns("__pycache__"))
    code = f"from alembic import op\nrevision = 'next'\ndown_revision = '{NEWEST}'\n{body}"
    (steps / "step_next.py").write_text(code, encoding="utf-8")
    monkeypatch.setattr(database, "MIGRATIONS", steps)


def test_new_database_matches_the_tables_in_the_code(tmp_path: Path) -> None:
    assert upgrade_database(tmp_path) is True
    assert upgrade_database(tmp_path) is False
    assert not (tmp_path / BACKUP_FOLDER).exists()

    engine = create_engine(f"sqlite:///{tmp_path / DATABASE_NAME}")
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_name": lambda name, *_: not str(name).startswith("search")},
        )
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()


def test_upgrade_keeps_the_data_and_makes_a_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade_database(tmp_path)
    asyncio.run(add(tmp_path, row("kept")))
    add_step(
        tmp_path, monkeypatch, "def upgrade():\n    op.execute('CREATE TABLE extra (id TEXT)')\n"
    )

    assert upgrade_database(tmp_path) is True

    assert ids(tmp_path) == ["kept"]
    [copy] = (tmp_path / BACKUP_FOLDER).iterdir()
    with closing(sqlite3.connect(copy)) as backup:
        assert backup.execute("SELECT id FROM records").fetchall() == [("kept",)]
        assert backup.execute("SELECT * FROM alembic_version").fetchall() == [(NEWEST,)]


def test_failed_upgrade_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upgrade_database(tmp_path)
    asyncio.run(add(tmp_path, row("kept")))
    add_step(
        tmp_path,
        monkeypatch,
        "def upgrade():\n"
        "    op.execute('CREATE TABLE extra (id TEXT)')\n"
        "    op.execute('DELETE FROM records')\n"
        "    op.execute('SELECT * FROM missing')\n",
    )

    with pytest.raises(DatabaseError, match="Nothing was changed"):
        upgrade_database(tmp_path)

    assert ids(tmp_path) == ["kept"]
    with closing(sqlite3.connect(tmp_path / DATABASE_NAME)) as connection:
        assert connection.execute("SELECT * FROM alembic_version").fetchall() == [(NEWEST,)]
        tables = connection.execute("SELECT name FROM sqlite_master WHERE name = 'extra'")
        assert tables.fetchall() == []


def test_database_from_a_newer_release_is_refused(tmp_path: Path) -> None:
    upgrade_database(tmp_path)
    with closing(sqlite3.connect(tmp_path / DATABASE_NAME)) as connection, connection:
        connection.execute("UPDATE alembic_version SET version_num = '9999'")

    with pytest.raises(DatabaseError, match="Update Lumi"):
        upgrade_database(tmp_path)


def test_damaged_database_is_explained_and_not_replaced(tmp_path: Path) -> None:
    file = tmp_path / DATABASE_NAME
    file.write_bytes(b"This is not a database. " * 100)

    with pytest.raises(DatabaseError, match="could not be opened"):
        upgrade_database(tmp_path)

    assert file.read_bytes().startswith(b"This is not")


def test_failed_save_leaves_nothing_behind(tmp_path: Path) -> None:
    upgrade_database(tmp_path)

    async def fail_halfway() -> None:
        db = Database(tmp_path)
        try:
            with pytest.raises(RuntimeError):
                async with db.write() as session:
                    session.add(row("half"))
                    await session.flush()
                    raise RuntimeError
        finally:
            await db.close()

    asyncio.run(fail_halfway())
    assert ids(tmp_path) == []


def test_link_to_a_missing_record_is_refused(tmp_path: Path) -> None:
    upgrade_database(tmp_path)

    with pytest.raises(Exception, match="FOREIGN KEY"):
        asyncio.run(add(tmp_path, row("child", parent="missing")))


def test_many_writers_take_turns_and_readers_do_not_wait(tmp_path: Path) -> None:
    upgrade_database(tmp_path)

    async def count() -> int:
        db = Database(tmp_path)

        async def add_one() -> None:
            async with db.write() as session:
                found = await session.get_one(RecordRow, "counter")
                await asyncio.sleep(0.005)
                found.version += 1

        try:
            async with db.write() as session:
                session.add(row("counter"))
            await asyncio.gather(*(add_one() for _ in range(20)))
            async with db.write() as writer, db.read() as reader:
                await writer.execute(text("UPDATE records SET version = 0"))
                version = await reader.scalar(select(RecordRow.version))
        finally:
            await db.close()
        assert version is not None
        return int(version)

    assert asyncio.run(count()) == 21
