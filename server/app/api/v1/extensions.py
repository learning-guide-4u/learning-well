"""Routes for what the user adds to Lumi: own assistants, plug-ins, tool servers, corrections.

Own assistants are saved and changed through /records, like a note.
"""

import subprocess
from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import Entry, Extended, Protection, Records
from app.core.errors import LumiError
from app.repositories.workflows import ToolSet
from app.schemas.extensions import (
    CorrectionItem,
    ExtensionsResponse,
    OutsideRequest,
    OutsideResponse,
    PluginRequest,
    RouteItem,
    RouteRequest,
    RouteResponse,
    ServerRequest,
    ToolChange,
    ToolItem,
    ToolSetItem,
)
from app.services.extensions import Extensions
from app.services.outside import answer, refusal

router = APIRouter(tags=["extensions"])


@router.get("/extensions")
async def list_extensions(extensions: Extended) -> ExtensionsResponse:
    """List the user's own assistants, the plug-ins and tool servers, and what was corrected."""
    await extensions.refresh()
    return ExtensionsResponse(
        names=extensions.assistants(),
        assistants=[*extensions.own.values()],
        tools=[_tools(item, extensions) for item in extensions.sets],
        corrections=[
            CorrectionItem(**vars(item)) for item in await extensions.store.corrections(100)
        ],
    )


@router.post("/plugins", status_code=201)
async def add_plugin(body: PluginRequest, extensions: Extended) -> ToolSetItem:
    """Add the plug-in in a folder. The folder must be allowed on the Files screen."""
    await extensions.refresh()
    return _tools(await extensions.add_plugin(body.folder), extensions)


@router.post("/tool-servers", status_code=201)
async def add_server(body: ServerRequest, extensions: Extended) -> ToolSetItem:
    """Start a tool server that speaks MCP, and keep the list of its tools."""
    await extensions.refresh()
    return _tools(await extensions.add_server(body.title, body.command), extensions)


@router.patch("/tools/{tools_id}")
async def change_tools(tools_id: str, body: ToolChange, extensions: Extended) -> ToolSetItem:
    """Switch a plug-in or server on or off, or say whether it has to ask."""
    return _tools(await extensions.change(tools_id, body.is_on, body.mode), extensions)


@router.post("/tools/{tools_id}/look")
async def look_again(tools_id: str, extensions: Extended) -> ToolSetItem:
    """Take over what has changed in a plug-in or server, and switch it on again."""
    return _tools(await extensions.look_again(tools_id), extensions)


@router.delete("/tools/{tools_id}", status_code=204)
async def remove_tools(tools_id: str, extensions: Extended) -> None:
    """Forget a plug-in or server. Its files stay as they are."""
    await extensions.remove(tools_id)


@router.post("/routes/test")
async def test_route(body: RouteRequest, entry: Entry) -> RouteResponse:
    """Say who would get this message, without sending it."""
    choice = await entry.choose(body.text)
    routes = [RouteItem(assistant=r.assistant, part=r.part, why=r.why) for r in choice.routes]
    return RouteResponse(routes=routes, missing=choice.missing)


@router.post("/outside/{name}")
async def answer_program(
    name: str, body: OutsideRequest, records: Records, safety: Protection
) -> OutsideResponse:
    """Answer another program of the user, which came through `python -m app mcp`."""
    try:
        return OutsideResponse(text=await answer(name, body.values, records, safety))
    except LumiError as error:
        return OutsideResponse(text=refusal(error), is_wrong=True)


@router.delete("/corrections/{correction_id}", status_code=204)
async def forget_correction(correction_id: UUID, entry: Entry) -> None:
    await entry.store.remove_correction(correction_id)


def _tools(item: ToolSet, extensions: Extensions) -> ToolSetItem:
    standing, why = extensions.standing(item)
    source = item.source
    return ToolSetItem(
        id=item.id,
        kind=item.kind,
        title=item.title,
        about=item.about,
        where=source.get("folder") or subprocess.list2cmdline(source["command"]),
        mode=item.mode,
        is_on=item.is_on,
        standing=standing,  # type: ignore[arg-type]
        why=why,
        tools=[
            ToolItem(
                name=tool["name"],
                about=tool["about"],
                is_reading=tool["is_reading"],
                fields={
                    name: str(field.get("description", "") if isinstance(field, dict) else "")
                    for name, field in tool["form"]["properties"].items()
                },
                needed=tool["form"]["required"],
            )
            for tool in item.tools
        ],
        had_orders=any(tool.get("had_orders") for tool in item.tools),
        needs_look=bool(item.problem),
    )
