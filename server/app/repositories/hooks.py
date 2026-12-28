"""Saves which local scripts are told about changes, and what each of them was told.

A message for a script is saved in the same transaction as the change itself. So a crash can never
lose it, and no script hears about a change that was not saved.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Database
from app.core.errors import LumiError
from app.core.records import Event, Record, Task
from app.models.tables import HookMessageRow, HookRow

ACTIONS = ("created", "changed", "completed", "deleted", "restored")
CHANGES = tuple(
    f"{kind}.{action}"
    for kind in ("task", "event")
    for action in ACTIONS
    if (kind, action) != ("event", "completed")
)


class HookError(LumiError):
    """A hook cannot be added or found."""


@dataclass(frozen=True)
class Hook:
    id: UUID
    name: str
    changes: list[str]
    """What the script hears about, such as "task.completed"."""
    command: list[str]
    """The program and what it is started with."""


@dataclass(frozen=True)
class HookMessage:
    id: UUID
    hook: str
    """The name of the hook."""
    change: str
    status: str
    """Waiting, done or failed."""
    tries: int
    created_at: datetime
    finished_at: datetime | None
    answer: str
    """What the script wrote, or why it could not be told."""
    content: dict[str, Any]
    """Exactly what the script gets."""


async def tell_hooks(session: AsyncSession, action: str, record: Record) -> None:
    """Save a message for each script that wants to hear about this change."""
    if not isinstance(record, Task | Event):
        return
    change, now = f"{record.kind}.{action}", datetime.now(UTC)
    for hook in await session.scalars(select(HookRow)):
        if change not in hook.changes:
            continue
        message_id = str(uuid7())
        content = {
            "id": message_id,
            "change": change,
            "time": now.isoformat(),
            "record": record.model_dump(mode="json"),
        }
        session.add(
            HookMessageRow(
                id=message_id,
                hook_id=hook.id,
                record_id=str(record.id),
                change=change,
                status="waiting",
                tries=0,
                created_at=_text(now),
                next_try_at=_text(now),
                answer="",
                content=content,
            )
        )


class HookStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def all(self) -> list[Hook]:
        async with self._database.read() as session:
            return [_hook(row) for row in await session.scalars(select(HookRow))]

    async def add(self, name: str, changes: Sequence[str], command: Sequence[str]) -> None:
        async with self._database.write() as session:
            if await session.scalar(select(HookRow).where(HookRow.name == name)):
                raise HookError("There is a hook with this name already. Remove it first.")
            session.add(HookRow(id=str(uuid7()), name=name, changes=[*changes], command=[*command]))

    async def remove(self, name: str) -> None:
        """Forget a hook, and what its script was told."""
        async with self._database.write() as session:
            gone = delete(HookRow).where(HookRow.name == name).returning(HookRow.id)
            if await session.scalar(gone) is None:
                raise HookError("There is no hook with this name.")

    async def due(self, now: datetime) -> list[tuple[Hook, HookMessage]]:
        """Return the oldest message of each hook that should be told now."""
        async with self._database.read() as session:
            rows = await session.execute(
                select(HookRow, HookMessageRow)
                .join(HookMessageRow, HookMessageRow.hook_id == HookRow.id)
                .where(HookMessageRow.status == "waiting", HookMessageRow.next_try_at <= _text(now))
                .order_by(HookMessageRow.id)
            )
            first: dict[str, tuple[Hook, HookMessage]] = {}
            for hook, message in rows:
                first.setdefault(hook.id, (_hook(hook), _message(message, hook.name)))
        return [*first.values()]

    async def note(
        self, message_id: UUID, status: str, answer: str, next_try_at: datetime | None = None
    ) -> None:
        """Save how a try went."""
        now = datetime.now(UTC)
        async with self._database.write() as session:
            await session.execute(
                update(HookMessageRow)
                .where(HookMessageRow.id == str(message_id))
                .values(
                    status=status,
                    answer=answer,
                    tries=HookMessageRow.tries + 1,
                    next_try_at=_text(next_try_at or now),
                    finished_at=None if status == "waiting" else _text(now),
                )
            )

    async def messages(self, offset: int, limit: int) -> tuple[list[HookMessage], int]:
        """List what the scripts were told, newest first, and how many messages there are."""
        async with self._database.read() as session:
            total = await session.scalar(select(func.count()).select_from(HookMessageRow))
            rows = await session.execute(
                select(HookMessageRow, HookRow.name)
                .join(HookRow, HookRow.id == HookMessageRow.hook_id)
                .order_by(HookMessageRow.id.desc())
                .offset(offset)
                .limit(limit)
            )
            return [_message(row, name) for row, name in rows], total or 0

    async def remove_old(self, before: datetime) -> None:
        async with self._database.write() as session:
            await session.execute(
                delete(HookMessageRow).where(
                    HookMessageRow.status != "waiting", HookMessageRow.created_at < _text(before)
                )
            )


def _text(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="microseconds")


def _hook(row: HookRow) -> Hook:
    return Hook(UUID(row.id), row.name, row.changes, row.command)


def _message(row: HookMessageRow, hook: str) -> HookMessage:
    return HookMessage(
        id=UUID(row.id),
        hook=hook,
        change=row.change,
        status=row.status,
        tries=row.tries,
        created_at=datetime.fromisoformat(row.created_at),
        finished_at=datetime.fromisoformat(row.finished_at) if row.finished_at else None,
        answer=row.answer,
        content=row.content,
    )
