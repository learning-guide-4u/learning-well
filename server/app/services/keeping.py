"""The rules for how long Lumi keeps data. The README explains them to the user.

Nothing the user wrote is removed without a stop in the trash first.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.core.crashes import CrashReports, add_state
from app.core.database import DatabaseError, back_up_daily, remove_old_backups
from app.core.observability import recorder, remove_old_activity
from app.core.settings import Settings, SettingsStore
from app.repositories.records import DatedRecord, RecordStore
from app.repositories.safety import SafetyStore
from app.repositories.usage import UsageStore

EVERY_SECONDS = 24 * 60 * 60
SEND_EVERY_SECONDS = 60
# Quick saves are thinned out only after a day, so that nothing recent is lost.
THIN_AFTER = timedelta(days=1)
# How long before the rule for old items applies the user is told about it.
WARN_BEFORE = timedelta(days=30)

logger = logging.getLogger(__name__)


async def keep_tidy(
    store: RecordStore, settings: SettingsStore, usage: UsageStore, safety: SafetyStore
) -> None:
    """Apply the rules when Lumi starts, and then once a day."""
    while True:
        try:
            folder = settings.current.data_folder
            await asyncio.to_thread(back_up_daily, folder)
            add_state(folder, damage="")
        except DatabaseError as error:
            add_state(settings.current.data_folder, damage="yes")
            logger.error("%s Stop Lumi, and run: python -m app repair", error)
        except OSError:
            logger.exception("The daily copy could not be made. Lumi tries again tomorrow")
        try:
            await apply_rules(store, settings, datetime.now(UTC), usage, safety)
        except Exception:
            # Tidying up can wait. The user's work goes on.
            logger.exception("The rules for old data could not be applied. Lumi tries again later")
        await asyncio.sleep(EVERY_SECONDS)


async def send_reports(reports: CrashReports, settings: SettingsStore) -> None:
    """Send crash reports, but only if the user has said yes and there is an address."""
    while True:
        values = settings.current
        if not values.share_crash_reports:
            reports.waiting.clear()  # Saying yes later must not send what happened before.
        elif values.crash_report_address and reports.waiting:
            try:
                count = await asyncio.to_thread(reports.send, values.crash_report_address)
                logger.info("Sent %d crash reports, as the settings allow", count)
            except (OSError, ValueError) as error:
                logger.warning("The crash reports could not be sent (%s)", type(error).__name__)
        await asyncio.sleep(SEND_EVERY_SECONDS)


async def expiring_soon(store: RecordStore, settings: Settings, now: datetime) -> list[DatedRecord]:
    """List the old items that go to the trash within the next 30 days."""
    return await store.old_items(now - timedelta(days=settings.old_item_days) + WARN_BEFORE)


async def apply_rules(
    store: RecordStore,
    settings: SettingsStore,
    now: datetime,
    usage: UsageStore | None = None,
    safety: SafetyStore | None = None,
) -> None:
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
        if usage:
            run.add(removed_call_texts=await usage.remove_old_texts(activity))
        if safety:
            await safety.forget_old(activity)
        run.add(removed_activity_days=remove_old_activity(values.data_folder, activity))
