"""Saves what the assistants did or want to do, the sealed log, hidden details and alerts.

Each line of the log is sealed: its code is made from its content and the code of the line before.
Whoever changes or removes a line breaks the chain. The words of a line can be removed on purpose,
when the thing they are about is removed for good. Another line then says so.
"""

import json
import re
import secrets
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Database, to_text, to_time
from app.core.errors import LumiError
from app.models.tables import AccessRow, AlertRow, AuditRow, HiddenRow, OperationRow

FIRST_SEAL = "0" * 64
AT_ONCE = 2000
FORGOT = "forget"

type Status = Literal[
    "waiting", "approved", "done", "failed", "denied", "expired", "would", "undone"
]
"""Approved means that Lumi is doing it now, or has to finish it after a restart."""


@dataclass
class Operation:
    """One change by an assistant."""

    id: UUID
    who: str
    title: str
    content: dict[str, Any]
    source_id: str
    chat_id: UUID | None = None
    asked: str = ""
    rule: str = ""
    why: str = ""
    status: Status = "approved"
    detail: str = ""
    lines: list[str] = field(default_factory=list)
    made: list[dict[str, Any]] = field(default_factory=list)
    problem: str = ""
    record_id: UUID | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    decided_at: datetime | None = None

    @property
    def deed(self) -> str:
        return str(self.content.get("deed", "write"))


@dataclass(frozen=True)
class Entry:
    """What a new line of the log says."""

    who: str
    deed: str
    decision: str
    what: str
    rule: str = ""
    why: str = ""
    place: str = ""
    record_id: UUID | None = None
    chat_id: UUID | None = None


@dataclass(frozen=True)
class Line:
    number: int
    at: datetime
    who: str
    deed: str
    decision: str
    rule: str
    what: str
    place: str
    why: str
    is_removed: bool
    seal: str


@dataclass(frozen=True)
class Check:
    """The result of checking the whole log."""

    is_whole: bool
    checked: int
    problem: str
    number: int | None
    """The line with the problem."""
    seal: str
    """The code of the newest line. It stands for the whole log up to there."""
    removed: int
    """How many lines have lost their words, because the thing was removed for good."""


@dataclass(frozen=True)
class Hidden:
    label: str
    kind: str
    value: str
    key: str


@dataclass(frozen=True)
class Alert:
    id: str
    kind: str
    title: str
    detail: str
    created_at: datetime
    seen_at: datetime | None = None


def make_mark(salt: str, words: str) -> str:
    return sha256(f"{salt}{words}".encode()).hexdigest()


def make_seal(before: str, values: Sequence[Any]) -> str:
    return sha256(json.dumps([before, *values], ensure_ascii=False).encode()).hexdigest()


def _sealed(row: Any) -> list[Any]:
    """The parts of a line that its seal covers."""
    return [row.number, row.at, row.who, row.deed, row.decision, row.rule, row.mark]


async def write_line(session: AsyncSession, entry: Entry) -> tuple[int, str]:
    """Add a line to the log, inside a write that is under way. Return its number and seal."""
    last = (
        await session.execute(
            select(AuditRow.number, AuditRow.seal).order_by(AuditRow.number.desc()).limit(1)
        )
    ).first()
    known = await session.scalar(text("SELECT seq FROM sqlite_sequence WHERE name = 'audit'"))
    number = max(last.number if last else 0, known or 0) + 1
    words = json.dumps(
        {"what": entry.what[:500], "place": entry.place[:500], "why": entry.why[:500]},
        ensure_ascii=False,
    )
    salt = secrets.token_hex(16)
    row = AuditRow(
        number=number,
        at=to_text(datetime.now(UTC)),
        who=entry.who,
        deed=entry.deed,
        decision=entry.decision,
        rule=entry.rule,
        words=words,
        salt=salt,
        mark=make_mark(salt, words),
        record_id=str(entry.record_id) if entry.record_id else None,
        chat_id=str(entry.chat_id) if entry.chat_id else None,
    )
    row.seal = make_seal(last.seal if last else FIRST_SEAL, _sealed(row))
    session.add(row)
    await session.flush()
    return number, row.seal


async def forget_words(session: AsyncSession, chosen: Any) -> int:
    """Remove the words of some lines for good. The lines stay, and a new one names them."""
    numbers = sorted(
        await session.scalars(
            update(AuditRow)
            .where(chosen, AuditRow.words.is_not(None))
            .values(words=None, salt=None, record_id=None, chat_id=None)
            .returning(AuditRow.number)
        )
    )
    if numbers:
        what = f"The words of {len(numbers)} lines were removed with what they were about"
        await write_line(session, Entry("lumi", FORGOT, "noted", what, rule=_ranges(numbers)))
    return len(numbers)


async def forget_records(session: AsyncSession, ids: Collection[str]) -> None:
    """Something was removed for good, so nothing here may still tell about it."""
    for place in range(0, len(ids), 500):
        some = [*ids][place : place + 500]
        await session.execute(
            delete(OperationRow).where(
                or_(OperationRow.record_id.in_(some), OperationRow.chat_id.in_(some))
            )
        )
        await session.execute(delete(HiddenRow).where(HiddenRow.scope.in_(some)))
        await forget_words(session, or_(AuditRow.record_id.in_(some), AuditRow.chat_id.in_(some)))


def _ranges(numbers: Sequence[int]) -> str:
    """Write 3, 4, 5, 9 as 3-5,9."""
    parts: list[list[int]] = []
    for number in numbers:
        if parts and parts[-1][1] == number - 1:
            parts[-1][1] = number
        else:
            parts.append([number, number])
    return ",".join(f"{a}-{b}" if a != b else f"{a}" for a, b in parts)


def _read_ranges(written: str) -> set[int]:
    found: set[int] = set()
    for part in filter(None, written.split(",")):
        first, _, last = part.partition("-")
        found |= {*range(int(first), int(last or first) + 1)}
    return found


class SafetyStore:
    def __init__(self, database: Database) -> None:
        self._database = database
        self.newest: tuple[int, str] | None = None
        """The number and the seal of the line that was written last."""

    # The log

    async def note(self, *entries: Entry) -> None:
        async with self._database.write() as session:
            for entry in entries:
                self.newest = await write_line(session, entry)

    async def lines(
        self,
        words: str = "",
        who: str = "",
        decisions: Sequence[str] = (),
        since: datetime | None = None,
        until: datetime | None = None,
        before: int | None = None,
        limit: int = 100,
    ) -> tuple[list[Line], int]:
        """Return the newest lines that fit, and how many fit in all."""
        chosen: list[Any] = [
            or_(
                AuditRow.words.icontains(word, autoescape=True),
                AuditRow.rule == word.upper(),
            )
            for word in words.split()[:10]
        ]
        if who:
            chosen.append(AuditRow.who == who)
        if decisions:
            chosen.append(AuditRow.decision.in_(decisions))
        if since:
            chosen.append(AuditRow.at >= to_text(since))
        if until:
            chosen.append(AuditRow.at < to_text(until))
        page = [*chosen, AuditRow.number < before] if before else chosen
        async with self._database.read() as session:
            total = await session.scalar(select(func.count(AuditRow.number)).where(*chosen))
            rows = await session.scalars(
                select(AuditRow).where(*page).order_by(AuditRow.number.desc()).limit(limit)
            )
            return [_line(row) for row in rows], total or 0

    async def rows(self, after: int = 0) -> list[dict[str, Any]]:
        """Return a part of the log with everything that is needed to check it elsewhere."""
        async with self._database.read() as session:
            found = await session.scalars(
                select(AuditRow)
                .where(AuditRow.number > after)
                .order_by(AuditRow.number)
                .limit(AT_ONCE)
            )
            names = ("number", "at", "who", "deed", "decision", "rule", "words", "salt", "mark",
                     "seal")  # fmt: skip
            return [{name: getattr(row, name) for name in names} for row in found]

    async def check(self, known: tuple[int, str] | None = None) -> Check:
        """Go through the whole log. `known` is a line that Lumi has noted in another place."""
        checker = Checker(known)
        after = 0
        while rows := await self.rows(after):
            for row in rows:
                checker.look(row)
            after = rows[-1]["number"]
        return checker.result()

    async def forget_old(self, before: datetime) -> None:
        """Remove old words, operations and alerts, and details that no saved text needs."""
        old = to_text(before)
        async with self._database.write() as session:
            await forget_words(session, AuditRow.at < old)
            await session.execute(
                delete(OperationRow).where(
                    OperationRow.created_at < old, OperationRow.status != "waiting"
                )
            )
            await session.execute(delete(AlertRow).where(AlertRow.created_at < old))
            await session.execute(
                text(
                    "DELETE FROM hidden WHERE scope NOT IN (SELECT id FROM records) "
                    "AND scope NOT IN (SELECT id FROM runs) AND scope NOT IN ("
                    "SELECT c.request_id FROM model_calls c JOIN model_texts t ON t.call_id = c.id)"
                )
            )
        await self._database.forget_deleted()

    # Operations

    async def add(self, operation: Operation, entry: Entry) -> Operation:
        """Save an operation with its line in the log. If it is known, return it as it is."""
        async with self._database.write() as session:
            if known := await session.get(OperationRow, str(operation.id)):
                return _operation(known)
            session.add(OperationRow(**_values(operation)))
            self.newest = await write_line(session, entry)
        return operation

    async def get(self, operation_id: UUID) -> Operation | None:
        async with self._database.read() as session:
            row = await session.get(OperationRow, str(operation_id))
            return _operation(row) if row else None

    async def many(self, ids: Collection[UUID]) -> list[Operation]:
        async with self._database.read() as session:
            rows = await session.scalars(
                select(OperationRow).where(OperationRow.id.in_([str(i) for i in ids]))
            )
            return [_operation(row) for row in rows]

    async def operations(self, statuses: Sequence[Status], limit: int = 200) -> list[Operation]:
        """List operations, the newest first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(OperationRow)
                .where(OperationRow.status.in_(statuses))
                .order_by(OperationRow.created_at.desc(), OperationRow.id)
                .limit(limit)
            )
            return [_operation(row) for row in rows]

    async def of_source(self, source_id: UUID) -> list[Operation]:
        """List what belongs to one reply or run, what was done last first."""
        async with self._database.read() as session:
            rows = await session.scalars(
                select(OperationRow)
                .where(OperationRow.source_id == str(source_id))
                .order_by(OperationRow.decided_at.desc(), OperationRow.created_at.desc())
            )
            return [_operation(row) for row in rows]

    async def granted(self, who: str, rule: str, do: str, since: datetime) -> int:
        """Count how often the user has allowed this kind of thing since a time."""
        async with self._database.read() as session:
            found = await session.scalar(
                select(func.count(OperationRow.id)).where(
                    OperationRow.who == who,
                    OperationRow.rule == rule,
                    OperationRow.status == "done",
                    OperationRow.content["do"].as_string() == do,
                    OperationRow.decided_at >= to_text(since),
                )
            )
        return found or 0

    async def move(
        self,
        operation_id: UUID,
        before: Status,
        after: Status,
        entry: Entry | None = None,
        **changes: Any,
    ) -> bool:
        """Change the state, but only from the expected one. So two clicks never count twice."""
        values = {
            name: to_text(value) if isinstance(value, datetime) else value
            for name, value in changes.items()
        }
        async with self._database.write() as session:
            moved = await session.scalar(
                update(OperationRow)
                .where(OperationRow.id == str(operation_id), OperationRow.status == before)
                .values(status=after, **values)
                .returning(OperationRow.id)
            )
            if moved and entry:
                self.newest = await write_line(session, entry)
            if moved and values.get("record_id"):
                # The lines about a new item were written before it had an id.
                await session.execute(
                    update(AuditRow)
                    .where(AuditRow.record_id == str(operation_id))
                    .values(record_id=values["record_id"])
                )
        return moved is not None

    async def has_orders(self, source_id: UUID) -> bool:
        """Whether something that was read in this chat or run gave orders to the assistant."""
        async with self._database.read() as session:
            found = await session.scalar(
                select(func.count(AuditRow.number)).where(
                    or_(AuditRow.chat_id == str(source_id), AuditRow.record_id == str(source_id)),
                    AuditRow.deed == "orders",
                )
            )
        return bool(found)

    # Hidden details

    async def hidden(self, scope: str) -> list[Hidden]:
        async with self._database.read() as session:
            rows = await session.scalars(
                select(HiddenRow).where(HiddenRow.scope == scope).order_by(text("rowid"))
            )
            return [Hidden(row.label, row.kind, row.value, row.key) for row in rows]

    async def hide(self, scope: str, details: Sequence[Hidden]) -> None:
        rows = [{"scope": scope, **asdict(detail)} for detail in details]
        async with self._database.write() as session:
            await session.execute(insert(HiddenRow).values(rows).on_conflict_do_nothing())

    # Alerts and file access

    async def alert(self, alert: Alert) -> bool:
        """Save an alert. Return whether it is new."""
        values = asdict(alert) | {"created_at": to_text(alert.created_at), "seen_at": None}
        async with self._database.write() as session:
            new = await session.scalar(
                insert(AlertRow).values(**values).on_conflict_do_nothing().returning(AlertRow.id)
            )
            return new is not None

    async def alerts(self, limit: int = 100) -> list[Alert]:
        async with self._database.read() as session:
            rows = await session.scalars(
                select(AlertRow).order_by(AlertRow.created_at.desc()).limit(limit)
            )
            return [
                Alert(row.id, row.kind, row.title, row.detail,
                      datetime.fromisoformat(row.created_at), to_time(row.seen_at))
                for row in rows
            ]  # fmt: skip

    async def seen(self, alert_id: str, at: datetime) -> None:
        async with self._database.write() as session:
            await session.execute(
                update(AlertRow)
                .where(AlertRow.id == alert_id, AlertRow.seen_at.is_(None))
                .values(seen_at=to_text(at))
            )

    async def note_files(self, day: date, who: str, files: int, blocked: int) -> tuple[int, int]:
        """Count files of today. Return the new numbers."""
        async with self._database.write() as session:
            new = insert(AccessRow).values(
                day=day.isoformat(), who=who, files=files, blocked=blocked
            )
            row = (
                await session.execute(
                    new.on_conflict_do_update(
                        index_elements=["day", "who"],
                        set_={
                            "files": AccessRow.files + files,
                            "blocked": AccessRow.blocked + blocked,
                        },
                    ).returning(AccessRow.files, AccessRow.blocked)
                )
            ).one()
            return row.files, row.blocked

    async def access(self, since: date) -> list[tuple[str, str, int, int]]:
        """Say for each day and assistant how many files it read, and how many were blocked."""
        async with self._database.read() as session:
            rows = await session.execute(
                select(AccessRow.day, AccessRow.who, AccessRow.files, AccessRow.blocked)
                .where(AccessRow.day >= since.isoformat())
                .order_by(AccessRow.day.desc(), AccessRow.files.desc())
            )
            return [(row.day, row.who, row.files, row.blocked) for row in rows]

    async def last_change(self) -> datetime | None:
        """When the user changed the rules the last time."""
        async with self._database.read() as session:
            return to_time(
                await session.scalar(select(func.max(AuditRow.at)).where(AuditRow.deed == "rules"))
            )

    async def rule_numbers(self) -> set[int]:
        """The numbers of all rules that the log names, also of rules that are gone."""
        async with self._database.read() as session:
            said = await session.scalars(select(AuditRow.words).where(AuditRow.deed == "rules"))
            return {int(number) for words in said for number in re.findall(r"R(\d+)", words or "")}

    async def most_files(self, before: date, who: str) -> int | None:
        """The most files that it read on any earlier day, or nothing if there was none."""
        async with self._database.read() as session:
            return await session.scalar(
                select(func.max(AccessRow.files)).where(
                    AccessRow.who == who, AccessRow.day < before.isoformat()
                )
            )


class Checker:
    """Checks a log line by line. It also works for an exported log, without a database."""

    def __init__(self, known: tuple[int, str] | None = None) -> None:
        self._known = known
        self._seal, self._count = FIRST_SEAL, 0
        self._removed, self._explained = set[int](), set[int]()
        self._problem: tuple[int | None, str] | None = None

    def look(self, row: dict[str, Any]) -> None:
        number = row["number"]
        if self._problem:
            return
        if number != self._count + 1:
            self._problem = self._count + 1, f"Entry {self._count + 1:,} is missing."
            return
        self._count = number
        words = row["words"]
        is_same = words is None or make_mark(row["salt"] or "", words) == row["mark"]
        names = ("number", "at", "who", "deed", "decision", "rule", "mark")
        self._seal = make_seal(self._seal, [row[name] for name in names])
        if not is_same or self._seal != row["seal"]:
            self._problem = number, f"Entry {number:,} was changed after it was written."
        elif self._known and self._known[0] == number and self._known[1] != self._seal:
            self._problem = number, "The log was written anew. It is not the one that Lumi wrote."
        elif words is None:
            self._removed.add(number)
        if row["deed"] == FORGOT and row["who"] == "lumi":
            self._explained |= _read_ranges(row["rule"])

    def result(self) -> Check:
        if not self._problem and self._known and self._known[0] > self._count:
            missing = self._known[0] - self._count
            self._problem = self._count + 1, f"The last {missing:,} entries are missing."
        if not self._problem and (strange := min(self._removed - self._explained, default=0)):
            why = f"Somebody other than Lumi removed the words of entry {strange:,}."
            self._problem = strange, why
        number, problem = self._problem or (None, "")
        return Check(
            not problem, self._count, problem, number, self._seal, len(self._removed)
        )  # fmt: skip


def check_file(content: Any) -> Check:
    """Check a log that was exported as a file."""
    checker = Checker()
    try:
        for row in content["entries"]:
            checker.look(row)
        return checker.result()
    except KeyError, TypeError, ValueError:
        raise LumiError("This is not a log that Lumi exported.") from None


def _line(row: AuditRow) -> Line:
    words = json.loads(row.words) if row.words else {}
    return Line(
        row.number, datetime.fromisoformat(row.at), row.who, row.deed, row.decision,
        "" if row.deed == FORGOT else row.rule, words.get("what", ""), words.get("place", ""),
        words.get("why", ""), row.words is None, row.seal,
    )  # fmt: skip


def _values(operation: Operation) -> dict[str, Any]:
    values = {item.name: getattr(operation, item.name) for item in fields(Operation)}
    return {
        name: to_text(value)
        if isinstance(value, datetime)
        else str(value)
        if isinstance(value, UUID)
        else value
        for name, value in values.items()
    }


def _operation(row: OperationRow) -> Operation:
    values: dict[str, Any] = {item.name: getattr(row, item.name) for item in fields(Operation)}
    created = to_time(row.created_at)
    assert created
    return Operation(
        **values
        | dict[str, Any](
            {
                "id": UUID(row.id),
                "chat_id": UUID(row.chat_id) if row.chat_id else None,
                "record_id": UUID(row.record_id) if row.record_id else None,
                "created_at": created,
                "expires_at": to_time(row.expires_at),
                "decided_at": to_time(row.decided_at),
            }
        )
    )
