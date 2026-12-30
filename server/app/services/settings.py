"""Rules for reading and changing settings while Lumi is running."""

import asyncio
import logging
from collections.abc import Mapping
from pathlib import Path

from app.core.data_folder import DataFolderError, open_data_folder
from app.core.observability import recorder
from app.core.settings import (
    LOCKED_SOURCES,
    MODEL_SETTINGS,
    RESTART_SETTINGS,
    RULE_SETTINGS,
    Problem,
    Settings,
    SettingsError,
    SettingsStore,
)
from app.schemas.system import SettingItem, SettingValue

CHECK_FILE_EVERY_SECONDS = 1.0

logger = logging.getLogger(__name__)


def list_settings(store: SettingsStore) -> list[SettingItem]:
    """Describe each setting, with the value that is saved now."""
    values = store.saved.model_dump(mode="json")
    waiting = store.waiting_for_restart
    return [
        SettingItem(
            name=name,
            value=values[name],
            source=store.sources[name],
            applies="after_restart" if name in RESTART_SETTINGS else "now",
            locked=store.sources[name] in LOCKED_SOURCES,
            waiting_for_restart=name in waiting,
        )
        for name in Settings.model_fields
        if name not in RULE_SETTINGS
    ]


def change_settings(store: SettingsStore, changes: Mapping[str, SettingValue]) -> None:
    """Save changes. If one is wrong, none are saved."""

    if wrong := MODEL_SETTINGS & changes.keys():
        problem = "Change this on the Models screen, where the model is tried first."
        raise SettingsError([Problem(name, problem) for name in sorted(wrong)])
    if RULE_SETTINGS & changes.keys():
        problem = "Change the rules on the Rules screen, where each one can be tested."
        raise SettingsError([Problem("rules", problem)])

    def check(new: Settings) -> None:
        # Otherwise Lumi would not start again.
        if new.data_folder != store.saved.data_folder:
            _check_data_folder(new.data_folder)

    store.update(changes, check)
    logger.info("Settings changed: %s", ", ".join(sorted(changes)))


def _check_data_folder(path: Path) -> None:
    try:
        open_data_folder(path)
    except DataFolderError as error:
        raise SettingsError([Problem("data_folder", str(error))]) from error


async def follow_settings_file(store: SettingsStore) -> None:
    """Apply edits to the settings file while Lumi is running."""
    while True:
        await asyncio.sleep(CHECK_FILE_EVERY_SECONDS)
        before = store.problem
        if store.reload_if_changed():
            with recorder.run("settings file", applied=True):
                logger.info("The settings file changed and was applied")
        elif store.problem and store.problem != before:
            with recorder.run("settings file", applied=False):
                logger.warning("The settings file was not applied. %s", store.problem)
