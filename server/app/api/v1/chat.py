"""Routes for chats. A message is sent with one request, and its reply is read with another.

So a reply that is under way can be read again from any place, after the connection was lost.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.api.dependencies import Chat, Entry, Models, Records, Remembered
from app.api.v1.work import LINES
from app.core.records import Conversation, Message
from app.repositories.records import NotFoundError
from app.repositories.usage import ModelCall
from app.schemas.work import (
    ChatChange,
    ChatItem,
    ChatsResponse,
    ContinueRequest,
    CorrectRequest,
    MessagesResponse,
    ReplyCost,
    SendRequest,
    SendResponse,
)
from app.services.gateway import as_dollars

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
    message, reply = await chat.send(
        body.text, body.chat_id, body.save_id, body.assistant, body.zone
    )
    return SendResponse(message=message, reply=reply)


@router.get("/chats/{chat_id}/messages")
async def list_messages(
    chat_id: UUID,
    records: Records,
    chat: Chat,
    models: Models,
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
    calls = await models.usage.for_replies([message.id for message in shown])
    return MessagesResponse(
        title=found.title,
        messages=shown,
        has_more=len(messages) > limit,
        learning_paused=found.learning_paused,
        writing=writing,
        costs={reply_id: _add_up(made) for reply_id, made in calls.items()},
    )


@router.patch("/chats/{chat_id}", status_code=204)
async def change_chat(chat_id: UUID, body: ChatChange, memories: Remembered) -> None:
    """Choose whether Lumi may learn facts about the user from this chat."""
    await memories.pause(chat_id, body.learning_paused)


def _add_up(calls: list[ModelCall]) -> ReplyCost:
    answers = [call for call in calls if call.purpose == "reply"] or calls
    good = [call for call in answers if call.result == "ok"]
    return ReplyCost(
        model=(good or answers)[-1].model,
        tokens=sum(call.input_tokens + call.output_tokens for call in calls),
        usd=as_dollars(sum(call.cost for call in calls)),
        tries=len(calls),
        failed_tries=sum(call.result not in ("ok", "stopped") for call in calls),
    )


@router.get("/replies/{reply_id}")
async def read_reply(
    reply_id: UUID,
    records: Records,
    chat: Chat,
    start: Annotated[int, Query(ge=0, le=2**31)] = 0,
    round: Annotated[int, Query(ge=0, le=2**31)] = 0,
) -> StreamingResponse:
    """Read a reply while it is written, one line of JSON for each piece.

    `text` is the new piece. `at` is the length of the whole text with it: send it as `start` to
    go on from there, together with the `round`. If a model fails in the middle and another one
    takes over, the round goes up and `text` is the whole text. The last line has `end`: complete,
    stopped or incomplete. If the lines end without it, the connection was lost.
    """
    if not isinstance(await records.get(reply_id), Message):
        raise NotFoundError("This reply does not exist.")

    async def lines() -> AsyncIterator[bytes]:
        async for line in chat.read(reply_id, start, round):
            values = asdict(line)
            for name in ("actions", "routes"):
                values[name] = [item.model_dump(mode="json") for item in getattr(line, name)]
            yield json.dumps(values).encode() + b"\n"

    return StreamingResponse(lines(), media_type=LINES)


@router.post("/replies/{reply_id}/stop")
async def stop_reply(reply_id: UUID, chat: Chat, records: Records) -> Message:
    """End a reply. The text so far stays, and is marked as stopped."""
    if not isinstance(await records.get(reply_id), Message):
        raise NotFoundError("This reply does not exist.")
    return await chat.stop(reply_id)


@router.post("/replies/{reply_id}/correct")
async def correct_choice(
    reply_id: UUID, body: CorrectRequest, entry: Entry, chat: Chat
) -> SendResponse:
    """Send the same message to another assistant. Lumi remembers this for the next time."""
    question, reply = await entry.correct(reply_id, body.assistant)
    message, new = await chat.send(
        question.text, reply.conversation_id, body.save_id, body.assistant, body.zone
    )
    return SendResponse(message=message, reply=new)


@router.post("/replies/{reply_id}/continue")
async def continue_reply(reply_id: UUID, body: ContinueRequest, chat: Chat) -> Message:
    """Finish the last reply of a chat after it was stopped or cut off."""
    return await chat.go_on(reply_id, body.from_start, body.zone)
