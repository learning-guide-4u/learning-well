"""Saves how the memories are used, how far Lumi has learned from each chat, and what to forget."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import aliased

from app.core.database import Database
from app.models.tables import ForgottenRow, LearnedChatRow, MemoryUseRow, RecordRow
from app.repositories.work import to_text


@dataclass(frozen=True)
class Use:
    assistant: str
    times: int
    last_at: datetime


class MemoryStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def count_use(self, ids: Sequence[UUID], assistant: str) -> None:
        """Count that an assistant got these memories along for one answer."""
        if not ids:
            return
        now = to_text(datetime.now(UTC))
        rows = [
            {"memory_id": str(i), "assistant": assistant, "times": 1, "last_at": now} for i in ids
        ]
        async with self._database.write() as session:
            await session.execute(
                insert(MemoryUseRow)
                .values(rows)
                .on_conflict_do_update(
                    index_elements=["memory_id", "assistant"],
                    set_={"times": MemoryUseRow.times + 1, "last_at": now},
                )
            )

    async def uses(self) -> dict[UUID, list[Use]]:
        async with self._database.read() as session:
            rows = await session.scalars(select(MemoryUseRow).order_by(MemoryUseRow.times.desc()))
            found: dict[UUID, list[Use]] = {}
            for row in rows:
                use = Use(row.assistant, row.times, datetime.fromisoformat(row.last_at))
                found.setdefault(UUID(row.memory_id), []).append(use)
        return found

    async def quiet_chats(self, before: datetime, limit: int = 5) -> list[UUID]:
        """List chats in which something new was said, but nothing since a time."""
        message = aliased(RecordRow)
        last = func.max(message.created_at)
        async with self._database.read() as session:
            rows = await session.scalars(
                select(message.parent_id)
                .join(RecordRow, RecordRow.id == message.parent_id)
                .outerjoin(LearnedChatRow, LearnedChatRow.chat_id == message.parent_id)
                .where(message.kind == "message", RecordRow.deleted_at.is_(None))
                .group_by(message.parent_id)
                .having(
                    last < to_text(before),
                    or_(LearnedChatRow.until.is_(None), last > LearnedChatRow.until),
                )
                .order_by(last.desc())
                .limit(limit)
            )
            return [UUID(chat_id) for chat_id in rows if chat_id]

    async def learned_until(self, chat_id: UUID) -> datetime | None:
        async with self._database.read() as session:
            row = await session.get(LearnedChatRow, str(chat_id))
            return datetime.fromisoformat(row.until) if row else None

    async def learned(self, chat_id: UUID, until: datetime) -> None:
        values = {"chat_id": str(chat_id), "until": to_text(until)}
        async with self._database.write() as session:
            new = insert(LearnedChatRow).values(**values)
            await session.execute(
                new.on_conflict_do_update(index_elements=["chat_id"], set_=values)
            )

    async def never_again(self, marks: Collection[str]) -> None:
        async with self._database.write() as session:
            for mark in marks:
                await session.execute(
                    insert(ForgottenRow).values(mark=mark).on_conflict_do_nothing()
                )

    async def is_forgotten(self, marks: Collection[str]) -> bool:
        async with self._database.read() as session:
            chosen = ForgottenRow.mark.in_(marks)
            return bool(await session.scalar(select(func.count()).where(chosen)))
