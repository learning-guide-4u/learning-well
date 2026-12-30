"""The rules for files. Every operation passes the gate in core/boundary.py first.

Lumi can list a folder, and read and write text files. It cannot delete or rename the user's files,
because they have no trash and no history here.
"""

import asyncio
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from app.core.boundary import Boundary, OutsideError, Place, check_new_folder
from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.settings import SettingsStore
from app.repositories.folders import AllowedFolder, FolderStore
from app.repositories.hooks import HookStore
from app.repositories.records import NotFoundError
from app.services.hooks import script_folders
from app.services.safety import Safety

MOST_ENTRIES = 2000
MOST_BYTES = 1_000_000


class FileError(LumiError):
    """The file or folder cannot be used in this way."""


class FileChangedError(LumiError):
    """The file is not as the caller last saw it. Nothing was saved."""


@dataclass(frozen=True)
class FileEntry:
    name: str
    path: str
    kind: Literal["folder", "file", "blocked"]
    """Blocked is a link that leads out of the allowed folders, or a name that is not usable."""
    size: int | None = None
    changed_at: datetime | None = None
    is_hidden: bool = False


@dataclass(frozen=True)
class Listing:
    path: str
    folder: AllowedFolder
    """The allowed folder that this one is in."""
    entries: list[FileEntry]
    is_cut: bool
    """There are more entries than Lumi shows."""


@dataclass(frozen=True)
class TextFile:
    path: str
    text: str
    version: str
    """Changes with the content. Send it back to save, so that no other change is overwritten."""
    can_write: bool


class FileService:
    def __init__(
        self,
        folders: FolderStore,
        hooks: HookStore,
        settings: SettingsStore,
        safety: Safety | None = None,
    ) -> None:
        self._safety = safety
        self._folders = folders
        self._hooks = hooks
        self._settings = settings
        self._saving = Lock()
        self.plugin_folders: Callable[[], list[Path]] = list
        """A plug-in is a program, so what is in its folder can only be read here."""

    def _closed(self) -> list[Path]:
        """Lumi's own folders hold the keys, and the history of everything."""
        settings = self._settings
        return [
            settings.file.parent,
            settings.current.data_folder,
            settings.saved.data_folder,
        ]

    async def folders(self) -> list[tuple[AllowedFolder, bool]]:
        """List the allowed folders, and whether each is there now."""
        folders = await self._folders.all()
        return [(item, await asyncio.to_thread(os.path.isdir, item.path)) for item in folders]

    async def allow(self, path: str, can_write: bool) -> AllowedFolder:
        real = await asyncio.to_thread(check_new_folder, path, self._closed())
        return await self._folders.allow(real, can_write)

    async def remove(self, folder_id: UUID) -> None:
        """Stop using a folder. The files in it stay as they are."""
        await self._folders.remove(folder_id)

    async def gate(self) -> Boundary:
        """Return the gate as it is now, for a part of Lumi that only reads files."""
        folders = await self._folders.all()
        return await asyncio.to_thread(Boundary, [*folders], self._closed())

    async def list_folder(self, path: str) -> Listing:
        return await self._use(path, _list)

    async def read_text(self, path: str) -> TextFile:
        return await self._use(path, _read)

    async def write_text(self, path: str, text: str, base_version: str | None) -> TextFile:
        """Save a text file, or make a new one if there is no `base_version`.

        If the file has changed since that version, nothing is saved. Saving the same text twice
        is fine, for example after an answer got lost.
        """

        def write(boundary: Boundary, place: Place) -> TextFile:
            with self._saving:
                return _write(boundary, place, text, base_version)

        return await self._use(path, write, to_write=True)

    async def _use[T](
        self, path: str, work: Callable[[Boundary, Place], T], to_write: bool = False
    ) -> T:
        """Let the path through the gate, and then do the work without holding up others."""
        folders = await self._folders.all()
        hooks = await self._hooks.all() if to_write else []

        def run() -> T:
            scripts = [*script_folders(hooks), *self.plugin_folders()]
            boundary = Boundary([*folders], self._closed(), scripts)
            place = boundary.check(path, to_write)
            try:
                return work(boundary, place)
            except FileNotFoundError, NotADirectoryError:
                raise NotFoundError("There is no such file or folder.") from None
            except PermissionError:
                raise FileError("Windows does not let Lumi use this, or it is open.") from None
            except OSError:
                raise FileError("This could not be read or saved.") from None

        with recorder.step("use a file", to_write=to_write):
            try:
                return await asyncio.to_thread(run)
            except OutsideError:
                if self._safety:
                    await self._safety.note_files("files", blocked=1, place=path[:300])
                raise


def _list(boundary: Boundary, place: Place) -> Listing:
    if not stat.S_ISDIR(os.stat(place.exact).st_mode):
        raise FileError("This is a file, not a folder.")
    entries: list[FileEntry] = []
    with os.scandir(place.exact) as found:
        for item in found:
            if len(entries) > MOST_ENTRIES:
                break
            if entry := _entry(boundary, place, item):
                entries.append(entry)
    entries.sort(key=lambda entry: (entry.kind != "folder", entry.name.casefold()))
    assert isinstance(place.folder, AllowedFolder)
    is_cut = len(entries) > MOST_ENTRIES
    return Listing(str(place.path), place.folder, entries[:MOST_ENTRIES], is_cut)


def _entry(boundary: Boundary, place: Place, item: os.DirEntry[str]) -> FileEntry | None:
    path = str(place.path / item.name)
    try:
        real = boundary.check(path)
        info = os.stat(real.exact)
    except OutsideError:
        # A link can be shown, because it is in the user's folder. Lumi's own folders are not.
        is_link = item.is_symlink() or item.is_junction()
        return FileEntry(item.name, path, "blocked") if is_link else None
    except OSError:
        return FileEntry(item.name, path, "blocked")  # Such as a link to a file that is gone.
    is_folder = stat.S_ISDIR(info.st_mode)
    hidden = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN
    return FileEntry(
        name=item.name,
        path=path,
        kind="folder" if is_folder else "file",
        size=None if is_folder else info.st_size,
        changed_at=datetime.fromtimestamp(info.st_mtime, UTC),
        is_hidden=bool(hidden) or item.name.startswith("."),
    )


def _read(boundary: Boundary, place: Place) -> TextFile:
    content = _content(boundary, place)
    return TextFile(
        path=str(place.path),
        text=decode(content)[0],
        version=sha256(content).hexdigest(),
        can_write=place.folder.can_write,
    )


def _content(boundary: Boundary, place: Place) -> bytes:
    if stat.S_ISDIR(os.stat(place.exact).st_mode):
        raise FileError("This is a folder, not a file.")
    with open(place.exact, "rb") as file:
        content = file.read(MOST_BYTES + 1)
    if not boundary.still_leads_to(place):
        raise OutsideError
    if len(content) > MOST_BYTES:
        raise FileError("This file is too large. Lumi can show text up to 1 MB.")
    return content


def decode(content: bytes) -> tuple[str, str]:
    """Return the text and its encoding. Refuse a file that is not text."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]  # Older Windows programs write this.
    elif b"\0" in content:
        encodings = []
    else:
        encodings = ["utf-8-sig" if content.startswith(b"\xef\xbb\xbf") else "utf-8", "cp1252"]
    for encoding in encodings:
        try:
            return content.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise FileError("Lumi can only show text files, and this is another kind of file.")


def _write(boundary: Boundary, place: Place, text: str, base_version: str | None) -> TextFile:
    try:
        old = _content(boundary, place)
    except FileNotFoundError:
        old = None
    new = _encode(text, old)
    if len(new) > MOST_BYTES:
        raise FileError("This text is too long. Lumi can save up to 1 MB.")
    if old != new:
        if old is None and base_version:
            raise FileChangedError("This file was moved or deleted. Nothing was saved.")
        if old is not None and base_version is None:
            raise FileChangedError("There is a file with this name already. Nothing was saved.")
        if old is not None and base_version != sha256(old).hexdigest():
            raise FileChangedError("This file was changed by another program. Nothing was saved.")
        _save(boundary, place, new, is_new=old is None)
    return _read(boundary, place)


def _encode(text: str, old: bytes | None) -> bytes:
    """Keep the encoding and the line ends that the file already has."""
    encoding = "utf-8"
    if old is not None:
        before, encoding = decode(old)
        if "\r\n" in before:
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    try:
        return text.encode(encoding)
    except UnicodeEncodeError:
        try:
            return text.encode("utf-8")  # The old encoding does not know these letters.
        except UnicodeEncodeError:
            raise FileError("The text holds a broken character. Nothing was saved.") from None


def _save(boundary: Boundary, place: Place, content: bytes, is_new: bool) -> None:
    """Write next to the file first, so that a crash never leaves half a file."""
    folder = os.path.dirname(place.exact)
    temporary = os.path.join(folder, f".lumi-{uuid4().hex}.tmp")
    try:
        with open(temporary, "xb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if not boundary.still_leads_to(place):
            raise OutsideError
        if is_new and os.path.lexists(place.exact):
            raise FileChangedError("There is a file with this name already. Nothing was saved.")
        os.replace(temporary, place.exact)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)
