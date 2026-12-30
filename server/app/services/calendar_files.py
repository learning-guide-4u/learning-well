"""Read calendars that other programs exported as .ics files, and write such files.

The form is described in the public standard RFC 5545. Lumi reads the parts that its own events
have. Anything else is named in the report. A rule is never simplified without telling the user.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from typing import Any
from zoneinfo import ZoneInfo

from app.core.records import (
    WEEKDAYS,
    Event,
    Moment,
    RecordError,
    Repeat,
    is_in_week,
    known_zones,
    local_day,
)

type Entry = dict[str, Any]
type Time = Moment | date

# Outlook writes its own names for time zones. These are the most common ones.
OUTLOOK_ZONES = {
    "India Standard Time": "Asia/Kolkata",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Romance Standard Time": "Europe/Paris",
    "GMT Standard Time": "Europe/London",
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "Arabian Standard Time": "Asia/Dubai",
    "Singapore Standard Time": "Asia/Singapore",
    "China Standard Time": "Asia/Shanghai",
    "Tokyo Standard Time": "Asia/Tokyo",
    "AUS Eastern Standard Time": "Australia/Sydney",
}
# These say nothing that the user could miss.
SILENT = frozenset(
    "UID DTSTAMP DTSTART DTEND DURATION SUMMARY LOCATION DESCRIPTION ATTENDEE RRULE EXDATE "
    "RECURRENCE-ID CREATED LAST-MODIFIED SEQUENCE STATUS TRANSP CLASS PRIORITY".split()
)


@dataclass(frozen=True)
class Line:
    """One line of the file, such as DTSTART;TZID=Asia/Kolkata:20260305T103000."""

    name: str
    settings: dict[str, str]
    value: str


@dataclass
class CalendarFile:
    events: list[Entry] = field(default_factory=list)
    """The values of each event, with the id that it has in the file."""
    left_out: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)


def read_rule(rule: str, start: Time) -> Repeat:
    """Turn a rule such as "FREQ=WEEKLY;BYDAY=MO,FR" into a repeat. Refuse what does not fit."""
    parts = dict(part.upper().split("=", 1) for part in rule.strip().strip(";").split(";"))
    names = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}
    every = names.get(parts.pop("FREQ", ""))
    day = local_day(start)
    interval = int(parts.pop("INTERVAL", "1"))
    values: Entry = {"every": every, "interval": interval, "count": parts.pop("COUNT", None)}
    if end := parts.pop("UNTIL", None):
        values["until"] = _last_day(end, start)
    if parts.get("WKST") == "MO" or every != "week" or interval == 1:
        parts.pop("WKST", None)  # The first day of the week matters only for every second week.

    days = parts.get("BYDAY", "").split(",")
    names_ = [name for text in days if (name := _weekday(text[-2:]))]
    if every == "week" and names_ and all(len(text) == 2 for text in days):
        values["weekdays"] = names_
        del parts["BYDAY"]
    elif every == "day" and interval == 1 and names_ and all(len(text) == 2 for text in days):
        values |= {"every": "week", "weekdays": names_}
        del parts["BYDAY"]
    elif every == "month" and len(days) == 1 and names_ == [WEEKDAYS[day.weekday()]]:
        number = int(days[0][:-2] or parts.get("BYSETPOS", "0"))
        if number in (1, 2, 3, 4, -1) and is_in_week(day, number):
            values["week_of_month"] = number
            del parts["BYDAY"]
            parts.pop("BYSETPOS", None)
    if every in ("month", "year") and parts.get("BYMONTHDAY") == str(day.day):
        del parts["BYMONTHDAY"]
    if every == "year" and parts.get("BYMONTH") == str(day.month):
        del parts["BYMONTH"]
    if every is None or parts:
        what = ", ".join(sorted(parts)) or "FREQ"
        raise RecordError(f"Lumi cannot repeat an event like this. Check: {what}.")
    try:
        return Repeat.model_validate(values)
    except ValueError:
        raise RecordError("The rule for the repeat is not valid.") from None


def _weekday(name: str) -> str | None:
    return next((day for day in WEEKDAYS if day.startswith(name.lower())), None) if name else None


def _last_day(text: str, start: Time) -> date:
    """The last day on which the event can start. The file gives the last moment instead."""
    if len(text) == 8 or not isinstance(start, Moment):
        return datetime.strptime(text[:8], "%Y%m%d").date()
    end = datetime.strptime(text[:15], "%Y%m%dT%H%M%S")
    if text.endswith("Z"):
        end = end.replace(tzinfo=UTC).astimezone(ZoneInfo(start.zone)).replace(tzinfo=None)
    is_too_early = end.time() < start.at.time()
    return end.date() - timedelta(days=int(is_too_early))


def read_file(text: str, default_zone: str) -> CalendarFile:
    """Read all events of a file. An event that cannot be read does not stop the others."""
    result = CalendarFile()
    if "BEGIN:VCALENDAR" not in text.upper():
        result.problems.append("This is not a calendar file.")
        return result
    series: dict[str, Entry] = {}
    blocks = list(enumerate(_blocks(text, result), start=1))
    # A changed time of a series can come before the series itself, so it is read later.
    for number, lines in sorted(blocks, key=lambda block: "RECURRENCE-ID" in _names(block[1])):
        result.left_out |= {name for name in _names(lines) - SILENT if name[:2] != "X-"}
        try:
            _read_event(lines, series, default_zone)
        except RecordError as error:
            result.problems.append(f"event {number}: {error}")
        except KeyError, ValueError, IndexError:
            result.problems.append(f"event {number}: It has an unknown form.")
    for entry in series.values():
        del entry["sequence"]
        result.events.append(entry)
    return result


def _names(lines: list[Line]) -> set[str]:
    return {line.name for line in lines}


def _read_event(lines: list[Line], series: dict[str, Entry], default_zone: str) -> None:
    """Add the event, or change the event that it belongs to."""
    values = {line.name: line for line in lines}
    if "RECURRENCE-ID" in values:
        master = series.get(values["UID"].value)
        if master is None:
            raise RecordError("The series that it belongs to is missing.")
        new = _exception(values, master, default_zone)
        others = [item for item in master["exceptions"] if item["day"] != new["day"]]
        master["exceptions"] = [*others, new]
        return
    if _is_cancelled(values):
        raise RecordError("Not loaded, because it was cancelled.")
    entry = _event(lines, default_zone)
    old = series.get(entry["uid"])
    if old is None or entry["sequence"] >= old["sequence"]:
        series[entry["uid"]] = entry


def _blocks(text: str, result: CalendarFile) -> list[list[Line]]:
    """Return the lines of each event."""
    # A long line goes on in the next one, which then begins with a space.
    text = re.sub(r"\r?\n[ \t]", "", text.replace("\r\n", "\n"))
    blocks: list[list[Line]] = []
    inside: list[str] = []
    for raw in text.splitlines():
        line = _line(raw)
        if line is None:
            continue
        if line.name == "BEGIN":
            inside.append(line.value.upper())
            if inside[-1] == "VEVENT":
                blocks.append([])
            elif inside[-1] not in ("VCALENDAR", "VTIMEZONE", "STANDARD", "DAYLIGHT"):
                result.left_out.add(inside[-1])  # Such as VALARM, a reminder.
        elif line.name == "END":
            if inside:
                inside.pop()
        elif inside and inside[-1] == "VEVENT":
            blocks[-1].append(line)
    if "VEVENT" in inside:
        result.problems.append("The file ends in the middle of an event.")
        blocks.pop()
    return blocks


def _line(raw: str) -> Line | None:
    # The value begins at the first colon that is not inside quotes.
    found = re.match(r'([A-Za-z0-9-]+)((?:;[A-Za-z0-9-]+=(?:"[^"]*"|[^";:]*)*)*):(.*)$', raw)
    if not found:
        return None
    settings = re.findall(r';([A-Za-z0-9-]+)=("[^"]*"|[^;]*)', found[2])
    return Line(
        found[1].upper(), {name.upper(): value.strip('"') for name, value in settings}, found[3]
    )


def _is_cancelled(values: dict[str, Line]) -> bool:
    return "STATUS" in values and values["STATUS"].value.upper() == "CANCELLED"


def _event(lines: list[Line], default_zone: str) -> Entry:
    values = {line.name: line for line in lines}
    if "RDATE" in values:
        raise RecordError("Lumi cannot repeat an event like this. Check: RDATE.")
    if "RRULE" in values and values["DTSTART"].value.endswith("Z"):
        default_zone = "UTC"  # It keeps its clock time there, and not in the zone of the user.
    start, end = _times(values, default_zone)
    repeat = read_rule(values["RRULE"].value, start) if "RRULE" in values else None
    skipped = {
        local_day(_in_zone_of(start, _time(Line(line.name, line.settings, value), default_zone)))
        for line in lines
        if line.name == "EXDATE"
        for value in line.value.split(",")
    }
    title = _text(values, "SUMMARY") or "Untitled"
    entry = {
        # Without an id of its own, the same event must still get the same id each time.
        "uid": values["UID"].value if "UID" in values else f"{title} {values['DTSTART'].value}",
        "sequence": int(values["SEQUENCE"].value) if "SEQUENCE" in values else 0,
        "title": title[:200],
        "start": start,
        "end": end,
        "location": _text(values, "LOCATION"),
        "notes": _text(values, "DESCRIPTION"),
        "attendees": [_person(line) for line in lines if line.name == "ATTENDEE"],
        "repeat": repeat,
        "exceptions": [{"day": day, "skipped": True} for day in sorted(skipped)] if repeat else [],
    }
    if "CREATED" in values:
        created = _time(values["CREATED"], "UTC")
        updated = _time(values.get("LAST-MODIFIED", values["CREATED"]), "UTC")
        if isinstance(created, Moment) and isinstance(updated, Moment):
            entry |= {"created_at": created.at, "updated_at": updated.at}
    return entry


def _exception(values: dict[str, Line], master: Entry, default_zone: str) -> Entry:
    """One time of a series that was moved, changed or cancelled."""
    if values["RECURRENCE-ID"].settings.get("RANGE"):
        raise RecordError("Lumi cannot repeat an event like this. Check: RANGE.")
    usual = _in_zone_of(master["start"], _time(values["RECURRENCE-ID"], default_zone))
    day = local_day(usual)
    if _is_cancelled(values):
        return {"day": day, "skipped": True}
    start, end = _times(values, default_zone)
    names = {"title": "SUMMARY", "location": "LOCATION", "notes": "DESCRIPTION"}
    texts = {name: _text(values, label) for name, label in names.items() if label in values}
    different = {name: text for name, text in texts.items() if text != master[name]}
    usual_length = _length(master["start"], master["end"])
    if start == usual and _length(start, end) == usual_length:
        return {"day": day, **different}  # The time is as usual.
    return {"day": day, "start": start, "end": end, **different}


def _length(start: Time, end: Time) -> timedelta:
    if isinstance(start, Moment) and isinstance(end, Moment):
        return end.at.astimezone(UTC) - start.at.astimezone(UTC)
    return local_day(end) - local_day(start)


def _times(values: dict[str, Line], default_zone: str) -> tuple[Time, Time]:
    start = _time(values["DTSTART"], default_zone)
    if "DTEND" in values:
        end = _time(values["DTEND"], default_zone)
        if isinstance(end, Moment):
            return start, end
        # The file names the day after the last one. Some programs name the last day itself.
        return start, max(local_day(start), end - timedelta(days=1))
    if "DURATION" not in values:
        return start, start
    pattern = r"\+?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?"
    found = re.fullmatch(pattern, values["DURATION"].value)
    if not found:
        raise ValueError("Unknown duration")
    names = ("weeks", "days", "hours", "minutes", "seconds")
    length = timedelta(**{n: int(v) for n, v in zip(names, found.groups(), strict=True) if v})
    if isinstance(start, Moment):
        return start, Moment(at=start.at.astimezone(UTC) + length, zone=start.zone)
    return start, max(start, start + length - timedelta(days=1))


def _time(line: Line, default_zone: str) -> Time:
    value = line.value.strip()
    if line.settings.get("VALUE", "").upper() == "DATE" or len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date()
    if value.endswith("Z"):
        at = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        return Moment(at=at, zone=default_zone)
    zone = _zone(line.settings["TZID"]) if "TZID" in line.settings else default_zone
    clock = datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(zone))
    return Moment(at=clock.astimezone(UTC), zone=zone)  # A skipped clock time moves forward.


def _zone(name: str) -> str:
    known = known_zones()
    if name in known:
        return name
    if name in OUTLOOK_ZONES:
        return OUTLOOK_ZONES[name]
    # Some programs put their own name in front, such as /example.org/2026/Europe/Zurich.
    parts = name.split("/")
    for start in range(1, len(parts)):
        if "/".join(parts[start:]) in known and len(parts) - start > 1:
            return "/".join(parts[start:])
    raise RecordError("Lumi does not know its time zone.")


def _in_zone_of(start: Time, time: Time) -> Time:
    if isinstance(start, Moment) and isinstance(time, Moment):
        return Moment(at=time.at, zone=start.zone)
    return time


def _text(values: dict[str, Line], name: str) -> str:
    if name not in values:
        return ""
    escaped = {"n": "\n", "N": "\n"}
    return re.sub(r"\\(.)", lambda m: escaped.get(m[1], m[1]), values[name].value).strip()


def _person(line: Line) -> str:
    address = re.sub(r"^mailto:", "", line.value, flags=re.IGNORECASE)
    return (address or line.settings.get("CN", ""))[:200]


def write_file(events: Iterable[Event]) -> str:
    """Write events as a calendar file, which every calendar program can read."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Lumi//Calendar//EN"]
    for event in events:
        lines += _written(event)
    lines.append("END:VCALENDAR")
    return "".join(f"{_folded(line)}\r\n" for line in lines)


def _written(event: Event) -> list[str]:
    changed = [item for item in event.exceptions if not item.skipped]
    skipped = [_usual(event, item.day) for item in event.exceptions if item.skipped]
    texts = {"SUMMARY": event.title, "LOCATION": event.location, "DESCRIPTION": event.notes}
    lines = [
        *_begin(event, event.start, event.end, texts),
        *(f"ATTENDEE:mailto:{_plain_text(name)}" for name in event.attendees),
        *([f"RRULE:{_rule(event)}"] if event.repeat else []),
        *(_written_time("EXDATE", time) for time in skipped),
        "END:VEVENT",
    ]
    for item in changed:
        usual = _usual(event, item.day)
        start = usual if item.start is None else item.start
        end = _later(start, _length(event.start, event.end)) if item.end is None else item.end
        own = {"SUMMARY": item.title, "LOCATION": item.location, "DESCRIPTION": item.notes}
        merged = {name: texts[name] if text is None else text for name, text in own.items()}
        lines += [
            *_begin(event, start, end, merged),
            _written_time("RECURRENCE-ID", usual),
            "END:VEVENT",
        ]
    return lines


def _begin(event: Event, start: Time, end: Time, texts: Mapping[str, str]) -> list[str]:
    # A file names the day after the last one as the end of whole days.
    last = end if isinstance(end, Moment) else end + timedelta(days=1)
    return [
        "BEGIN:VEVENT",
        f"UID:{event.id}",
        f"DTSTAMP:{event.updated_at.astimezone(UTC):%Y%m%dT%H%M%SZ}",
        _written_time("DTSTART", start),
        _written_time("DTEND", last),
        *(f"{name}:{_plain_text(text)}" for name, text in texts.items() if text),
    ]


def _usual(event: Event, day: date) -> Time:
    """When a series would take place on a day."""
    if not isinstance(event.start, Moment):
        return day
    zone = ZoneInfo(event.start.zone)
    clock = event.start.at.astimezone(zone).timetz()
    return Moment(at=datetime.combine(day, clock).astimezone(UTC), zone=event.start.zone)


def _later(start: Time, length: timedelta) -> Time:
    if isinstance(start, Moment):
        return Moment(at=start.at.astimezone(UTC) + length, zone=start.zone)
    return start + length


def _rule(event: Event) -> str:
    repeat = event.repeat
    assert repeat
    names = {"day": "DAILY", "week": "WEEKLY", "month": "MONTHLY", "year": "YEARLY"}
    parts = [f"FREQ={names[repeat.every]}", f"INTERVAL={repeat.interval}"]
    if repeat.weekdays:
        parts.append("BYDAY=" + ",".join(day[:2].upper() for day in repeat.weekdays))
    if repeat.week_of_month:
        weekday = WEEKDAYS[local_day(event.start).weekday()][:2].upper()
        parts.append(f"BYDAY={repeat.week_of_month}{weekday}")
    if repeat.every == "week" and repeat.interval > 1:
        parts.append("WKST=MO")
    if repeat.count:
        parts.append(f"COUNT={repeat.count}")
    if repeat.until and isinstance(event.start, Moment):
        end = datetime.combine(repeat.until, clock_time.max, ZoneInfo(event.start.zone))
        parts.append(f"UNTIL={end.astimezone(UTC):%Y%m%dT%H%M%SZ}")
    elif repeat.until:
        parts.append(f"UNTIL={repeat.until:%Y%m%d}")
    return ";".join(parts)


def _written_time(name: str, time: Time) -> str:
    if isinstance(time, Moment):
        return f"{name};TZID={time.zone}:{time.at.astimezone(ZoneInfo(time.zone)):%Y%m%dT%H%M%S}"
    return f"{name};VALUE=DATE:{time:%Y%m%d}"


def _plain_text(text: str) -> str:
    text = re.sub(r"([\\;,])", r"\\\1", text)
    return re.sub(r"\r?\n|\r", r"\\n", text)


def _folded(line: str) -> str:
    """No line of the file may be longer than 75 bytes. The rest goes on after a space."""
    parts, size = [""], 0
    for sign in line:
        length = len(sign.encode())
        if size + length > 74:
            parts.append("")
            size = 0
        parts[-1] += sign
        size += length
    return "\r\n ".join(parts)
