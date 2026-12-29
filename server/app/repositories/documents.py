"""Saves what the user decides about their documents: folders, contradictions and questions.

Unlike the index, this cannot be read again from the files. So it is kept with the other data.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid7

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert

from app.core.database import Database
from app.models.tables import (
    ContradictionRow,
    IndexedFolderRow,
    JobRow,
    QualityRunRow,
    QuestionRow,
)
from app.repositories.records import NotFoundError
from app.repositories.work import to_text

type Finder = Literal["indexing", "answering"]
type Decision = Literal["open", "settled", "ignored"]


@dataclass(frozen=True)
class IndexedFolder:
    id: UUID
    path: Path
    added_at: datetime


@dataclass(frozen=True)
class Side:
    """What one document says."""

    path: str
    name: str
    place: str
    quote: str
    value: str
    changed_at: str
    passage: str
    """The key of the passage."""


@dataclass(frozen=True)
class Contradiction:
    key: str
    topic: str
    sides: list[Side]
    """The newest file first."""
    found_by: Finder
    id: UUID
    found_at: datetime
    status: Decision = "open"
    choice: int | None = None


@dataclass(frozen=True)
class Question:
    id: UUID
    question: str
    file: str
    """The name of the file with the answer, or empty if the documents do not hold it."""
    text: str
    """Words that must be in the passage. Empty if any passage of the file is right."""


@dataclass(frozen=True)
class Result:
    question: str
    place: int
    """At which place the right passage was, or 0 if it was not found."""


@dataclass(frozen=True)
class QualityRun:
    id: UUID
    made_at: datetime
    method: str
    results: list[Result]


class DocumentStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # Folders

    async def folders(self) -> list[IndexedFolder]:
        async with self._database.read() as session:
            rows = await session.scalars(select(IndexedFolderRow).order_by(IndexedFolderRow.id))
            return [
                IndexedFolder(UUID(r.id), Path(r.path), datetime.fromisoformat(r.added_at))
                for r in rows
            ]

    async def add_folder(self, path: Path) -> IndexedFolder:
        folder = IndexedFolder(uuid7(), path, datetime.now(UTC))
        row = IndexedFolderRow(
            id=str(folder.id), path=str(path), added_at=folder.added_at.isoformat()
        )
        async with self._database.write() as session:
            session.add(row)
        return folder

    async def remove_folders(self, folder_ids: Sequence[UUID]) -> None:
        names = [str(folder_id) for folder_id in folder_ids]
        async with self._database.write() as session:
            await session.execute(delete(IndexedFolderRow).where(IndexedFolderRow.id.in_(names)))

    async def open_jobs(self) -> dict[UUID, UUID]:
        """Return the job that waits or runs for each folder."""
        still = ("waiting", "retrying", "running")
        async with self._database.read() as session:
            rows = await session.scalars(
                select(JobRow).where(JobRow.kind == "index", JobRow.status.in_(still))
            )
            return {UUID(row.content["folder_id"]): UUID(row.id) for row in rows}

    # Contradictions

    async def add_contradiction(self, found: Contradiction) -> None:
        """Save it, unless the same one is known. What the user decided about it stays."""
        values = {
            "id": str(found.id),
            "key": found.key,
            "topic": found.topic,
            "sides": [asdict(side) for side in found.sides],
            "found_by": found.found_by,
            "found_at": to_text(found.found_at),
            "status": found.status,
            "choice": found.choice,
        }
        new = insert(ContradictionRow).values(**values)
        changes = {"sides": values["sides"]}  # The file may have another name now.
        async with self._database.write() as session:
            await session.execute(new.on_conflict_do_update(index_elements=["key"], set_=changes))

    async def contradictions(self) -> list[Contradiction]:
        async with self._database.read() as session:
            rows = await session.scalars(
                select(ContradictionRow).order_by(ContradictionRow.found_at.desc())
            )
            return [
                Contradiction(
                    row.key,
                    row.topic,
                    [Side(**side) for side in row.sides],
                    row.found_by,  # type: ignore[arg-type]
                    UUID(row.id),
                    datetime.fromisoformat(row.found_at),
                    row.status,  # type: ignore[arg-type]
                    row.choice,
                )
                for row in rows
            ]

    async def decide(self, contradiction_id: UUID, status: Decision, choice: int | None) -> None:
        async with self._database.write() as session:
            changed = await session.scalar(
                update(ContradictionRow)
                .where(ContradictionRow.id == str(contradiction_id))
                .values(status=status, choice=choice)
                .returning(ContradictionRow.id)
            )
        if changed is None:
            raise NotFoundError("This contradiction is gone. One of the files has changed.")

    async def remove_contradictions(self, gone: Sequence[UUID]) -> None:
        names = [str(item) for item in gone]
        async with self._database.write() as session:
            await session.execute(delete(ContradictionRow).where(ContradictionRow.id.in_(names)))

    # Quality

    async def questions(self) -> list[Question]:
        async with self._database.read() as session:
            rows = await session.scalars(select(QuestionRow).order_by(QuestionRow.added_at))
            return [Question(UUID(row.id), row.question, row.file, row.text) for row in rows]

    async def save_question(self, question: Question) -> None:
        values = {"question": question.question, "file": question.file, "text": question.text}
        now = to_text(datetime.now(UTC))
        new = insert(QuestionRow).values(id=str(question.id), added_at=now, **values)
        async with self._database.write() as session:
            await session.execute(new.on_conflict_do_update(index_elements=["id"], set_=values))

    async def remove_question(self, question_id: UUID) -> None:
        async with self._database.write() as session:
            await session.execute(delete(QuestionRow).where(QuestionRow.id == str(question_id)))

    async def add_run(self, method: str, results: Sequence[Result]) -> QualityRun:
        run = QualityRun(uuid7(), datetime.now(UTC), method, [*results])
        row = QualityRunRow(
            id=str(run.id),
            made_at=to_text(run.made_at),
            method=method,
            results=[asdict(result) for result in results],
        )
        async with self._database.write() as session:
            session.add(row)
        return run

    async def runs(self) -> list[QualityRun]:
        """List all runs, the oldest first."""
        async with self._database.read() as session:
            rows = await session.scalars(select(QualityRunRow).order_by(QualityRunRow.id))
            return [
                QualityRun(
                    UUID(row.id),
                    datetime.fromisoformat(row.made_at),
                    row.method,
                    [Result(**result) for result in row.results],
                )
                for row in rows
            ]
