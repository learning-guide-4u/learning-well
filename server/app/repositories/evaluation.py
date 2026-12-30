"""Saves the tests of the assistants, each score at once, and the test questions of the user."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert

from app.core.database import Database, to_text, to_time
from app.models.tables import CaseRow, QualityTestRow, ScoreRow
from app.repositories.records import NotFoundError

type TestKind = Literal["test", "compare", "judge"]
type TestStatus = Literal["waiting", "running", "done", "stopped", "failed"]
type Side = Literal["old", "new"]


@dataclass
class QualityTest:
    kind: TestKind
    content: dict[str, Any]
    id: UUID = field(default_factory=uuid7)
    status: TestStatus = "waiting"
    problem: str = ""
    job_id: UUID | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


@dataclass(frozen=True)
class Score:
    side: Side
    case_id: str
    number: int
    category: str
    score: float
    """From 0 to 1."""
    detail: dict[str, Any]
    """The answer, which fixed checks failed, and what the judge said."""
    cost: int = 0
    ms: int = 0


@dataclass(frozen=True)
class OwnCase:
    assistant: str
    content: dict[str, Any]
    id: UUID = field(default_factory=uuid7)
    is_on: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class EvaluationStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def add(self, test: QualityTest) -> None:
        async with self._database.write() as session:
            await session.execute(
                insert(QualityTestRow)
                .values(
                    id=str(test.id),
                    kind=test.kind,
                    status=test.status,
                    problem=test.problem,
                    content=test.content,
                    job_id=str(test.job_id) if test.job_id else None,
                    created_at=to_text(test.created_at),
                    finished_at=None,
                )
                .on_conflict_do_nothing()
            )

    async def change(
        self, test_id: UUID, status: TestStatus, problem: str = "", job_id: UUID | None = None
    ) -> None:
        values: dict[str, Any] = {"status": status, "problem": problem}
        if job_id:
            values["job_id"] = str(job_id)
        if status not in ("waiting", "running"):
            values["finished_at"] = to_text(datetime.now(UTC))
        async with self._database.write() as session:
            await session.execute(
                update(QualityTestRow).where(QualityTestRow.id == str(test_id)).values(**values)
            )

    async def test(self, test_id: UUID) -> QualityTest:
        async with self._database.read() as session:
            row = await session.get(QualityTestRow, str(test_id))
        if row is None:
            raise NotFoundError("This test does not exist.")
        return _test(row)

    async def tests(self, offset: int = 0, limit: int = 20) -> tuple[list[QualityTest], int]:
        """List the tests, the newest first."""
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(QualityTestRow.id)))
            newest = select(QualityTestRow).order_by(QualityTestRow.created_at.desc())
            rows = await session.scalars(newest.offset(offset).limit(limit))
            return [_test(row) for row in rows], total or 0

    async def remove(self, test_id: UUID) -> None:
        async with self._database.write() as session:
            await session.execute(delete(QualityTestRow).where(QualityTestRow.id == str(test_id)))

    async def add_score(self, test_id: UUID, score: Score) -> None:
        async with self._database.write() as session:
            new = insert(ScoreRow).values(test_id=str(test_id), **asdict(score))
            await session.execute(new.on_conflict_do_nothing())

    async def scores(self, test_ids: Sequence[UUID]) -> dict[UUID, list[Score]]:
        found: dict[UUID, list[Score]] = {test_id: [] for test_id in test_ids}
        async with self._database.read() as session:
            rows = await session.scalars(
                select(ScoreRow)
                .where(ScoreRow.test_id.in_([str(test_id) for test_id in test_ids]))
                .order_by(ScoreRow.category, ScoreRow.case_id, ScoreRow.side, ScoreRow.number)
            )
            for row in rows:
                found[UUID(row.test_id)].append(
                    Score(
                        "old" if row.side == "old" else "new",
                        row.case_id, row.number, row.category, row.score, row.detail, row.cost,
                        row.ms,
                    )
                )  # fmt: skip
        return found

    # The questions for own assistants

    async def cases(self, assistant: str | None = None) -> list[OwnCase]:
        query = select(CaseRow).order_by(CaseRow.created_at, CaseRow.id)
        if assistant:
            query = query.where(CaseRow.assistant == assistant)
        async with self._database.read() as session:
            return [_case(row) for row in await session.scalars(query)]

    async def add_cases(self, cases: Sequence[OwnCase]) -> None:
        async with self._database.write() as session:
            for case in cases:
                session.add(
                    CaseRow(
                        id=str(case.id),
                        assistant=case.assistant,
                        content=case.content,
                        is_on=case.is_on,
                        created_at=to_text(case.created_at),
                    )
                )

    async def change_case(self, case_id: UUID, content: dict[str, Any], is_on: bool) -> OwnCase:
        async with self._database.write() as session:
            row = await session.get(CaseRow, str(case_id))
            if row is None:
                raise NotFoundError("This question does not exist.")
            row.content, row.is_on = content, is_on
            return _case(row)

    async def remove_case(self, case_id: UUID) -> None:
        async with self._database.write() as session:
            await session.execute(delete(CaseRow).where(CaseRow.id == str(case_id)))


def _test(row: QualityTestRow) -> QualityTest:
    created = to_time(row.created_at)
    assert created
    return QualityTest(
        row.kind,  # type: ignore[arg-type]
        row.content,
        UUID(row.id),
        row.status,  # type: ignore[arg-type]
        row.problem,
        UUID(row.job_id) if row.job_id else None,
        created,
        to_time(row.finished_at),
    )


def _case(row: CaseRow) -> OwnCase:
    created = to_time(row.created_at)
    assert created
    return OwnCase(row.assistant, row.content, UUID(row.id), row.is_on, created)
