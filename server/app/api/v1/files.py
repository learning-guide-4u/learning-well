"""Routes for the folders that the user allows, and for the files in them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Documents, Files
from app.repositories.folders import AllowedFolder
from app.schemas.files import (
    AllowRequest,
    EntryItem,
    FilePath,
    FolderItem,
    FoldersResponse,
    ListingResponse,
    TextResponse,
    WriteRequest,
)

router = APIRouter(tags=["files"])


@router.get("/folders")
async def list_folders(files: Files) -> FoldersResponse:
    """List the folders that Lumi may use. Everything else is out of reach."""
    found = await files.folders()
    return FoldersResponse(folders=[_folder(folder, is_there) for folder, is_there in found])


@router.post("/folders")
async def allow_folder(body: AllowRequest, files: Files) -> FolderItem:
    """Allow a folder with everything in it, or change what Lumi may do there."""
    return _folder(await files.allow(body.path, body.can_write), is_there=True)


@router.delete("/folders/{folder_id}", status_code=204)
async def remove_folder(folder_id: UUID, files: Files, documents: Documents) -> None:
    """Take a folder off the list. The files in it stay, but Lumi forgets what is in them."""
    await files.remove(folder_id)
    await documents.follow_gate()


@router.get("/files")
async def list_files(path: Annotated[FilePath, Query()], files: Files) -> ListingResponse:
    """List what is in a folder. Outside the allowed folders the answer is always the same."""
    found = await files.list_folder(path)
    return ListingResponse(
        path=found.path,
        root=str(found.folder.path),
        can_write=found.folder.can_write,
        entries=[EntryItem.model_validate(entry) for entry in found.entries],
        is_cut=found.is_cut,
    )


@router.get("/files/text")
async def read_text(path: Annotated[FilePath, Query()], files: Files) -> TextResponse:
    """Read a text file of up to 1 MB."""
    return TextResponse.model_validate(await files.read_text(path))


@router.put("/files/text")
async def write_text(body: WriteRequest, files: Files) -> TextResponse:
    """Save a text file, or make a new one.

    If another program changed it first, nothing is saved, and the answer has status 409.
    """
    return TextResponse.model_validate(
        await files.write_text(body.path, body.text, body.base_version)
    )


def _folder(folder: AllowedFolder, is_there: bool) -> FolderItem:
    return FolderItem(
        id=folder.id,
        path=str(folder.path),
        can_write=folder.can_write,
        added_at=folder.added_at,
        is_there=is_there,
    )
