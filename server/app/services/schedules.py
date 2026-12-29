"""Works out when reminders and the briefing are due, and what happens to times that were missed.

A time counts as missed if Lumi was off, or the laptop asleep, more than a minute after it.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.observability import recorder
from app.core.records import Event, Moment, Priority, Reminder, Task, TaskStatus
from app.core.repeats import exact_times, occurrences
from app.repositories.records import Query, RecordStore, Sort
from app.repositories.work import Job, Plan, WorkStore
from app.services.calendar import read_calendar

GRACE = timedelta(minutes=1)
# After a long time off, at most this many missed times ring one by one. Older ones are dropped.
MOST_LATE = 10
NOON = time(12)
# A new reminder is looked for in steps, because most repeat soon and few only after years.
LOOK_AHEAD = tuple(timedelta(days=days) for days in (2, 40, 400, 4000, 40000))


async def plan_due(store: WorkStore, now: datetime) -> bool:
    """Make the jobs that are due, and work out the next times. Return True if there are jobs."""
    has_jobs = False
    for reminder, is_deleted, old in await store.to_plan(now):
        plan, jobs = make_plan(reminder, is_deleted, old, now)
        await store.save_plan(plan, jobs)
        has_jobs = has_jobs or bool(jobs)
        if missed := [job for job in jobs if job.missed]:
            with recorder.run(
                "missed work", reminder=str(reminder.id), rule=reminder.missed
            ) as run:
                run.add(**{job.missed: job.times for job in missed})
    return has_jobs


def make_plan(
    reminder: Reminder, is_deleted: bool, old: Plan | None, now: datetime
) -> tuple[Plan, list[Job]]:
    """Return the next time of a reminder, and the jobs for the times that have come."""
    zone = old.zone if old and reminder.what == "briefing" else reminder.start.zone
    rule = f"{reminder.start.model_dump_json()} {reminder.repeat} {reminder.is_on}"
    last_day = old.last_day if old else None
    plan = Plan(reminder.id, reminder.version, rule, zone, None, last_day)
    if is_deleted:
        return replace(plan, version=0), []
    event = _event(reminder, zone)
    if old and old.version == 0:
        next_at = _next(event, now, zone)  # It is back from the trash. The past is over.
    elif old and old.rule == rule:
        next_at = old.next_at
    else:
        # From the moment it was saved, not from now, because Lumi may have been off in between.
        since = reminder.updated_at
        if old and old.version < 0:  # The user has travelled, and this morning still counts.
            midnight = datetime.combine(_day(now, zone), time(), ZoneInfo(zone))
            since = max(since, midnight.astimezone(UTC) - timedelta(seconds=1))
        next_at = _next(event, since, zone)
    if not reminder.is_on:
        return replace(plan, next_at=None), []

    due: list[datetime] = []
    if next_at and next_at <= now:
        first, today = next_at.astimezone(ZoneInfo(zone)), now.astimezone(ZoneInfo(zone))
        times = _times(event, first.date(), today.date() + timedelta(days=1), zone)
        due = [at for at in times if next_at <= at <= now]
        next_at = _next(event, now, zone)
    if reminder.what == "briefing":
        # A trip to the west brings the same morning again, but not a second briefing.
        due = [at for at in due if last_day is None or _day(at, zone) > last_day]
        jobs = _briefings(reminder, due, now, zone)
        if any(job.status != "dropped" for job in jobs):
            last_day = _day(due[-1], zone)
        while next_at and last_day and _day(next_at, zone) <= last_day:
            next_at = _next(event, next_at, zone)
    else:
        jobs = _reminders(reminder, due, now)
    return replace(plan, next_at=next_at, last_day=last_day), jobs


def _reminders(reminder: Reminder, due: list[datetime], now: datetime) -> list[Job]:
    """Apply the rule that the user chose for this reminder."""
    missed = [at for at in due if at < now - GRACE]
    jobs = [_job(reminder, at) for at in due if at >= now - GRACE]
    if not missed:
        return jobs
    if reminder.missed == "merge":
        # What is due right now joins them, so that it rings only once.
        merged = _job(reminder, due[-1])
        merged.missed, merged.times = "merged" if len(due) > 1 else "late", len(due)
        return [merged]
    if reminder.missed == "drop":
        return [*jobs, _dropped(reminder, missed, now)]
    late = [_job(reminder, at) for at in missed[-MOST_LATE:]]
    for job in late:
        job.missed = "late"
    older = missed[:-MOST_LATE]
    return [*late, *jobs, *([_dropped(reminder, older, now)] if older else [])]


def _briefings(reminder: Reminder, due: list[datetime], now: datetime, zone: str) -> list[Job]:
    """An old briefing is of no use. Today's comes late, but a morning one only until noon."""
    if not due:
        return []
    newest, local_now = due[-1], now.astimezone(ZoneInfo(zone))
    planned = newest.astimezone(ZoneInfo(zone))
    is_today = planned.date() == local_now.date()
    in_time = planned.time() >= NOON or local_now.time() < NOON
    jobs = []
    if newest >= now - GRACE or (is_today and in_time):
        job = _job(reminder, newest)
        job.content = {"zone": zone}
        job.missed = "" if newest >= now - GRACE else "late"
        jobs.append(job)
        due = due[:-1]
    return [*jobs, *([_dropped(reminder, due, now)] if due else [])]


def _job(reminder: Reminder, due_at: datetime) -> Job:
    return Job(
        kind=reminder.what,
        title=reminder.title,
        due_at=due_at,
        priority=Priority.HIGH if reminder.what == "reminder" else Priority.MEDIUM,
        reminder_id=reminder.id,
        key=f"{reminder.id} {due_at.isoformat()}",
    )


def _dropped(reminder: Reminder, times: list[datetime], now: datetime) -> Job:
    job = _job(reminder, times[-1])
    job.status, job.missed, job.times, job.finished_at = "dropped", "dropped", len(times), now
    return job


def _event(reminder: Reminder, zone: str) -> Event:
    """A briefing keeps its clock time, but in the zone where the user is now."""
    if zone == reminder.start.zone:
        return reminder.as_event()
    local = reminder.start.at.replace(tzinfo=ZoneInfo(zone))
    return reminder.model_copy(update={"start": Moment(at=local, zone=zone)}).as_event()


def _times(event: Event, first: date, last: date, zone: str) -> list[datetime]:
    found = occurrences(event, first, last, zone)
    return sorted(exact_times(item.start, item.end, zone)[0] for item in found)


def _next(event: Event, after: datetime, zone: str) -> datetime | None:
    """Return the first time after a moment, or None if there is no more."""
    first = after.astimezone(ZoneInfo(zone)).date()
    assert isinstance(event.start, Moment)
    first = max(first, event.start.at.astimezone(ZoneInfo(zone)).date())
    for days in LOOK_AHEAD:
        last = min(first + days, date(2200, 12, 1))
        if later := [at for at in _times(event, first, last, zone) if at > after]:
            return later[0]
        if event.repeat is None:
            break
    return None


def _day(at: datetime, zone: str) -> date:
    return at.astimezone(ZoneInfo(zone)).date()


async def write_briefing(records: RecordStore, now: datetime, zone: str) -> str:
    """Say in a few lines what the day brings. M5 can turn this into a nicer text."""
    today = _day(now, zone)
    lines = []
    for item in await read_calendar(records, today, today, zone):
        start = item.occurrence.start
        clock = f"{item.begins.astimezone(ZoneInfo(zone)):%H:%M}"
        change = item.occurrence.exception
        title = (change.title if change else None) or item.event.title
        hint = " (clashes with another event)" if item.clashes else ""
        lines.append(f"{clock if isinstance(start, Moment) else 'All day'}  {title}{hint}")
    lines = [f"Today's calendar: {_count(lines)}", *lines]

    page = await records.find(
        Query(kinds=("task",), status=TaskStatus.OPEN, sort=Sort.DUE, descending=False, limit=200)
    )
    late, due = [], []
    for found in page.items:
        task = found.record
        if not isinstance(task, Task) or task.due is None:
            continue
        is_exact = isinstance(task.due, Moment)
        day = _day(task.due.at, zone) if isinstance(task.due, Moment) else task.due
        if day < today or (is_exact and isinstance(task.due, Moment) and task.due.at < now):
            late.append(task.title)
        elif day == today:
            due.append(task.title)
    for name, titles in (("Due today", due), ("Late", late)):
        lines += ["", f"{name}: {_count(titles)}", *titles[:20]]
        if len(titles) > 20:
            lines.append(f"and {len(titles) - 20} more")
    return "\n".join(lines)


def _count(items: list[str]) -> str:
    return "nothing" if not items else str(len(items))
