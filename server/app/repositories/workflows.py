"""Saves what Lumi has learned from corrections, the plug-ins and tool servers, and what the
triggers of the workflows have seen."""

from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from app.core.database import Database, to_text
from app.models.tables import CorrectionRow, ToolRow, TriggerRow

type ToolMode = Literal["ask", "read", "free"]


@dataclass(frozen=True)
class Correction:
    words: str
    wrong: str
    assistant: str
    """The right one."""
    id: UUID = field(default_factory=uuid7)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ToolSet:
    """A plug-in or a tool server with its tools."""

    id: str
    kind: Literal["plugin", "server"]
    title: str
    source: dict[str, Any]
    about: str = ""
    mode: ToolMode = "ask"
    is_on: bool = True
    code: str = ""
    tools: list[dict[str, Any]] = field(default_factory=list)
    problem: str = ""
    added_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class WorkflowStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # Corrections

    async def corrections(self, limit: int = 500) -> list[Correction]:
        """The newest first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(CorrectionRow).order_by(CorrectionRow.id.desc()).limit(limit)
            )
            return [
                Correction(
                    row.words, row.wrong, row.assistant, UUID(row.id),
                    datetime.fromisoformat(row.created_at),
                )
                for row in rows
            ]  # fmt: skip

    async def add_correction(self, new: Correction) -> None:
        """Save a correction. The last word about the same message counts."""
        async with self._database.write() as session:
            await session.execute(delete(CorrectionRow).where(CorrectionRow.words == new.words))
            values = {**asdict(new), "id": str(new.id), "created_at": to_text(new.created_at)}
            await session.execute(insert(CorrectionRow).values(**values))

    async def remove_correction(self, correction_id: UUID) -> None:
        async with self._database.write() as session:
            await session.execute(
                delete(CorrectionRow).where(CorrectionRow.id == str(correction_id))
            )

    # Plug-ins and tool servers

    async def tool_sets(self) -> list[ToolSet]:
        async with self._database.read() as session:
            rows = await session.scalars(select(ToolRow).order_by(ToolRow.added_at))
            return [_tool_set(row) for row in rows]

    async def save_tools(self, item: ToolSet) -> None:
        values = {**asdict(item), "added_at": to_text(item.added_at)}
        async with self._database.write() as session:
            await session.execute(
                insert(ToolRow)
                .values(**values)
                .on_conflict_do_update(index_elements=["id"], set_=values)
            )

    async def remove_tools(self, tools_id: str) -> None:
        async with self._database.write() as session:
            await session.execute(delete(ToolRow).where(ToolRow.id == tools_id))

    # Triggers

    async def trigger_states(self) -> dict[tuple[UUID, str], dict[str, Any]]:
        async with self._database.read() as session:
            rows = await session.scalars(select(TriggerRow))
            return {(UUID(row.workflow_id), row.trigger_id): row.state for row in rows}

    async def save_trigger(self, workflow_id: UUID, trigger_id: str, state: dict[str, Any]) -> None:
        values = {"workflow_id": str(workflow_id), "trigger_id": trigger_id, "state": state}
        async with self._database.write() as session:
            await session.execute(
                insert(TriggerRow)
                .values(**values)
                .on_conflict_do_update(index_elements=["workflow_id", "trigger_id"], set_=values)
            )

    async def forget_trigger(self, workflow_id: UUID, trigger_id: str) -> None:
        async with self._database.write() as session:
            await session.execute(
                delete(TriggerRow).where(
                    TriggerRow.workflow_id == str(workflow_id), TriggerRow.trigger_id == trigger_id
                )
            )


def _tool_set(row: ToolRow) -> ToolSet:
    values = {item.name: getattr(row, item.name) for item in fields(ToolSet)}
    return ToolSet(**{**values, "added_at": datetime.fromisoformat(row.added_at)})
