"""The one place that saves and reads records. The rest of Lumi does not need to know how.

Each save makes a new version and keeps the old ones. A caller names the version it started from, so
that a change made by someone else in the meantime is noticed and never overwritten.
"""

import asyncio
from collections.abc import Awaitable, Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from difflib import SequenceMatcher
from enum import StrEnum
from itertools import groupby
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ColumnElement,
    Float,
    Integer,
    and_,
    case,
    delete,
    exists,
    func,
    literal,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.database import Database, forget_in_backups
from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import (
    Event,
    Message,
    Moment,
    Record,
    RecordError,
    Role,
    Task,
    TaskStatus,
    change_record,
    load_record,
    save_record,
)
from app.core.repeats import orphans
from app.models.tables import RecordRow, VersionRow
from app.repositories.hooks import tell_hooks
from app.repositories.safety import forget_records

# Only Lumi itself sets these.
OWN_FIELDS = frozenset({"id", "kind", "version", "created_at", "updated_at"})
# Autosave makes many versions. Those in the same five minutes of the clock are shown as one.
SITTING_SECONDS = 5 * 60


class NotFoundError(LumiError):
    """There is no such record or version."""


class ChangedElsewhereError(LumiError):
    """Someone else changed the same fields first. Nothing was saved, and the user decides."""

    def __init__(
        self, mine: Record, theirs: Record, base: Record | None, fields: list[str]
    ) -> None:
        self.mine = mine
        self.theirs = theirs
        self.base = base
        """The version that both changes started from, if it is still kept."""
        self.fields = fields
        kind = _values(theirs)["kind"]
        super().__init__(f"This {kind} changed somewhere else. Nothing was saved.")

    def suggest(self) -> tuple[Record, list[int]] | None:
        """Combine both sides, and return the numbers of the text lines that the user should check.

        Texts are combined line by line. For any other field, such as a due date, mine is used.
        Return None if the result would not be valid, for example because it is too long.
        """
        mine, theirs = _values(self.mine), _values(self.theirs)
        before = _values(self.base) if self.base else theirs
        changes = {
            name: value
            for name, value in mine.items()
            if name not in OWN_FIELDS and value != before[name]
        }
        to_check: list[int] = []
        for name in {"text", "notes"} & set(self.fields):
            base = before[name] if self.base else ""
            changes[name], to_check = combine_text(base, mine[name], theirs[name])
        try:
            return change_record(self.theirs, changes), to_check
        except RecordError:
            return None


@dataclass(frozen=True)
class Version:
    number: int
    saved_at: datetime
    author: Role
    remark: str | None


@dataclass(frozen=True)
class DatedRecord:
    record: Record
    time: datetime
    """When it was deleted, or last used if it is not in the trash."""


class Sort(StrEnum):
    BEST = "best"
    """The best match first. Only for a search."""
    CHANGED = "changed"
    DUE = "due"
    PRIORITY = "priority"
    TITLE = "title"


@dataclass(frozen=True)
class Query:
    """What to look for. Every part that is set must fit."""

    words: str = ""
    kinds: tuple[str, ...] = ("note", "task", "message")
    old_versions: bool = False
    """Also search text that is only in an earlier version."""
    status: TaskStatus | None = None
    project_id: UUID | None = None
    due: tuple[date, str] | None = None
    """A day, and the time zone in which that day begins and ends."""
    pinned: bool | None = None
    sort: Sort = Sort.CHANGED
    descending: bool = True
    offset: int = 0
    limit: int = 20


@dataclass(frozen=True)
class Part:
    """A piece of text. The screen marks the pieces that match."""

    text: str
    is_match: bool


@dataclass(frozen=True)
class Found:
    record: Record
    """The current version."""
    title: list[Part]
    extract: list[Part]
    """The part of the text around the match. Empty without a search."""
    old_version: int | None
    """Set if the words are only in this earlier version."""


@dataclass(frozen=True)
class Page:
    items: list[Found]
    total: int


class RecordStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def create(self, record: Record, author: Role, save_id: str, tell: bool = True) -> Record:
        """Save a new record. Repeating the same save returns the first result.

        With `tell`, local scripts hear about it.
        """
        with recorder.step("create record", kind=_values(record)["kind"]):
            async with self._database.write() as session:
                if saved := await _find_save(session, record.id, save_id):
                    return saved
                if await session.get(RecordRow, str(record.id)):
                    raise RecordError("A record with this id exists already.")
                await _check_link(session, record)
                session.add(_fill(RecordRow(id=str(record.id)), record))
                await session.flush()  # The version below needs the record to exist.
                _add_version(session, record, author, save_id, remark=None)
                if tell:
                    await tell_hooks(session, "created", record)
            return record

    async def get(self, record_id: UUID) -> Record:
        async with self._database.read() as session:
            return load_record((await _find(session, record_id)).content)

    async def known_ids(self, ids: Sequence[UUID]) -> set[UUID]:
        """Return the ids that are in use already, also by records in the trash."""
        async with self._database.read() as session:
            found = await session.scalars(
                select(RecordRow.id).where(RecordRow.id.in_([str(record_id) for record_id in ids]))
            )
            return {UUID(record_id) for record_id in found}

    async def update(
        self,
        record_id: UUID,
        base_version: int,
        changes: Mapping[str, Any],
        author: Role,
        save_id: str,
        remark: str | None = None,
    ) -> Record:
        """Save changed fields. `base_version` is the version that the caller started from.

        If someone else changed other fields in the meantime, both changes are kept. If they changed
        the same field, nothing is saved.
        """
        if own := sorted(OWN_FIELDS & changes.keys()):
            raise RecordError(f"These fields cannot be changed: {', '.join(own)}.")

        def work(base: Record | None, current: Record) -> tuple[Record, None]:
            return combine(base, current, changes), None

        new, _ = await self.rewrite(record_id, base_version, work, author, save_id, remark)
        return new

    async def rewrite(
        self,
        record_id: UUID,
        base_version: int,
        work: Callable[[Record | None, Record], tuple[Record, Record | None]],
        author: Role,
        save_id: str,
        remark: str | None = None,
    ) -> tuple[Record, Record | None]:
        """Save what `work` makes of a record, and perhaps a second, new record, both or neither.

        `work` gets the version that the caller started from, if it is still kept, and the current
        one. Nobody else can save in between. Repeating the same save returns the first result.
        """
        with recorder.step("update record", version=base_version) as step:
            async with self._database.write() as session:
                row = await _find(session, record_id)
                step.add(kind=row.kind)
                second_id = f"{save_id} second"
                if saved := await _find_save(session, record_id, save_id):
                    return saved, await _find_save(session, None, second_id)
                current = load_record(row.content)
                base = await _find_version(session, record_id, base_version)
                combined, second = work(base, current)
                if second:
                    second = await _check_link(session, second, current)
                    session.add(_fill(RecordRow(id=str(second.id)), second))
                    await session.flush()
                    _add_version(session, second, author, second_id, remark=None)
                    await tell_hooks(session, "created", second)
                if _values(combined) == _values(current):
                    return current, second
                new = change_record(
                    combined,
                    {"version": current.version + 1, "updated_at": datetime.now(UTC)},
                )
                new = await _check_link(session, new, current)
                _fill(row, new)
                _add_version(session, new, author, save_id, remark)
                is_completed = _is_done(new) and not _is_done(current)
                await tell_hooks(session, "completed" if is_completed else "changed", new)
            return new, second

    async def history(self, record_id: UUID, every_save: bool = False) -> list[Version]:
        """List the versions, newest first.

        Quick saves by one author count as one version, unless every save is asked for.
        """
        async with self._database.read() as session:
            await _find(session, record_id)
            rows = await session.execute(
                select(
                    VersionRow.version, VersionRow.saved_at, VersionRow.author, VersionRow.remark
                )
                .where(VersionRow.record_id == str(record_id))
                .order_by(VersionRow.version)
            )
            versions = [
                Version(number, _time(saved_at), Role(author), remark)
                for number, saved_at, author, remark in rows
            ]
        return (versions if every_save else last_of_each_sitting(versions))[::-1]

    async def get_version(self, record_id: UUID, number: int) -> Record:
        async with self._database.read() as session:
            found = await _find_version(session, record_id, number)
        if found is None:
            raise NotFoundError("This version is no longer kept.")
        return found

    async def restore_version(
        self, record_id: UUID, number: int, base_version: int, author: Role, save_id: str
    ) -> Record:
        """Save the content of an old version as a new one, so that no history is lost."""
        old = _values(await self.get_version(record_id, number))
        content = {name: value for name, value in old.items() if name not in OWN_FIELDS}
        if content.get("project_id"):
            async with self._database.read() as session:
                if await session.get(RecordRow, content["project_id"]) is None:
                    content["project_id"] = None  # The project was removed for good.
        remark = f"Restored version {number}"
        return await self.update(record_id, base_version, content, author, save_id, remark)

    async def delete(self, record_id: UUID) -> None:
        """Move a record to the trash. What belongs to it stays linked, so it can come back."""
        with recorder.step("move to trash") as step:
            async with self._database.write() as session:
                row = await session.get(RecordRow, str(record_id))
                if row is None:
                    raise NotFoundError("This item does not exist.")
                step.add(kind=row.kind)
                if row.deleted_at is None:
                    row.deleted_at = _utc_text(datetime.now(UTC))
                    await tell_hooks(session, "deleted", load_record(row.content))

    async def restore(self, record_id: UUID) -> Record:
        """Take a record out of the trash, with everything as it was."""
        with recorder.step("restore from trash") as step:
            async with self._database.write() as session:
                row = await session.get(RecordRow, str(record_id))
                if row is None:
                    raise NotFoundError("This item was removed for good.")
                step.add(kind=row.kind)
                if row.deleted_at:
                    row.deleted_at = None
                    # Counts as a use, or the rule for old items would delete it again.
                    row.updated_at = _utc_text(datetime.now(UTC))
                    await tell_hooks(session, "restored", load_record(row.content))
                return load_record(row.content)

    async def trash(self) -> list[DatedRecord]:
        """List what is in the trash, newest first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RecordRow)
                .where(RecordRow.deleted_at.is_not(None))
                .order_by(RecordRow.deleted_at.desc())
            )
            return [
                DatedRecord(load_record(row.content), _time(str(row.deleted_at))) for row in rows
            ]

    async def count_linked(self, record_id: UUID) -> int:
        """Count the tasks of a project or the messages of a conversation."""
        async with self._database.read() as session:
            found = await session.scalar(
                select(func.count()).where(
                    RecordRow.parent_id == str(record_id), RecordRow.deleted_at.is_(None)
                )
            )
        return found or 0

    async def old_items(self, before: datetime) -> list[DatedRecord]:
        """List finished tasks and conversations that nobody has touched since a time."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RecordRow).where(_is_old(before)).order_by(RecordRow.updated_at)
            )
            return [DatedRecord(load_record(row.content), _time(row.updated_at)) for row in rows]

    async def move_old_to_trash(self, before: datetime, now: datetime) -> int:
        async with self._database.write() as session:
            old = select(RecordRow.id).where(_is_old(before))
            moved = await session.scalars(
                update(RecordRow)
                .where(RecordRow.id.in_(old))
                .values(deleted_at=_utc_text(now))
                .returning(RecordRow.content)
            )
            contents = moved.all()
            for content in contents:
                await tell_hooks(session, "deleted", load_record(content))
            return len(contents)

    async def empty_trash(self, before: datetime, only: UUID | None = None) -> int:
        """Remove for good what was deleted before a time, or one item, with its history.

        The messages of a chat go with it, and what Lumi noticed in it by itself. The tasks of a
        project stay, without a project.
        """
        chosen = [RecordRow.deleted_at < _utc_text(before)]
        if only:
            chosen.append(RecordRow.id == str(only))
        async with self._database.write() as session:
            found = await session.scalars(select(RecordRow.id).where(*chosen))
            ids = found.all()
            for record_id in ids:
                belongs = RecordRow.parent_id == record_id
                learned = and_(
                    RecordRow.kind == "memory",
                    RecordRow.content["origin"].as_string() == "chat",
                    RecordRow.content["source_id"]
                    .as_string()
                    .in_(select(RecordRow.id).where(belongs, RecordRow.kind == "message")),
                )
                noticed = await session.scalars(select(RecordRow.id).where(learned))
                await self._forget(session, noticed.all())
                await session.execute(delete(RecordRow).where(belongs, RecordRow.kind == "message"))
                await session.execute(update(RecordRow).where(belongs).values(parent_id=None))
            await self._forget(session, ids)
        await self._forget_copies(ids)
        return len(ids)

    async def remove(self, record_id: UUID) -> None:
        """Remove one record for good, with its history. Nothing of it can come back."""
        with recorder.step("remove for good"):
            async with self._database.write() as session:
                row = await _find(session, record_id)
                await self._forget(session, [row.id])
            await self._forget_copies([str(record_id)])

    @staticmethod
    async def _forget(session: AsyncSession, ids: Sequence[str]) -> None:
        if ids:
            await session.execute(delete(RecordRow).where(RecordRow.id.in_(ids)))
            await forget_records(session, ids)

    async def _forget_copies(self, ids: Sequence[str]) -> None:
        if ids:
            await self._database.forget_deleted()
            await asyncio.to_thread(forget_in_backups, self._database.folder, ids)

    async def remove_old_versions(self, before: datetime, thin_before: datetime) -> int:
        """Remove versions that were replaced before a time, and thin out older quick saves.

        The current version always stays.
        """
        newer = aliased(VersionRow)
        replaced = exists().where(
            newer.record_id == VersionRow.record_id,
            newer.version > VersionRow.version,
            newer.saved_at < _utc_text(before),
        )
        async with self._database.write() as session:
            removed = await session.scalars(
                delete(VersionRow).where(replaced).returning(VersionRow.id)
            )
            unwanted = set(removed.all())
            rows = await session.execute(
                select(
                    VersionRow.id,
                    VersionRow.record_id,
                    VersionRow.version,
                    VersionRow.saved_at,
                    VersionRow.author,
                    VersionRow.remark,
                )
                .where(VersionRow.saved_at < _utc_text(thin_before))
                .order_by(VersionRow.record_id, VersionRow.version)
            )
            for _, group in groupby(rows, key=lambda row: row.record_id):
                found = list(group)
                versions = [
                    Version(row.version, _time(row.saved_at), Role(row.author), row.remark)
                    for row in found
                ]
                kept = {version.number for version in last_of_each_sitting(versions)}
                extra = [row.id for row in found if row.version not in kept]
                await session.execute(delete(VersionRow).where(VersionRow.id.in_(extra)))
                unwanted.update(extra)
        if unwanted:
            await self._database.forget_deleted()
        return len(unwanted)

    async def events(self, first: date, last: date) -> list[Event]:
        """List the events that may touch these days: all repeating ones, and single ones near."""
        margin = timedelta(days=2)  # The day can differ between zones.
        end = RecordRow.content[("end", "at")].as_string()
        ends = func.datetime(func.coalesce(end, RecordRow.content["end"].as_string()))
        async with self._database.read() as session:
            rows = await session.scalars(
                select(RecordRow.content).where(
                    RecordRow.kind == "event",
                    RecordRow.deleted_at.is_(None),
                    RecordRow.sort_time < (last + margin).isoformat(),
                    or_(
                        RecordRow.content[("repeat", "every")].as_string().is_not(None),
                        ends >= (first - margin).isoformat(),
                    ),
                )
            )
            records = [load_record(content) for content in rows]
        return [record for record in records if isinstance(record, Event)]

    async def reuse[T](self, key: Hashable, work_out: Callable[[], Awaitable[T]]) -> T:
        """Work something out only if records have changed since the last time."""
        return await self._database.reuse(key, work_out)

    async def conversations(self, offset: int, limit: int) -> tuple[list[DatedRecord], int]:
        """List the chats with the time of their last message, newest first, and count them all."""
        message = aliased(RecordRow)
        last = (
            select(func.max(message.created_at))
            .where(message.parent_id == RecordRow.id)
            .scalar_subquery()
        )
        used = func.coalesce(last, RecordRow.created_at)
        chosen = (RecordRow.kind == "conversation", RecordRow.deleted_at.is_(None))
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(RecordRow.id)).where(*chosen))
            rows = await session.execute(
                select(RecordRow.content, used)
                .where(*chosen)
                .order_by(used.desc(), RecordRow.id.desc())
                .offset(offset)
                .limit(limit)
            )
            return [DatedRecord(load_record(content), _time(at)) for content, at in rows], (
                total or 0
            )

    async def messages(
        self, conversation_id: UUID, limit: int, before: UUID | None = None
    ) -> list[Message]:
        """List the newest messages of a chat, oldest first, or those before a message."""
        async with self._database.read() as session:
            await _find(session, conversation_id)
            chosen = select(RecordRow.content).where(
                RecordRow.kind == "message",
                RecordRow.parent_id == str(conversation_id),
                RecordRow.deleted_at.is_(None),
            )
            if before:
                last = await _find(session, before)
                chosen = chosen.where(RecordRow.created_at < last.created_at)
            newest = chosen.order_by(RecordRow.created_at.desc(), RecordRow.id.desc()).limit(limit)
            records = [load_record(content) for content in await session.scalars(newest)]
        return [record for record in records if isinstance(record, Message)][::-1]

    async def find(self, query: Query) -> Page:
        """List or search records, without what is in the trash."""
        words = _search_words(query.words)
        if query.words.strip() and not words:
            return Page([], 0)
        chosen, score = _choose(query, words)
        order: Any
        match query.sort:
            case Sort.DUE:
                order = RecordRow.sort_time
            case Sort.PRIORITY:
                ranks = {"low": 1, "medium": 2, "high": 3}
                order = case(ranks, value=RecordRow.content["priority"].as_string())
            case Sort.TITLE:
                order = func.lower(RecordRow.content["title"].as_string())
            case _:
                order = RecordRow.updated_at
        order = order.desc() if query.descending else order.asc()
        if query.sort is Sort.BEST and score is not None:
            order = score.asc()  # A lower number is a better match.
        async with self._database.read() as session:
            total = await session.scalar(select(func.count()).select_from(chosen.subquery()))
            rows = await session.execute(
                # The id decides between equal rows, so that no row is on two pages.
                chosen.order_by(order.nulls_last(), RecordRow.id.desc())
                .offset(query.offset)
                .limit(query.limit)
            )
            found = rows.all()
            marked = await _mark(session, words, [row.version_id for row in found])
        items = []
        for row in found:
            record = load_record(row.content)
            title, extract = marked.get(row.version_id, (_values(record).get("title", ""), ""))
            old = row.found_version if row.found_version != record.version else None
            items.append(Found(record, _parts(title), _parts(extract), old))
        return Page(items, total or 0)


def combine(base: Record | None, current: Record, changes: Mapping[str, Any]) -> Record:
    """Return the current record with the changes, unless both sides changed the same field."""
    mine = change_record(base or current, changes)
    before, now, wanted = _values(base or current), _values(current), _values(mine)
    changed = {name for name in wanted if name not in OWN_FIELDS and wanted[name] != before[name]}
    if base is None:  # The starting version is gone, so nobody can tell who changed what.
        both = {name for name in changed if wanted[name] != now[name]}
    else:
        both = {name for name in changed if now[name] not in (before[name], wanted[name])}
        if "exceptions" in both:
            days = _combine_exceptions(*(v["exceptions"] for v in (before, now, wanted)))
            if days is not None:
                wanted["exceptions"] = days
                both.remove("exceptions")
    if both:
        raise ChangedElsewhereError(mine, current, base, sorted(both))
    try:
        new = change_record(current, {name: wanted[name] for name in changed})
        fits = not (isinstance(new, Event) and orphans(new))
    except RecordError:
        fits = False
    if not fits:
        # Each change is fine alone but not together, such as a new start after a new end, or an
        # exception for a day that the series no longer has.
        raise ChangedElsewhereError(mine, current, base, sorted(changed))
    return new


def _combine_exceptions(
    before: list[dict[str, Any]], now: list[dict[str, Any]], wanted: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    """Combine the exceptions of an event day by day. None if both sides changed the same day."""
    old, theirs, mine = ({item["day"]: item for item in side} for side in (before, now, wanted))
    result = {}
    for day in old | theirs | mine:
        if mine.get(day) == old.get(day):
            result[day] = theirs.get(day)
        elif theirs.get(day) in (old.get(day), mine.get(day)):
            result[day] = mine.get(day)
        else:
            return None
    return [item for _, item in sorted(result.items()) if item]


def combine_text(base: str, mine: str, theirs: str) -> tuple[str, list[int]]:
    """Combine two changed texts line by line.

    Lines that both sides changed are kept from both. The numbers of these lines are returned too,
    counted from 1, so that the user can check them.
    """
    old, ours, other = (text.splitlines(keepends=True) for text in (base, mine, theirs))
    in_ours, in_other = _matching_lines(old, ours), _matching_lines(old, other)
    result: list[str] = []
    to_check: list[int] = []
    i = j = k = 0  # The next line of each text
    # Lines that nobody changed divide the texts into parts. The last step handles what is left.
    unchanged = [line for line in range(len(old)) if line in in_ours and line in in_other]
    for line in [*unchanged, len(old)]:
        end_ours, end_other = in_ours.get(line, len(ours)), in_other.get(line, len(other))
        part_old, part_ours, part_other = old[i:line], ours[j:end_ours], other[k:end_other]
        if part_other in (part_old, part_ours):
            result += part_ours
        elif part_ours == part_old:
            result += part_other
        else:
            if part_ours and not part_ours[-1].endswith("\n"):
                part_ours[-1] += "\n"
            first = len(result) + 1
            result += part_ours + part_other
            to_check += range(first, len(result) + 1)
        result += old[line : line + 1]
        i, j, k = line + 1, end_ours + 1, end_other + 1
    return "".join(result), to_check


def last_of_each_sitting(versions: list[Version]) -> list[Version]:
    """Group quick saves, oldest first, and return the last version of each group."""
    kept: list[Version] = []
    for version in versions:
        same = (
            kept
            and version.author == kept[-1].author
            and _sitting(version) == _sitting(kept[-1])
            # A version with a remark is a step of its own, and so is the one before it.
            and version.remark is None
            and kept[-1].remark is None
        )
        if same:
            kept[-1] = version
        else:
            kept.append(version)
    return kept


def _sitting(version: Version) -> int:
    return int(version.saved_at.timestamp()) // SITTING_SECONDS


def _matching_lines(old: list[str], new: list[str]) -> dict[int, int]:
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()
    return {block.a + n: block.b + n for block in blocks for n in range(block.size)}


def _values(record: Record) -> dict[str, Any]:
    return record.model_dump(mode="json")


def _utc_text(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="microseconds")


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


# These two characters mark a match inside a text. They have no meaning in any language.
MATCH_START, MATCH_END = "\ue000", "\ue001"


def _search_words(typed: str) -> str:
    """Turn what the user typed into a search for all words, each of which may be unfinished.

    The quotes make the database treat every sign as text and not as a command.
    """
    words = typed.replace("\0", " ").replace('"', " ").split()
    return " ".join(f'"{word}"*' for word in words if any(map(str.isalnum, word)))


def _choose(query: Query, words: str) -> tuple[Any, ColumnElement[Any] | None]:
    """Select the records that fit, with the version in which the words were found."""
    conversation = aliased(RecordRow)
    in_deleted_conversation = exists().where(
        RecordRow.kind == "message",
        conversation.id == RecordRow.parent_id,
        conversation.deleted_at.is_not(None),
    )
    conditions = [
        RecordRow.deleted_at.is_(None),
        RecordRow.kind.in_(query.kinds),
        ~in_deleted_conversation,
    ]
    if query.status:
        conditions.append(RecordRow.content["status"].as_string() == query.status)
    if query.project_id:
        conditions.append(RecordRow.parent_id == str(query.project_id))
    if query.pinned is not None:
        conditions.append(RecordRow.content["pinned"].as_boolean() == query.pinned)
    if query.due:
        day, zone = query.due
        start, end = (
            _utc_text(datetime.combine(day + timedelta(days=days), time(), ZoneInfo(zone)))
            for days in (0, 1)
        )
        due = RecordRow.sort_time
        conditions.append(or_(due == day.isoformat(), and_(due >= start, due < end)))
    if not words:
        nothing = select(
            RecordRow.content,
            RecordRow.version.label("found_version"),
            literal(0).label("version_id"),
        )
        return nothing.where(*conditions), None

    # "LIMIT -1" makes the database run the word search once, before the other conditions.
    hits = (
        text(
            "SELECT rowid AS version_id, bm25(search, 5.0, 1.0) AS score "  # A title counts more.
            "FROM search WHERE search MATCH :words LIMIT -1"
        )
        .bindparams(words=words)
        .columns(version_id=Integer, score=Float)
        .cte("hits")
    )
    if query.old_versions:
        hit, other = hits.alias(), aliased(VersionRow)
        # Show each record once, with the newest version that has the words.
        newer_hit = (
            exists()
            .select_from(hit.join(other, other.id == hit.c.version_id))
            .where(other.record_id == VersionRow.record_id, other.version > VersionRow.version)
        )
        conditions.append(~newer_hit)
    else:
        conditions.append(VersionRow.version == RecordRow.version)
    chosen = (
        select(
            RecordRow.content,
            VersionRow.version.label("found_version"),
            VersionRow.id.label("version_id"),
        )
        .join(VersionRow, VersionRow.record_id == RecordRow.id)
        .join(hits, hits.c.version_id == VersionRow.id)
        .where(*conditions)
    )
    return chosen, hits.c.score


async def _mark(
    session: AsyncSession, words: str, version_ids: list[int]
) -> dict[int, tuple[str, str]]:
    """Return the title and an extract of each version, with the matches marked."""
    if not words or not version_ids:
        return {}
    numbers = ", ".join(str(int(number)) for number in version_ids)
    rows = await session.execute(
        text(
            "SELECT rowid, highlight(search, 0, :start, :end), "
            "snippet(search, 1, :start, :end, '…', 24) "
            f"FROM search WHERE search MATCH :words AND rowid IN ({numbers})"
        ),
        {"words": words, "start": MATCH_START, "end": MATCH_END},
    )
    return {version_id: (title, extract) for version_id, title, extract in rows}


def _parts(marked: str) -> list[Part]:
    parts = []
    for index, piece in enumerate(marked.split(MATCH_START)):
        match, end, rest = piece.partition(MATCH_END) if index else ("", "", piece)
        parts += [Part(match, True)] if end else []
        parts += [Part(rest if end or not index else match, False)]
    return [part for part in parts if part.text]


def _is_old(before: datetime) -> ColumnElement[bool]:
    message = aliased(RecordRow)
    recent_message = exists().where(
        message.parent_id == RecordRow.id, message.created_at >= _utc_text(before)
    )
    return and_(
        RecordRow.deleted_at.is_(None),
        RecordRow.updated_at < _utc_text(before),
        or_(
            and_(RecordRow.kind == "task", RecordRow.content["status"].as_string() == "done"),
            and_(RecordRow.kind == "conversation", ~recent_message),
        ),
    )


def _is_done(record: Record) -> bool:
    return isinstance(record, Task) and record.status is TaskStatus.DONE


def _parent_id(record: Record) -> UUID | None:
    if isinstance(record, Task | Event):
        return record.project_id
    return record.conversation_id if isinstance(record, Message) else None


async def _check_link(
    session: AsyncSession, record: Record, before: Record | None = None
) -> Record:
    """Make sure that the project or conversation exists. A link that is already dead is removed."""
    parent_id = _parent_id(record)
    if parent_id is None:
        return record
    kind = "project" if isinstance(record, Task | Event) else "conversation"
    parent = await session.get(RecordRow, str(parent_id))
    if parent and parent.kind == kind:
        return record
    if isinstance(before, Task | Event) and before.project_id == parent_id:
        return change_record(record, {"project_id": None})
    raise RecordError(f"This {kind} does not exist.")


def _fill(row: RecordRow, record: Record) -> RecordRow:
    """Copy the record into its row, with the values needed to find, sort and link it."""
    row.kind = _values(record)["kind"]
    row.version = record.version
    row.created_at = _utc_text(record.created_at)
    row.updated_at = _utc_text(record.updated_at)
    row.content = save_record(record)
    row.parent_id = str(parent) if (parent := _parent_id(record)) else None
    row.sort_time = _sort_time(record)
    return row


def _sort_time(record: Record) -> str | None:
    time: Moment | date | None = None
    if isinstance(record, Task):
        time = record.due
    elif isinstance(record, Event):
        time = record.start
    if isinstance(time, Moment):
        return _utc_text(time.at)
    # A whole day, "2026-03-07", sorts before the times of that day.
    return time.isoformat() if time else None


def _add_version(
    session: AsyncSession, record: Record, author: Role, save_id: str, remark: str | None
) -> None:
    session.add(
        VersionRow(
            record_id=str(record.id),
            version=record.version,
            saved_at=_utc_text(record.updated_at),
            author=author,
            remark=remark,
            save_id=save_id,
            content=save_record(record),
        )
    )


async def _find(session: AsyncSession, record_id: UUID) -> RecordRow:
    row = await session.get(RecordRow, str(record_id))
    if row is None or row.deleted_at is not None:
        raise NotFoundError("This item does not exist or is in the trash.")
    if row.kind == "message":
        await _find(session, UUID(row.parent_id))  # A message is gone while its conversation is.
    return row


async def _find_version(session: AsyncSession, record_id: UUID, number: int) -> Record | None:
    content = await session.scalar(
        select(VersionRow.content).where(
            VersionRow.record_id == str(record_id), VersionRow.version == number
        )
    )
    return load_record(content) if content else None


async def _find_save(session: AsyncSession, record_id: UUID | None, save_id: str) -> Record | None:
    """Return the result of a save that was already done, for example before the answer got lost."""
    row = await session.scalar(select(VersionRow).where(VersionRow.save_id == save_id))
    if row is None:
        return None
    if record_id and row.record_id != str(record_id):
        raise RecordError("This save id was already used for another record.")
    return load_record(row.content)
