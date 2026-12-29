"""Routes for chats. A message is sent with one request, and its reply is read with another.

So a reply that is under way can be read again from any place, after the connection was lost.
"""

import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.api.dependencies import Chat, Records
from app.api.v1.work import LINES
from app.core.records import Conversation, Message
from app.repositories.records import NotFoundError
from app.schemas.work import (
    ChatItem,
    ChatsResponse,
    ContinueRequest,
    MessagesResponse,
    SendRequest,
    SendResponse,
)

router = APIRouter(tags=["chat"])


@router.get("/chats")
async def list_chats(
    records: Records,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> ChatsResponse:
    """List the chats, the one that was used last first. Delete one through /records."""
    found, total = await records.conversations(offset, limit)
    chats = [
        ChatItem(id=chat.record.id, title=chat.record.title, used_at=chat.time)
        for chat in found
        if isinstance(chat.record, Conversation)
    ]
    return ChatsResponse(chats=chats, total=total)


@router.post("/chats/messages")
async def send_message(body: SendRequest, chat: Chat) -> SendResponse:
    """Send a message. The reply starts at once. Read it at /replies/{id}."""
    message, reply = await chat.send(body.text, body.chat_id, body.save_id)
    return SendResponse(message=message, reply=reply)


@router.get("/chats/{chat_id}/messages")
async def list_messages(
    chat_id: UUID,
    records: Records,
    chat: Chat,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessagesResponse:
    """List the newest messages of a chat, or those before a message."""
    found = await records.get(chat_id)
    if not isinstance(found, Conversation):
        raise NotFoundError("This chat does not exist.")
    messages = await records.messages(chat_id, limit + 1, before)
    shown = messages[-limit:]
    writing = next((message.id for message in shown if chat.is_live(message.id)), None)
    return MessagesResponse(
        title=found.title, messages=shown, has_more=len(messages) > limit, writing=writing
    )


@router.get("/replies/{reply_id}")
async def read_reply(
    reply_id: UUID,
    records: Records,
    chat: Chat,
    start: Annotated[int, Query(ge=0, le=2**31)] = 0,
) -> StreamingResponse:
    """Read a reply while it is written, one line of JSON for each piece.

    `text` is the new piece. `at` is the length of the whole text with it: send it as `start` to
    go on from there. The last line has `end`: complete, stopped or incomplete. If the lines end
    without it, the connection was lost.
    """
    if not isinstance(await records.get(reply_id), Message):
        raise NotFoundError("This reply does not exist.")

    async def lines() -> AsyncIterator[bytes]:
        async for at, text, end in chat.read(reply_id, start):
            yield json.dumps({"at": at, "text": text, "end": end}).encode() + b"\n"

    return StreamingResponse(lines(), media_type=LINES)


@router.post("/replies/{reply_id}/stop")
async def stop_reply(reply_id: UUID, chat: Chat, records: Records) -> Message:
    """End a reply. The text so far stays, and is marked as stopped."""
    if not isinstance(await records.get(reply_id), Message):
        raise NotFoundError("This reply does not exist.")
    return await chat.stop(reply_id)


@router.post("/replies/{reply_id}/continue")
async def continue_reply(reply_id: UUID, body: ContinueRequest, chat: Chat) -> Message:
    """Finish the last reply of a chat after it was stopped or cut off."""
    return await chat.go_on(reply_id, body.from_start)
