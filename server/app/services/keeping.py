"""The rules for how long Lumi keeps data. The README explains them to the user.

Nothing the user wrote is removed without a stop in the trash first.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.core.database import remove_old_backups
from app.core.observability import recorder, remove_old_activity
from app.core.settings import Settings, SettingsStore
from app.repositories.records import DatedRecord, RecordStore

EVERY_SECONDS = 24 * 60 * 60
# Quick saves are thinned out only after a day, so that nothing recent is lost.
THIN_AFTER = timedelta(days=1)
# How long before the rule for old items applies the user is told about it.
WARN_BEFORE = timedelta(days=30)

logger = logging.getLogger(__name__)


async def keep_tidy(store: RecordStore, settings: SettingsStore) -> None:
    """Apply the rules when Lumi starts, and then once a day."""
    while True:
        try:
            await apply_rules(store, settings, datetime.now(UTC))
        except Exception:
            # Tidying up can wait. The user's work goes on.
            logger.exception("The rules for old data could not be applied. Lumi tries again later")
        await asyncio.sleep(EVERY_SECONDS)


async def expiring_soon(store: RecordStore, settings: Settings, now: datetime) -> list[DatedRecord]:
    """List the old items that go to the trash within the next 30 days."""
    return await store.old_items(now - timedelta(days=settings.old_item_days) + WARN_BEFORE)


async def apply_rules(store: RecordStore, settings: SettingsStore, now: datetime) -> None:
    values = settings.current
    old = now - timedelta(days=values.old_item_days)
    trash = now - timedelta(days=values.trash_days)
    activity = now - timedelta(days=values.activity_days)
    with recorder.run("tidy up") as run:
        # The trash is emptied first, so an old item always spends its full time there.
        run.add(removed_from_trash=await store.empty_trash(trash))
        run.add(moved_to_trash=await store.move_old_to_trash(old, now))
        run.add(removed_versions=await store.remove_old_versions(old, now - THIN_AFTER))
        run.add(removed_backups=remove_old_backups(values.data_folder, trash))
        run.add(removed_activity_days=remove_old_activity(values.data_folder, activity))
