"""Saves the user's changes to the list of models, and a record of every call of a model."""

import json
import zlib
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, cast, delete, func, select
from sqlalchemy.dialects.sqlite import insert

from app.core.database import Database, to_text
from app.core.providers import Model, Price
from app.core.settings import Failure
from app.models.tables import ModelCallRow, ModelRow, ModelTextRow, RecordRow
from app.repositories.records import NotFoundError

type Purpose = Literal[
    "reply", "shorten", "check", "compare", "documents", "meeting", "slides", "email", "learn",
    "route", "workflow", "test", "judge",
]  # fmt: skip
type Result = Literal["ok", "stopped"] | Failure


@dataclass
class ModelCall:
    """One try to get an answer from a model."""

    request_id: UUID
    model: str
    purpose: Purpose
    result: Result = "ok"
    detail: str = ""
    id: UUID = field(default_factory=uuid7)
    reply_id: UUID | None = None
    assistant: str = ""
    instructions: str = ""
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    ms: int = 0
    messages: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    is_estimate: bool = False
    cost: int = 0
    """In millionths of a millionth of a dollar, so that every sum is exact."""


@dataclass(frozen=True)
class Total:
    cost: int = 0
    replies: int = 0
    calls: int = 0
    failed_calls: int = 0
    failed_cost: int = 0


@dataclass(frozen=True)
class Group:
    """What was spent on one model, or by one assistant with one wording of its instructions."""

    name: str
    instructions: str
    cost: int
    calls: int
    failed_calls: int
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Spent:
    """What one answer cost, with all tries that it took."""

    chat_id: UUID | None
    title: str
    """Empty if the chat is gone, or if the answer was not for a chat."""
    calls: list[ModelCall]


@dataclass(frozen=True)
class Sent:
    """What a model has seen in one call, with labels in place of private details."""

    call: ModelCall
    chat_id: UUID | None
    scope: str
    """Where the labels belong to: the chat, the run or only this call."""
    question: str
    everything: list[str]


class UsageStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def own_models(self) -> list[Model]:
        async with self._database.read() as session:
            rows = await session.scalars(select(ModelRow).order_by(ModelRow.id))
            return [
                Model(
                    row.id,
                    Price(row.input_price, row.output_price, row.cached_price),
                    row.context,
                    is_on=row.is_on,
                    is_own=True,
                )
                for row in rows
            ]

    async def save_model(self, model: Model) -> None:
        values = {
            "input_price": model.price.input,
            "output_price": model.price.output,
            "cached_price": model.price.cached,
            "context": model.context,
            "is_on": model.is_on,
        }
        async with self._database.write() as session:
            new = insert(ModelRow).values(id=model.id, **values)
            await session.execute(new.on_conflict_do_update(index_elements=["id"], set_=values))

    async def forget_model(self, model_id: str) -> None:
        async with self._database.write() as session:
            await session.execute(delete(ModelRow).where(ModelRow.id == model_id))

    async def save_call(
        self, call: ModelCall, content: dict[str, Any], conversation_id: UUID | None
    ) -> None:
        values = asdict(call) | {
            "id": str(call.id),
            "request_id": str(call.request_id),
            "reply_id": call.reply_id and str(call.reply_id),
            "started_at": to_text(call.started_at),
        }
        packed = zlib.compress(json.dumps(content, ensure_ascii=False).encode())
        async with self._database.write() as session:
            await session.execute(insert(ModelCallRow).values(**values))
            chat = await session.get(RecordRow, str(conversation_id)) if conversation_id else None
            session.add(
                ModelTextRow(
                    call_id=str(call.id), conversation_id=chat.id if chat else None, content=packed
                )
            )

    async def text(self, call_id: UUID) -> dict[str, Any]:
        """Return what was sent and what came back."""
        async with self._database.read() as session:
            row = await session.get(ModelTextRow, str(call_id))
        if row is None:
            raise NotFoundError("The text of this call is no longer kept.")
        content: dict[str, Any] = json.loads(zlib.decompress(row.content))
        return content

    async def sent(self, offset: int, limit: int) -> tuple[list[Sent], int]:
        """List what was sent to models and is still kept, the newest first."""
        joined = select(ModelCallRow, ModelTextRow).join(
            ModelTextRow, ModelTextRow.call_id == ModelCallRow.id
        )
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(ModelTextRow.call_id)))
            rows = await session.execute(
                joined.order_by(ModelCallRow.started_at.desc()).offset(offset).limit(limit)
            )
            return [_sent(call, text) for call, text in rows], total or 0

    async def sent_with(self, call_id: UUID) -> Sent:
        async with self._database.read() as session:
            call = await session.get(ModelCallRow, str(call_id))
            text = await session.get(ModelTextRow, str(call_id))
            if call is None or text is None:
                raise NotFoundError("The text of this call is not kept any more.")
            return _sent(call, text)

    async def remove_old_texts(self, before: datetime) -> int:
        """Remove what was said in old calls. Their numbers stay, so the costs still add up."""
        old = select(ModelCallRow.id).where(ModelCallRow.started_at < to_text(before))
        async with self._database.write() as session:
            removed = await session.execute(
                delete(ModelTextRow)
                .where(ModelTextRow.call_id.in_(old))
                .returning(ModelTextRow.call_id)
            )
            count = len(removed.all())
        if count:
            await self._database.forget_deleted()
        return count

    async def for_replies(self, reply_ids: Sequence[UUID]) -> dict[UUID, list[ModelCall]]:
        """Return all calls that were made for these replies, the first one first."""
        found: dict[UUID, list[ModelCall]] = {}
        async with self._database.read() as session:
            rows = await session.scalars(
                select(ModelCallRow)
                .where(ModelCallRow.reply_id.in_([str(reply_id) for reply_id in reply_ids]))
                .order_by(ModelCallRow.started_at, ModelCallRow.id)
            )
            for row in rows:
                call = _call(row)
                assert call.reply_id
                found.setdefault(call.reply_id, []).append(call)
        return found

    async def of_request(self, request_id: UUID) -> list[ModelCall]:
        """Return the tries to get one answer."""
        chosen = ModelCallRow.request_id == str(request_id)
        async with self._database.read() as session:
            rows = await session.scalars(select(ModelCallRow).where(chosen))
            return [_call(row) for row in rows]

    async def total(self, first: date | None, last: date | None, zone: str) -> Total:
        """Add up what was spent on these days, as the user's own clock counts them."""
        failed = ModelCallRow.result.not_in(("ok", "stopped"))
        query = select(
            func.coalesce(func.sum(ModelCallRow.cost), 0),
            func.count(ModelCallRow.reply_id.distinct()),
            func.count(ModelCallRow.id),
            func.coalesce(func.sum(cast(failed, Integer)), 0),
            func.coalesce(func.sum(ModelCallRow.cost).filter(failed), 0),
        )
        if first:
            query = query.where(ModelCallRow.started_at >= _midnight(first, zone))
        if last:
            after = last + timedelta(days=1)
            query = query.where(ModelCallRow.started_at < _midnight(after, zone))
        async with self._database.read() as session:
            row = (await session.execute(query)).one()
        return Total(*row)

    async def spent_by(self, assistant: str, since: datetime) -> int:
        """Add up what one assistant has spent since a time."""
        async with self._database.read() as session:
            found = await session.scalar(
                select(func.sum(ModelCallRow.cost)).where(
                    ModelCallRow.assistant == assistant,
                    ModelCallRow.started_at >= to_text(since),
                )
            )
        return found or 0

    async def since(self, time: datetime) -> list[ModelCall]:
        """List the calls after a time, the first one first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(ModelCallRow)
                .where(ModelCallRow.started_at >= to_text(time))
                .order_by(ModelCallRow.started_at)
            )
            return [_call(row) for row in rows]

    async def daily(self, since: datetime, zone: str = "") -> dict[str, int]:
        """Add up the costs of each day, on the clock of this computer or of a time zone."""
        clock = ZoneInfo(zone) if zone else None
        days: dict[str, int] = {}
        async with self._database.read() as session:
            rows = await session.execute(
                select(ModelCallRow.started_at, ModelCallRow.cost).where(
                    ModelCallRow.started_at >= to_text(since), ModelCallRow.cost > 0
                )
            )
            for started_at, cost in rows:
                day = datetime.fromisoformat(started_at).astimezone(clock).date().isoformat()
                days[day] = days.get(day, 0) + cost
        return days

    async def groups(
        self, first: date, zone: str, by: Literal["model", "assistant"]
    ) -> list[Group]:
        """Add up what was spent since a day, for each model or for each assistant."""
        names: tuple[Any, Any] = (ModelCallRow.model, func.min(""))
        keys: list[Any] = [ModelCallRow.model]
        if by == "assistant":
            names = (ModelCallRow.assistant, ModelCallRow.instructions)
            keys = [*names]
        failed = ModelCallRow.result.not_in(("ok", "stopped"))
        cost = func.sum(ModelCallRow.cost)
        query = (
            select(
                *names,
                cost,
                func.count(ModelCallRow.id),
                func.sum(cast(failed, Integer)),
                func.sum(ModelCallRow.input_tokens),
                func.sum(ModelCallRow.output_tokens),
            )
            .where(ModelCallRow.started_at >= _midnight(first, zone))
            .group_by(*keys)
            .order_by(cost.desc(), *keys)
        )
        async with self._database.read() as session:
            return [Group(*row) for row in await session.execute(query)]

    async def spent(
        self, offset: int, limit: int, without: Sequence[str] = ()
    ) -> tuple[list[Spent], int]:
        """List the answers with their tries, the newest first, and count them all.

        `without` leaves out calls that were made for these purposes.
        """
        # All tries for a reply belong together, also those after "Send again".
        key = func.coalesce(ModelCallRow.reply_id, ModelCallRow.request_id)
        async with self._database.read() as session:
            wanted = ModelCallRow.purpose.not_in(without)
            total = await session.scalar(select(func.count(key.distinct())).where(wanted))
            newest = (
                select(key)
                .where(wanted)
                .group_by(key)
                .order_by(func.max(ModelCallRow.started_at).desc(), key)
                .offset(offset)
                .limit(limit)
            )
            keys = list(await session.scalars(newest))
            rows = await session.execute(
                select(ModelCallRow, key)
                .where(key.in_(keys))
                .order_by(ModelCallRow.started_at, ModelCallRow.id)
            )
            calls: dict[str, list[ModelCall]] = {name: [] for name in keys}
            for row, name in rows:
                calls[name].append(_call(row))
            chat, message = RecordRow.__table__.alias(), RecordRow.__table__.alias()
            titles = await session.execute(
                select(message.c.id, chat.c.id, chat.c.content["title"].as_string())
                .join(chat, chat.c.id == message.c.parent_id)
                .where(message.c.id.in_(keys), chat.c.deleted_at.is_(None))
            )
            known = {name: (UUID(chat_id), title) for name, chat_id, title in titles}
        found = []
        for name in keys:
            chat_id, title = known.get(name, (None, ""))
            found.append(Spent(chat_id, title or "", calls[name]))
        return found, total or 0


def _midnight(day: date, zone: str) -> str:
    return to_text(datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(zone)))


def _sent(call: ModelCallRow, text: ModelTextRow) -> Sent:
    messages = json.loads(zlib.decompress(text.content))["sent"]
    return Sent(
        _call(call),
        UUID(text.conversation_id) if text.conversation_id else None,
        text.conversation_id or call.reply_id or call.request_id,
        next((m["text"] for m in reversed(messages) if m["from"] == "human"), ""),
        [message["text"] for message in messages],
    )


def _call(row: ModelCallRow) -> ModelCall:
    values = {item.name: getattr(row, item.name) for item in fields(ModelCall)}
    values |= {
        "id": UUID(row.id),
        "request_id": UUID(row.request_id),
        "reply_id": UUID(row.reply_id) if row.reply_id else None,
        "started_at": datetime.fromisoformat(row.started_at),
    }
    return ModelCall(**values)
