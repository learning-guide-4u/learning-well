"""The one gate for every file: is this path inside a folder that the user has allowed?

A path is first followed to the real place on the disk, and only then compared. This covers "..",
links, short names such as PROGRA~1 and other spellings. Everything outside gets the same answer,
whether it exists or not, because even the name of a file can be private.

Later milestones must use this gate too, for anything that reads or writes files.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.core.errors import LumiError

# With this in front, Windows takes a path exactly as it is, also if it is very long.
_EXACT = "\\\\?\\" if os.name == "nt" else ""


class OutsideError(LumiError):
    """The path is outside the allowed folders. The message never says if it exists."""

    def __init__(self) -> None:
        super().__init__("This is outside the folders that you allowed. Nothing was opened.")


class PathError(LumiError):
    """The path cannot be used, no matter which folders are allowed."""


class ReadOnlyError(LumiError):
    def __init__(self) -> None:
        super().__init__("Lumi may only read in this folder. Nothing was changed.")


@dataclass(frozen=True)
class Folder:
    """A folder that the user has allowed, with everything in it."""

    id: UUID
    path: Path
    can_write: bool


@dataclass(frozen=True)
class Place:
    """A path that has passed the gate."""

    path: Path
    """The real place, for showing it."""
    folder: Folder

    @property
    def exact(self) -> str:
        """The path to give to the system. It also works for very long paths."""
        return f"{_EXACT}{self.path}"


class Boundary:
    def __init__(
        self, folders: list[Folder], closed: list[Path], only_read: list[Path] | None = None
    ) -> None:
        # Of two folders inside each other, the inner one decides.
        self._folders = sorted(folders, key=lambda item: len(item.path.parts), reverse=True)
        self._closed = [real_path(str(path)) for path in closed]
        self._only_read = [real_path(str(path)) for path in only_read or []]

    def check(self, path: str, to_write: bool = False) -> Place:
        """Return the real place of the path, or refuse it."""
        try:
            real = real_path(path)
        except PathError:
            raise OutsideError from None  # The same answer, so that nobody learns more.
        if any(real.is_relative_to(closed) for closed in self._closed):
            raise OutsideError
        for folder in self._folders:
            if real.is_relative_to(folder.path):
                is_kept = any(real.is_relative_to(kept) for kept in self._only_read)
                if to_write and (is_kept or not folder.can_write):
                    raise ReadOnlyError
                return Place(real, folder)
        raise OutsideError

    def still_leads_to(self, place: Place) -> bool:
        """Whether the path still is the same place. Somebody could have put a link there."""
        return real_path(str(place.path)) == place.path


def real_path(text: str) -> Path:
    """Follow the path to its real place. The last parts do not have to exist."""
    text = text.strip().strip('"')  # Windows adds quotes when the user copies a path.
    if not os.path.isabs(text) or "\0" in text:
        raise PathError("Enter a full path, such as D:\\Work\\Alpha.")
    # Before anything is opened: these reach devices, or another computer.
    if os.name == "nt" and text[:2].replace("/", "\\") == "\\\\":
        raise PathError("Choose a folder on this computer, not on the network.")
    text = os.path.normpath(text)
    # Such as NUL, or "file.txt:hidden". Windows also ignores a dot or space at the end of a name.
    if os.name == "nt" and os.path.isreserved(text):
        raise PathError("Windows cannot use this name.")
    try:
        real = os.path.realpath(f"{_EXACT}{text}").removeprefix(_EXACT)
    except OSError, ValueError:
        raise PathError("This path cannot be used.") from None
    if os.name == "nt" and real[1:3] != ":\\":  # A drive letter that stands for a network folder.
        raise PathError("Choose a folder on this computer, not on the network.")
    return Path(real)


def check_new_folder(text: str, closed: list[Path]) -> Path:
    """Return the real path of a folder that the user wants to allow, or say why it is refused."""
    real = real_path(text)
    if not os.path.isdir(f"{_EXACT}{real}"):
        raise PathError("There is no such folder.")
    if any(real.is_relative_to(real_path(str(path))) for path in closed):
        raise PathError("Lumi keeps its keys and its data there, so this folder stays closed.")
    if Path(os.path.realpath(Path.home())).is_relative_to(real):
        raise PathError("This holds your whole user folder, with saved passwords. Choose less.")
    if real == Path(real.anchor):
        raise PathError("Choose a folder, not a whole drive.")
    return real
