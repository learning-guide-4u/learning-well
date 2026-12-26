"""The folder that holds the user's data."""

import json
from pathlib import Path

from app.core.errors import LumiError

MARKER_NAME = "lumi-data.json"
FORMAT_VERSION = 1


class DataFolderError(LumiError):
    """The data folder cannot be used."""


def create_data_folder(path: Path) -> None:
    """Prepare a new data folder, or accept one that Lumi already uses."""
    marker = path / MARKER_NAME
    if marker.exists():
        open_data_folder(path)
        return
    try:
        path.mkdir(parents=True, exist_ok=True)
        if any(path.iterdir()):
            raise DataFolderError(f"{path} already contains other files. Choose an empty folder.")
        marker.write_text(json.dumps({"format": FORMAT_VERSION}) + "\n", encoding="utf-8")
    except OSError as error:
        raise DataFolderError(f"{path} could not be created ({error.strerror}).") from error


def open_data_folder(path: Path) -> None:
    """Check that the folder is present and belongs to Lumi. Never creates anything."""
    if not path.is_dir():
        raise DataFolderError(
            f"The data folder {path} was not found. If it is on another drive, connect the drive. "
            "If you moved it, change the data_folder setting. "
            "For a new, empty folder, run the setup command."
        )
    try:
        version = json.loads((path / MARKER_NAME).read_text(encoding="utf-8"))["format"]
    except FileNotFoundError as error:
        raise DataFolderError(
            f"{path} is not a Lumi data folder because {MARKER_NAME} is missing."
        ) from error
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DataFolderError(f"{path / MARKER_NAME} could not be read.") from error
    if version != FORMAT_VERSION:
        raise DataFolderError(f"{path} was made by a different version of Lumi. Update Lumi.")
