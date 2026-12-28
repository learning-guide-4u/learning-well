"""Saves which folders the user has allowed."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid7

from sqlalchemy import delete, select

from app.core.boundary import Folder
from app.core.database import Database
from app.models.tables import FolderRow
from app.repositories.records import NotFoundError


@dataclass(frozen=True)
class AllowedFolder(Folder):
    added_at: datetime


class FolderStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def all(self) -> list[AllowedFolder]:
        async with self._database.read() as session:
            rows = await session.scalars(select(FolderRow).order_by(FolderRow.added_at))
            return [_load(row) for row in rows]

    async def allow(self, path: Path, can_write: bool) -> AllowedFolder:
        """Add a folder. If it is allowed already, only change what Lumi may do there."""
        async with self._database.write() as session:
            rows = await session.scalars(select(FolderRow))
            row = next((row for row in rows if Path(row.path) == path), None)
            if row is None:
                now = datetime.now(UTC).isoformat()
                row = FolderRow(id=str(uuid7()), path=str(path), added_at=now)
                session.add(row)
            row.can_write = can_write
            return _load(row)

    async def remove(self, folder_id: UUID) -> None:
        async with self._database.write() as session:
            gone = delete(FolderRow).where(FolderRow.id == str(folder_id)).returning(FolderRow.id)
            if await session.scalar(gone) is None:
                raise NotFoundError("This folder is not in the list.")


def _load(row: FolderRow) -> AllowedFolder:
    added_at = datetime.fromisoformat(row.added_at)
    return AllowedFolder(UUID(row.id), Path(row.path), row.can_write, added_at)
