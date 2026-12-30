"""Writes the replies in a chat, bit by bit.

Each reply is written by a task of its own. A request only reads along, so a lost connection loses
nothing: the reader comes back and says how much it has already. If nobody reads for a while, the
window was closed, and the reply ends.
"""

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from time import monotonic
from typing import Literal, Protocol
from uuid import UUID, uuid5, uuid7

from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import (
    AUTO,
    Action,
    Assistant,
    Conversation,
    Message,
    Note,
    Role,
    Route,
    Task,
)
from app.core.settings import SettingsStore
from app.repositories.records import NotFoundError, Query, RecordStore, Sort

CHAT_IDS = UUID("b0a5a9b6-2f55-4f0e-8a55-5f1d8d9c6e21")
WAIT_FOR_READER_SECONDS = 10.0
SAVE_EVERY_SECONDS = 5.0

logger = logging.getLogger(__name__)

type End = Literal["complete", "stopped", "incomplete"]


@dataclass(frozen=True)
class Turn:
    """What a reply is made for."""

    question: str
    reply: Message
    assistant: Assistant
    zone: str
    memory_tokens: int
    so_far: str = ""
    """What is there already, if the reply goes on after a break."""
    actions: tuple[Action, ...] = ()
    act: Callable[[Action], None] = lambda _: None
    """Tells the chat at once what was done, so that it is known even if the reply is stopped."""
    choose: Callable[[tuple[Route, ...]], None] = lambda _: None
    """Tells the chat which assistants Lumi has chosen."""
    part: str = ""
    """If several assistants share a message: what this one should do, and what others said."""


@dataclass(frozen=True)
class Update:
    """Something new in a reply. Most of the time that is a few more words."""

    text: str = ""
    cut_to: int | None = None
    """Only so many characters of the text still count. The rest was from a model that failed."""
    note: str = ""
    """What is going on, such as that another model is asked. It is shown until words arrive."""


@dataclass(frozen=True)
class Line:
    """What a reader gets. `at` is the length of the whole text with this piece."""

    at: int
    text: str
    end: End | None
    round: int
    """It goes up when the text starts again. A reader then forgets what it has."""
    actions: list[Action] = field(default_factory=list)
    note: str = ""
    problem: str = ""
    routes: list[Route] = field(default_factory=list)


class ReplySource(Protocol):
    """Where the words of a reply come from."""

    def write(self, turn: Turn) -> AsyncIterator[Update]:
        """Yield the reply bit by bit. A LumiError ends it, and its message is shown."""


class LocalHelper:
    """Answers without a language model: it lists the user's own notes and tasks that fit."""

    PAUSE_SECONDS = 0.03

    def __init__(self, records: RecordStore) -> None:
        self._records = records

    async def write(self, turn: Turn) -> AsyncIterator[Update]:
        text = await self._text(turn.question)
        # If the notes have changed since then, the rest starts with a new paragraph.
        rest = text[len(turn.so_far) :] if text.startswith(turn.so_far) else f"\n\n{text}"
        for piece in re.findall(r"\s*\S+|\s+$", rest):
            yield Update(piece)
            await asyncio.sleep(self.PAUSE_SECONDS)

    async def _text(self, question: str) -> str:
        found: dict[UUID, str] = {}
        words = sorted({word for word in question.split() if len(word) > 3}, key=len)[-5:]
        for word in words:
            query = Query(words=word[:100], kinds=("note", "task"), sort=Sort.BEST, limit=4)
            for item in (await self._records.find(query)).items:
                record = item.record
                if not isinstance(record, Note | Task) or record.id in found:
                    continue
                text = record.text if isinstance(record, Note) else record.notes
                extract = " ".join(text.split())[:300]
                name = record.title or "Untitled"
                found[record.id] = f"{type(record).__name__}: {name}\n{extract}".strip()
        start = (
            "I cannot think for myself yet, because no language model is connected. "
            "What I can do is look through your own notes and tasks."
        )
        if not found:
            return f"{start}\n\nI found nothing that fits your message. Try other words."
        listed = "\n\n".join([*found.values()][:8])
        return f"{start}\n\nThis fits your message:\n\n{listed}\n\nThat is all I found."


class _Reply:
    """A reply that is being written now."""

    def __init__(self, message: Message, text: str, zone: str) -> None:
        self.message = message
        self.text = text
        self.zone = zone
        self.actions = message.actions
        self.routes = message.routes
        self.round = 0
        self.note = ""
        self.problem = ""
        self.end: End | None = None
        self.is_stopped = False
        self.readers = 0
        self.read_at = monotonic()
        self.news = asyncio.Event()
        self.task: asyncio.Task[None] | None = None

    def tell(self) -> None:
        """Wake everybody who waits, and let them wait for the next news with a new event."""
        self.news.set()
        self.news = asyncio.Event()

    @property
    def is_alone(self) -> bool:
        return not self.readers and monotonic() - self.read_at > WAIT_FOR_READER_SECONDS


class ChatService:
    def __init__(self, records: RecordStore, settings: SettingsStore, source: ReplySource) -> None:
        self._records = records
        self._settings = settings
        self.source = source
        self._live: dict[UUID, _Reply] = {}

    def is_live(self, reply_id: UUID) -> bool:
        return reply_id in self._live

    async def send(
        self,
        text: str,
        conversation_id: UUID | None,
        save_id: UUID,
        assistant: Assistant = AUTO,
        zone: str = "UTC",
    ) -> tuple[Message, Message]:
        """Save what the user wrote, and start the reply. Repeating it changes nothing."""
        now = datetime.now(UTC)
        if conversation_id is None:
            title = " ".join(text.split())
            title = title if len(title) <= 60 else f"{title[:59].rstrip()}…"
            chat = Conversation(id=uuid5(save_id, "chat"), title=title, created_at=now)
            conversation_id = chat.id
            await self._records.create(chat, Role.USER, f"{save_id} chat")
        elif isinstance(await self._records.get(conversation_id), Conversation):
            last = await self._records.messages(conversation_id, 1)
            if last and self.is_live(last[0].id) and last[0].id != uuid5(save_id, "reply"):
                raise LumiError("Wait until the reply is finished, or stop it first.")
        else:
            raise NotFoundError("This chat does not exist.")
        said = Message(
            id=save_id, conversation_id=conversation_id, role=Role.USER, text=text, created_at=now
        )
        reply = Message(
            id=uuid5(save_id, "reply"),
            conversation_id=conversation_id,
            role=Role.ASSISTANT,
            text="",
            state="incomplete",  # Until its last word is saved, also if Lumi crashes.
            assistant=assistant,
            created_at=now + timedelta(microseconds=1),
        )
        said_now = await self._records.create(said, Role.USER, str(save_id))
        reply_now = await self._records.create(reply, Role.ASSISTANT, f"{save_id} reply")
        assert isinstance(said_now, Message) and isinstance(reply_now, Message)
        current = await self._records.get(reply.id)
        assert isinstance(current, Message)
        if current.version == 1 and not self.is_live(reply.id):
            self._start(current, "", zone)
        return said_now, current

    async def go_on(self, reply_id: UUID, from_start: bool, zone: str = "UTC") -> Message:
        """Finish a reply that was cut off, or write it again from the start."""
        reply = await self._records.get(reply_id)
        if not isinstance(reply, Message) or reply.role is not Role.ASSISTANT:
            raise NotFoundError("This reply does not exist.")
        if not self.is_live(reply_id):
            if reply.state == "complete":
                raise LumiError("This reply is finished already.")
            [last] = await self._records.messages(reply.conversation_id, 1)
            if last.id != reply_id:
                raise LumiError("The chat has gone on since. Ask again instead.")
            self._start(reply, "" if from_start else reply.text, zone)
        return reply

    async def stop(self, reply_id: UUID) -> Message:
        """End a reply because the user wants it. The text so far stays."""
        if live := self._live.get(reply_id):
            live.is_stopped = True
            assert live.task
            live.task.cancel()
            await asyncio.wait([live.task])
        reply = await self._records.get(reply_id)
        assert isinstance(reply, Message)
        return reply

    async def read(self, reply_id: UUID, start: int, round: int = 0) -> AsyncIterator[Line]:
        """Yield each new piece, and at last how the reply ended.

        `start` is how much the reader has already, from which round. Only Lumi counts, because a
        browser counts an emoji as two characters.
        """
        live = self._live.get(reply_id)
        if live is None:
            saved = await self._records.get(reply_id)
            if not isinstance(saved, Message):
                raise NotFoundError("This reply does not exist.")
            # Nobody knows any more if the text started again since, so it is sent as a whole.
            yield Line(
                len(saved.text),
                saved.text,
                saved.state,
                round + 1,
                [*saved.actions],
                problem=saved.problem,
                routes=[*saved.routes],
            )
            return
        live.readers += 1
        try:
            while True:
                news, end, text = live.news, live.end, live.text
                if live.round != round:
                    start, round = 0, live.round
                yield Line(
                    len(text), text[start:], end, round, [*live.actions], live.note, live.problem,
                    [*live.routes],
                )  # fmt: skip
                start = max(start, len(text))
                if end:
                    return
                with suppress(TimeoutError):
                    await asyncio.wait_for(news.wait(), WAIT_FOR_READER_SECONDS)
        finally:
            live.readers -= 1
            live.read_at = monotonic()

    def end_all(self) -> list[asyncio.Task[None]]:
        """Lumi stops. The replies are saved as incomplete."""
        tasks = [live.task for live in self._live.values() if live.task]
        for task in tasks:
            task.cancel()
        return tasks

    def _start(self, message: Message, text: str, zone: str) -> None:
        live = _Reply(message, text, zone)
        self._live[message.id] = live
        live.task = asyncio.create_task(self._write(live))
        live.task.add_done_callback(lambda _: self._end(live))

    def _end(self, live: _Reply) -> None:
        del self._live[live.message.id]
        live.end = live.end or "incomplete"
        live.tell()

    async def _write(self, live: _Reply) -> None:
        end: End = "incomplete"
        with recorder.run("write reply", continued=bool(live.text)) as run:
            try:
                if await self._follow_source(live):
                    end = "complete"
            except asyncio.CancelledError:
                end = "stopped" if live.is_stopped else "incomplete"
            except LumiError as error:
                live.problem = str(error)
                logger.warning("A reply could not be finished. %s", error)
            except Exception:
                live.problem = "Something went wrong in Lumi. The log has the details."
                logger.exception("A reply could not be finished")
            run.add(characters=len(live.text), result=end)
            try:
                await self._save(live, end)
            except LumiError:
                end = "incomplete"  # The chat was removed meanwhile.
            live.end = end

    async def _follow_source(self, live: _Reply) -> bool:
        """Collect the pieces. Return False if nobody reads them any more."""
        question, _ = await self._records.messages(live.message.conversation_id, 2)
        turn = Turn(
            question.text,
            live.message,
            live.message.assistant or "personal",
            live.zone,
            self._settings.current.chat_memory_tokens,
            live.text,
            live.actions,
            partial(self._act, live),
            partial(self._choose, live),
        )
        updates = self.source.write(turn)
        next_update = asyncio.ensure_future(anext(updates, None))
        saved_at, saved_actions = monotonic(), len(live.actions)
        try:
            while True:
                # A model can think for a while. Meanwhile the reader may have gone.
                await asyncio.wait([next_update], timeout=1)
                if live.is_alone:
                    return False
                if not next_update.done():
                    continue
                update = next_update.result()
                if update is None:
                    return True
                self._apply(live, update)
                next_update = asyncio.ensure_future(anext(updates, None))
                is_new = len(live.actions) > saved_actions
                if is_new or monotonic() - saved_at > SAVE_EVERY_SECONDS:
                    await self._save(live, "incomplete")
                    saved_at, saved_actions = monotonic(), len(live.actions)
        finally:
            # A step that is changing something now comes to its end before the reply does.
            next_update.cancel()
            with suppress(BaseException):
                await next_update

    @staticmethod
    def _apply(live: _Reply, update: Update) -> None:
        if update.cut_to is not None:
            live.text = live.text[: update.cut_to]
            live.round += 1
        live.text += update.text
        if update.text or update.note:
            live.note = update.note
        live.tell()

    @staticmethod
    def _act(live: _Reply, action: Action) -> None:
        live.actions = (*live.actions, action)
        live.tell()

    @staticmethod
    def _choose(live: _Reply, routes: tuple[Route, ...]) -> None:
        live.routes = routes
        live.tell()

    async def _save(self, live: _Reply, state: End) -> None:
        saved = await self._records.update(
            live.message.id,
            live.message.version,
            {
                "text": live.text,
                "state": state,
                "actions": live.actions,
                "routes": live.routes,
                "problem": live.problem,
            },
            Role.ASSISTANT,
            str(uuid7()),
        )
        assert isinstance(saved, Message)
        live.message = saved
