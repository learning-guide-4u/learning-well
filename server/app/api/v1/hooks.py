"""Routes that show the scripts and what they were told.

There is no route to add a script. That is only possible on the command line, so that nobody can
use the API to start a program.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import Hooks
from app.schemas.hooks import HookItem, HookMessageItem, HookMessagesResponse, HooksResponse

router = APIRouter(tags=["hooks"])


@router.get("/hooks")
async def list_hooks(hooks: Hooks) -> HooksResponse:
    """List the scripts that hear about changes."""
    return HooksResponse(hooks=[HookItem.model_validate(hook) for hook in await hooks.all()])


@router.get("/hooks/messages")
async def list_messages(
    hooks: Hooks,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> HookMessagesResponse:
    """List what each script was told, newest first."""
    messages, total = await hooks.messages(offset, limit)
    items = [HookMessageItem.model_validate(message) for message in messages]
    return HookMessagesResponse(messages=items, total=total)
