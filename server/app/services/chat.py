"""Writes the replies in a chat, bit by bit.

Each reply is written by a task of its own. A request only reads along, so a lost connection loses
nothing: the reader comes back and says how much it has already. If nobody reads for a while, the
window was closed, and the reply ends.
"""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Literal, Protocol
from uuid import UUID, uuid5, uuid7

from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import Conversation, Message, Note, Role, Task
from app.repositories.records import NotFoundError, Query, RecordStore, Sort

CHAT_IDS = UUID("b0a5a9b6-2f55-4f0e-8a55-5f1d8d9c6e21")
WAIT_FOR_READER_SECONDS = 10.0
SAVE_EVERY_SECONDS = 5.0
LONGEST_SILENCE_SECONDS = 60.0

logger = logging.getLogger(__name__)

type End = Literal["complete", "stopped", "incomplete"]


class ReplySource(Protocol):
    """Where the words of a reply come from. M5 adds one that asks a language model."""

    def write(self, messages: list[Message], so_far: str) -> AsyncIterator[str]:
        """Yield the reply to the last message. `so_far` is there already and must go on."""


class LocalHelper:
    """Answers without a language model: it lists the user's own notes and tasks that fit."""

    PAUSE_SECONDS = 0.03

    def __init__(self, records: RecordStore) -> None:
        self._records = records

    async def write(self, messages: list[Message], so_far: str) -> AsyncIterator[str]:
        text = await self._text(messages[-1].text)
        # If the notes have changed since then, the rest starts with a new paragraph.
        rest = text[len(so_far) :] if text.startswith(so_far) else f"\n\n{text}"
        for piece in re.findall(r"\s*\S+|\s+$", rest):
            yield piece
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

    def __init__(self, message: Message, text: str) -> None:
        self.message = message
        self.text = text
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
    def __init__(self, records: RecordStore, source: ReplySource) -> None:
        self._records = records
        self.source = source
        self._live: dict[UUID, _Reply] = {}

    def is_live(self, reply_id: UUID) -> bool:
        return reply_id in self._live

    async def send(
        self, text: str, conversation_id: UUID | None, save_id: UUID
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
            created_at=now + timedelta(microseconds=1),
        )
        said_now = await self._records.create(said, Role.USER, str(save_id))
        reply_now = await self._records.create(reply, Role.ASSISTANT, f"{save_id} reply")
        assert isinstance(said_now, Message) and isinstance(reply_now, Message)
        current = await self._records.get(reply.id)
        assert isinstance(current, Message)
        if current.version == 1 and not self.is_live(reply.id):
            self._start(current, "")
        return said_now, current

    async def go_on(self, reply_id: UUID, from_start: bool) -> Message:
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
            self._start(reply, "" if from_start else reply.text)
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

    async def read(self, reply_id: UUID, start: int) -> AsyncIterator[tuple[int, str, End | None]]:
        """Yield each new piece, the length of the whole text with it, and at last how it ended.

        `start` is how much the reader has already. Only Lumi counts, because a browser counts an
        emoji as two characters.
        """
        live = self._live.get(reply_id)
        if live is None:
            saved = await self._records.get(reply_id)
            if not isinstance(saved, Message):
                raise NotFoundError("This reply does not exist.")
            yield len(saved.text), saved.text[start:], saved.state
            return
        live.readers += 1
        try:
            while True:
                news, end, text = live.news, live.end, live.text
                yield len(text), text[start:], end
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

    def _start(self, message: Message, text: str) -> None:
        live = _Reply(message, text)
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
            except Exception:
                logger.exception("A reply could not be finished")
            run.add(characters=len(live.text), result=end)
            try:
                await self._save(live, end)
            except LumiError:
                end = "incomplete"  # The chat was removed meanwhile.
            live.end = end

    async def _follow_source(self, live: _Reply) -> bool:
        """Collect the pieces. Return False if nobody reads them any more."""
        messages = await self._records.messages(live.message.conversation_id, 50)
        before = [message for message in messages if message.id != live.message.id]
        pieces = self.source.write(before, live.text)
        saved_at = monotonic()
        while True:
            try:
                async with asyncio.timeout(LONGEST_SILENCE_SECONDS):
                    piece = await anext(pieces)
            except StopAsyncIteration:
                return True
            live.text += piece
            live.tell()
            if live.is_alone:
                return False
            if monotonic() - saved_at > SAVE_EVERY_SECONDS:
                await self._save(live, "incomplete")
                saved_at = monotonic()

    async def _save(self, live: _Reply, state: End) -> None:
        saved = await self._records.update(
            live.message.id,
            live.message.version,
            {"text": live.text, "state": state},
            Role.ASSISTANT,
            str(uuid7()),
        )
        assert isinstance(saved, Message)
        live.message = saved
