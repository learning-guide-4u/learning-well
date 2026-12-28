"""Understand a time in words, such as "next Friday 5pm" or "every weekday at 6pm".

Each step takes the words it knows out of the text. If a word is left over at the end, the phrase is
refused and the word is named, because leaving it out could give a wrong time. If a phrase can mean
two things, the other one is returned too, so that the user can choose. Nothing is saved here.
"""

import re
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from typing import Any, Literal
from zoneinfo import ZoneInfo, available_timezones

from app.core.records import WEEKDAYS, Moment, RecordError, Repeat, is_in_week

ONE_DAY = timedelta(days=1)
USUAL_LENGTH = timedelta(hours=1)
PARTS = {"morning": 9, "afternoon": 14, "evening": 18, "night": 21}
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
ORDER: dict[str, Literal[1, 2, 3, 4, -1]] = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
    "last": -1,
}  # fmt: skip
NUMBERS = "a one two three four five six seven eight nine ten eleven twelve".split()
VAGUE = r"(later|soon|sometime|some ?day|some time|asap|eventually|one day|whenever)"

# Pieces of patterns. Each starts with "(?:" or has exactly the groups that its comment names.
NUMBER = rf"(\d{{1,3}}|an|{'|'.join(NUMBERS)})"  # 1 group
DAY = r"(mon|tue|wed|thu|fri|sat|sun)(?:s|rs|nes|ur)?(?:days?)?"  # 1 group
MONTH = (
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"(?:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?"
)  # 1 group
CLOCK = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?"  # 3 groups
ORDINAL = rf"({'|'.join(ORDER)})"  # 1 group
SMALL_WORDS = r"(?:(?:on|at|by|from|starting|beginning|due|the|of|in|and|please)\s+)*"


@dataclass(frozen=True)
class Understood:
    start: Moment | date
    end: Moment | date
    repeat: Repeat | None = None
    title: str = ""
    """What to do, from a phrase such as "remind me in 2 hours to call Priya"."""
    note: str = ""
    """Something that the user should check."""
    other: Understood | None = None
    """The other meaning, if there are two."""


@dataclass(frozen=True)
class _Found:
    """What the words say. None is not said."""

    day: date | None = None
    last_day: date | None = None
    weekday: int | None = None
    clock: time | None = None
    end_clock: time | None = None
    length: timedelta | None = None
    exact: datetime | None = None
    rule: dict[str, Any] | None = None
    after_midnight: bool = False


class _Text:
    def __init__(self, text: str) -> None:
        self.left = text

    def take(self, pattern: str) -> re.Match[str] | None:
        """Take the first match out of the text, with small words such as "on the" before it."""
        whole = rf"(?<![\w/:.-]){SMALL_WORDS}{pattern}(?![\w/:])"
        if found := re.search(whole, self.left, re.IGNORECASE):
            self.left = f"{self.left[: found.start()]} {self.left[found.end() :]}"
        return found


def understand(phrase: str, now: datetime, own_zone: str) -> Understood:
    """Return the time that the phrase means at the moment `now`, for somebody in this zone."""
    words = re.sub(r"\b([ap])\.?\s?m\b\.?", r"\1m", phrase, flags=re.IGNORECASE)
    words = " ".join(re.sub(r"[,;!?]|\.(?=\s|$)", " ", words).split())
    text, title = _split_title(words)
    if text.take(VAGUE):
        raise _problem("This does not say when. Try “in 2 hours” or “tomorrow at 9”.")
    zone = _take_zone(text, now, own_zone)
    # "Tomorrow" is counted from the user's own day, also for a time in another zone.
    now = now.astimezone(ZoneInfo(own_zone)).replace(second=0, microsecond=0)

    found, notes, others = _read(text, now, zone)
    title = _check_rest(text, title)
    result = _build(found, now, zone)
    if note := _warn(found, result, now):
        notes.append(note)
    meanings = [_build(other, now, zone) for other in others if not found.rule]
    other = next((o for o in meanings if o.start != result.start), None)
    return replace(result, title=title, note=" ".join(notes), other=other)


def _problem(message: str) -> RecordError:
    return RecordError(message, {"text": message})


def _split_title(words: str) -> tuple[_Text, str]:
    """Split "in 2 hours to call Priya", so that words of the title are not read as a time."""
    words = re.sub(r"^(please )?remind me\b", "", words, flags=re.IGNORECASE).strip()
    time_words = rf"\d|noon|midnight|{DAY}\b|{MONTH}\b"
    found = re.search(rf"^(?!to\s)(.+?)\s+to\s+(?!{time_words})(.+)$", words, re.IGNORECASE)
    return (_Text(found[1]), found[found.re.groups]) if found else (_Text(words), "")


def _check_rest(text: _Text, title: str) -> str:
    """Return the title. Refuse words that nobody understood."""
    rest = " ".join(text.left.split())
    if not title and (found := re.match(r"to (.+)", rest, re.IGNORECASE)):
        title, rest = found[1], ""
    rest = re.sub(rf"^{SMALL_WORDS}", "", f"{rest} ", flags=re.IGNORECASE).strip()
    if rest:
        raise _problem(f"Lumi did not understand “{rest[:60]}”. Try “next Friday 5pm”.")
    return title[:1].upper() + title[1:]


@cache
def _cities() -> dict[str, str]:
    names = sorted(name for name in available_timezones() if re.match(r"[A-Z][a-z]+/", name))
    skipped = ("Etc/", "Canada/", "Brazil/", "Mexico/", "Chile/")
    return {
        name.rpartition("/")[2].replace("_", " ").lower(): name
        for name in names
        if not name.startswith(skipped)
    }


def _take_zone(text: _Text, now: datetime, zone: str) -> str:
    if found := text.take(r"([a-z]+/[a-z_]+(?:/[a-z_]+)?)"):
        known = {name.lower(): name for name in available_timezones()}
        if name := known.get(found[1].lower()):
            return name
        raise _problem(f"There is no time zone “{found[1][:60]}”.")
    if text.take(r"(?:utc|gmt)"):
        return "UTC"
    # A short name such as IST is used in several countries, so only the user's own is clear.
    own = now.astimezone(ZoneInfo(zone)).tzname() or ""
    if own.isalpha() and text.take(own):
        return zone
    for words in (3, 2, 1):
        pattern = rf"(?=\b((?:[a-z]+ ){{{words}}})time\b)"
        for found in re.finditer(pattern, text.left, re.IGNORECASE):
            if name := _cities().get(found[1].strip().lower()):
                text.take(rf"{re.escape(found[1])}time")
                return name
    return zone


def _read(text: _Text, now: datetime, zone: str) -> tuple[_Found, list[str], list[_Found]]:
    """Return what the words say, what to tell the user, and other meanings."""
    found, notes, others = _Found(), [], []
    today = now.date()

    if exact := _take_exact(text, now):
        return replace(found, exact=exact), [], []
    if length := text.take(rf"for (half an hour|{NUMBER} (minute|hour)s?)"):
        minutes = 30 if not length[2] else _number(length[2]) * (60 if length[3] == "hour" else 1)
        found = replace(found, length=timedelta(minutes=minutes))
    until, times = _take_end(text, now)
    rule, day = _take_rule(text, today)
    if until or times:
        if not rule:
            raise _problem("Only an event that repeats can have an end. Try “every day until …”.")
        rule |= {"until": until, "count": times}
    found = replace(found, rule=rule, day=day)

    # Dates come before clock times, so that the 6 of "6 March" is not taken for an hour.
    date_, other_date, note = _take_date(text, today)
    if date_:
        found = replace(found, day=date_)
        notes.append(note)
    clock, end_clock, guessed, after_midnight, is_today = _take_clock(text)
    found = replace(found, clock=clock, end_clock=end_clock, after_midnight=after_midnight)
    if is_today:
        found = replace(found, day=found.day or today)
    if found.day is None:
        found, note = _take_near_day(text, found, today)
        notes.append(note)
    weekday, others_day, note = _take_weekday(text, found, now, zone)
    if weekday is not None:
        found = replace(found, day=weekday)
        notes.append(note)

    if found.clock is None and (bare := text.take(r"(\d{1,2})")):  # Such as "tomorrow 9".
        clock, guessed = _hour(int(bare[1]), 0, None, None)
        found = replace(found, clock=clock)
    if found.clock and guessed:
        half = "morning" if found.clock.hour < 12 else "afternoon"
        notes.append(f"The time was read as {found.clock:%H:%M}, in the {half}.")
    for other_day in (other_date, others_day):
        if other_day:
            others.append(replace(found, day=other_day))
    if found.clock and guessed:
        turned = found.clock.replace(hour=(found.clock.hour + 12) % 24)
        others.append(replace(found, clock=turned))
    return found, [note for note in notes if note], others


def _number(word: str) -> int:
    word = word.lower()
    return int(word) if word.isdigit() else max(1, NUMBERS.index("a" if word == "an" else word))


def _take_exact(text: _Text, now: datetime) -> datetime | None:
    """Take "in 2 hours". It is counted in real time, also when the clocks change."""
    if text.take(r"(?:in half an hour|half an hour from now)"):
        minutes = 30
    elif text.take(r"(?:right )?now"):
        minutes = 0
    elif found := text.take(rf"in {NUMBER} hours? (?:and )?(?:a half|{NUMBER} minutes?)"):
        minutes = _number(found[1]) * 60 + (_number(found[2]) if found[2] else 30)
    elif found := text.take(rf"in {NUMBER} and a half hours"):
        minutes = _number(found[1]) * 60 + 30
    elif found := text.take(rf"in {NUMBER} (minute|min|hour)s?") or text.take(
        rf"{NUMBER} (minute|min|hour)s? from now"
    ):
        minutes = _number(found[1]) * (60 if found[2].lower() == "hour" else 1)
    else:
        return None
    return (now.astimezone(UTC) + timedelta(minutes=minutes)).astimezone(now.tzinfo)


def _take_end(text: _Text, now: datetime) -> tuple[date | None, int | None]:
    """Take "until 30 June" or "10 times"."""
    if found := text.take(rf"(?:for )?{NUMBER} times"):
        return None, _number(found[1])
    clock = r"\d{1,2}(?:[:.]\d\d)?\s*(?:am|pm)"
    found = re.search(rf"\b(?:until|till)\s+(?!{clock})(.+)$", text.left, re.IGNORECASE)
    if not found:
        return None, None
    rest = _Text(found[1])
    day = (
        _take_date(rest, now.date())[0]
        or _take_near_day(rest, _Found(), now.date())[0].day
        or _take_weekday(rest, _Found(), now, "UTC")[0]
    )
    if day is None:
        raise _problem("Lumi did not understand when it ends. Try “until 30 June”.")
    text.left = f"{text.left[: found.start()]} {rest.left}"
    return day, None


def _take_rule(text: _Text, today: date) -> tuple[dict[str, Any] | None, date | None]:
    """Take "every Monday". Also return the first day, if the rule itself says it."""
    # "the first Monday of April", "the last Friday of every month"
    month = rf"(?:(the|this|next|each|every) month|{MONTH}(?: (\d{{4}}))?)"
    nth = rf"(every |each )?{ORDINAL} {DAY} of {month}"
    if found := text.take(nth):
        week, weekday = ORDER[found[2].lower()], _weekday(found[3])
        which = (found[4] or "").lower()
        repeats = bool(found[1]) or which in ("each", "every")
        if found[5]:
            begin = date(int(found[6] or today.year), _month(found[5]), 1)
            if not found[6] and _in_month(begin, weekday, week) < today:
                begin = begin.replace(year=today.year + 1)
        else:
            begin = _months_later(today.replace(day=1), int(which == "next"))
            if _in_month(begin, weekday, week) < today:
                begin = _months_later(begin, 1)
        rule = {"every": "month", "week_of_month": week} if repeats else None
        return rule, _in_month(begin, weekday, week)

    if text.take(rf"(?:every|each) (?:{NUMBER} )?(?:hour|minute)s?"):
        raise _problem("An event can repeat by day, week, month or year, not by hour.")
    if text.take(r"(?:(?:every|each) (?:week|working |work ?)day|weekdays)"):
        return {"every": "week", "weekdays": WEEKDAYS[:5]}, None
    if text.take(r"(?:every|each) weekend"):
        return {"every": "week", "weekdays": WEEKDAYS[5:]}, None

    several = rf"{DAY}(?:(?:,? and |,? ){DAY})*"
    step = rf"(?:(other|{ORDINAL}|{NUMBER}) )?"
    if found := text.take(rf"(?:every|each) {step}({several})"):
        weekdays = [_day_name(day) for day in re.findall(DAY, found[4], re.IGNORECASE)]
        return {"every": "week", "interval": _step(found[1]), "weekdays": weekdays}, None
    if found := text.take(rf"((?:mon|tues|wednes|thurs|fri|satur|sun)days(?: (?:and )?{DAY})*)"):
        weekdays = [_day_name(day) for day in re.findall(DAY, found[1], re.IGNORECASE)]
        return {"every": "week", "weekdays": weekdays}, None
    if found := text.take(rf"(?:every|each) {step}(day|week|month|year)s?"):
        return {"every": found[4].lower(), "interval": _step(found[1])}, None
    if found := text.take(r"(daily|weekly|monthly|yearly|annually)"):
        names = {"daily": "day", "weekly": "week", "monthly": "month"}
        return {"every": names.get(found[1].lower(), "year")}, None
    # What follows "every" says the rest: "every morning", "every 15th" or "every 4 July".
    day_of = r"\d{1,2}(?:st|nd|rd|th)?"
    for follows, every in (
        (r"morning|afternoon|evening|night", "day"),
        (rf"{day_of} {MONTH}|{MONTH} {day_of}", "year"),
        (r"\d{1,2}(?:st|nd|rd|th)", "month"),
    ):
        if found := re.search(rf"\b(?:every|each) (?={follows})", text.left, re.IGNORECASE):
            text.left = f"{text.left[: found.start()]} {text.left[found.end() :]}"
            return {"every": every}, None
    return None, None


def _step(word: str | None) -> int:
    if not word:
        return 1
    word = word.lower()
    if word == "other":
        return 2
    if word in ORDER:
        if ORDER[word] < 2:
            raise _problem("Say of which month, such as “the first Monday of every month”.")
        return ORDER[word]
    return _number(word)


def _day_name(word: str) -> str:
    return WEEKDAYS[_weekday(word)]


def _weekday(word: str) -> int:
    return [str(name) for name in WEEKDAYS].index(word.lower()[:3])


def _month(word: str) -> int:
    return MONTHS.index(word.lower()[:3]) + 1


def _months_later(day: date, number: int) -> date:
    """31 January and a month is the last day of February."""
    year, month = divmod(day.year * 12 + day.month - 1 + number, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _in_month(first: date, weekday: int, week: int) -> date:
    days = (first + ONE_DAY * number for number in range(monthrange(first.year, first.month)[1]))
    return next(day for day in days if day.weekday() == weekday and is_in_week(day, week))


def _take_date(text: _Text, today: date) -> tuple[date | None, date | None, str]:
    """Take a date such as "6 March". Also return another meaning, and a note."""
    if found := text.take(r"(\d{4})-(\d{1,2})-(\d{1,2})"):
        return _date(int(found[1]), int(found[2]), int(found[3])), None, ""
    year = r"(?:\s+(\d{4}))?"
    if found := text.take(rf"(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {MONTH}{year}"):
        return _coming(today, _month(found[2]), int(found[1]), found[3]), None, ""
    if found := text.take(rf"{MONTH} (\d{{1,2}})(?:st|nd|rd|th)?{year}(?![:.]?\d|\s*(?:am|pm))"):
        return _coming(today, _month(found[1]), int(found[2]), found[3]), None, ""
    with_year = r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})"
    if found := text.take(with_year) or text.take(r"(\d{1,2})/(\d{1,2})()"):
        first, second = int(found[1]), int(found[2])
        if second > 12:
            return _coming(today, first, second, found[3]), None, ""
        day = _coming(today, second, first, found[3])
        if first > 12 or first == second:
            return day, None, ""
        return day, _coming(today, first, second, found[3]), "The day was read before the month."
    if found := text.take(r"(\d{1,2})(?:st|nd|rd|th)(?: of (this|next) month)?"):
        number, begin = int(found[1]), today.replace(day=1)
        if (found[2] or "").lower() == "next":
            begin = _months_later(begin, 1)
        elif not found[2] and number < today.day:
            begin = _months_later(begin, 1)
        return _date(begin.year, begin.month, number), None, ""
    return None, None, ""


def _coming(today: date, month: int, day: int, year: str | None) -> date:
    """Without a year it is the next such day, so 1 March means next year if it is over."""
    if year:
        return _date(int(year), month, day)
    if (month, day) == (2, 29):
        return next(
            date(y, 2, 29)
            for y in range(today.year, today.year + 9)
            if monthrange(y, 2)[1] == 29 and date(y, 2, 29) >= today
        )
    found = _date(today.year, month, day)
    return found if found >= today else _date(today.year + 1, month, day)


def _date(year: int, month: int, day: int) -> date:
    try:
        found = date(year, month, day)
    except ValueError:
        raise _problem("There is no such date.") from None
    if not 1900 <= year <= 2199:
        raise _problem("Use a year from 1900 to 2199.")
    return found


def _take_clock(text: _Text) -> tuple[time | None, time | None, bool, bool, bool]:
    """Take a clock time, or a part of the day such as "morning".

    Return the start, the end, whether the half of the day was guessed, whether it is midnight at
    the end of the day, and whether the words mean today.
    """
    is_today = bool(text.take("tonight"))
    part = "night" if is_today else None
    if found := text.take(r"(?:(this|in the|at) )?(morning|afternoon|evening|night)"):
        part = found[2].lower()
        is_today = is_today or (found[1] or "").lower() == "this"
    if text.take("midnight"):
        return time(0), None, False, True, is_today
    if text.take("(?:noon|midday)"):
        return time(12), None, False, False, is_today

    range_ = rf"(?:between )?{CLOCK}\s*(?:-|–|to|until|till|and)\s*{CLOCK}"
    if found := text.take(range_):
        end, guessed_end = _hour(int(found[4]), int(found[5] or 0), found[6], part)
        start, guessed = _hour(int(found[1]), int(found[2] or 0), found[3], part)
        if found[6] and not found[3]:  # "3-4pm" starts in the afternoon, and "11-1pm" does not.
            late, _ = _hour(int(found[1]), int(found[2] or 0), found[6], part)
            early = late.replace(hour=(late.hour + 12) % 24)
            start, guessed = late if late < end else early, False
        elif guessed_end and end <= start and end.hour < 12:
            end = end.replace(hour=end.hour + 12)
        return start, end, guessed, False, is_today
    if found := text.take(r"(half|quarter) (past|to) (\d{1,2})\s*(am|pm)?"):
        minutes = 30 if found[1].lower() == "half" else 15
        clock, guessed = _hour(int(found[3]), 0, found[4], part)
        moved = datetime.combine(date(2000, 1, 2), clock)
        moved += timedelta(minutes=minutes if found[2].lower() == "past" else -minutes)
        return moved.time(), None, guessed, False, is_today
    found = (
        text.take(r"(\d{1,2})[:.](\d{2})\s*(am|pm)?")
        or text.take(r"(\d{1,2})()\s*(am|pm)")
        or text.take(r"(\d{1,2})() o['’]?clock()")
    )
    if not found:
        plain = re.search(r"\bat (\d{1,2})(?![\w/:.])", text.left, re.IGNORECASE)
        found = text.take(rf"({plain[1]})()()") if plain else None
    if found:
        # "09:30" is clear, and "9" is not.
        clear = found[1].startswith("0")
        clock, guessed = _hour(int(found[1]), int(found[2] or 0), found[3], part, clear)
        return clock, None, guessed, False, is_today
    return time(PARTS[part]) if part else None, None, False, False, is_today


def _hour(
    hour: int, minute: int, half: str | None, part: str | None, clear: bool = False
) -> tuple[time, bool]:
    """Return the time, and whether the half of the day was guessed."""
    if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
        raise _problem("There is no such time of the day.")
    if half:
        return time(hour % 12 + (12 if half.lower() == "pm" else 0), minute), False
    if clear or hour == 0 or hour > 12:
        return time(hour, minute), False
    if part == "morning" or (part == "night" and hour < 6):
        return time(hour % 12, minute), False
    if part:
        return time(hour if part == "night" and hour == 12 else hour % 12 + 12, minute), False
    # Meetings are rarely at night, so 7 to 11 is the morning and 1 to 6 the afternoon.
    return time(hour + 12 if hour <= 6 else hour, minute), True


def _take_near_day(text: _Text, found: _Found, today: date) -> tuple[_Found, str]:
    """Take a day that is counted from today, such as "tomorrow" or "end of the month"."""
    monday = today - timedelta(days=today.weekday())
    if text.take("(?:the )?day after tomorrow"):
        return replace(found, day=today + 2 * ONE_DAY), ""
    for word, days in (("today", 0), ("tomorrow", 1), ("yesterday", -1)):
        if text.take(word):
            return replace(found, day=today + days * ONE_DAY), ""
    if match := text.take(rf"in {NUMBER} (day|week|month|year)s?(?:['’]? time)?") or text.take(
        rf"{NUMBER} (day|week|month|year)s? from now"
    ):
        number, unit = _number(match[1]), match[2].lower()
        if unit in ("day", "week"):
            day = today + number * ONE_DAY * (7 if unit == "week" else 1)
        else:
            day = _months_later(today, number * (12 if unit == "year" else 1))
        return replace(found, day=day), ""
    if text.take(r"(?:eod|end of (?:the )?day)"):
        return replace(found, clock=found.clock or time(17)), "The day ends at 17:00."
    if match := text.take(r"end of (?:(the|this|next) )?(week|month|year)"):
        after = int((match[1] or "").lower() == "next")
        unit = match[2].lower()
        if unit == "week":
            day = monday + timedelta(days=4 + 7 * after)
            if day < today:
                return replace(found, day=monday + timedelta(days=6)), ""
            return replace(found, day=day), "The week was read as ending on Friday."
        if unit == "year":
            return replace(found, day=date(today.year + after, 12, 31)), ""
        first = _months_later(today.replace(day=1), after + 1)
        return replace(found, day=first - ONE_DAY), ""
    if match := text.take(r"(this|next) weekend|(?:the )?weekend"):
        saturday = monday + timedelta(days=12 if (match[1] or "").lower() == "next" else 5)
        return replace(found, day=saturday, last_day=saturday + ONE_DAY), ""
    start = r"(?:(?:start|beginning) of )?"
    if not re.search(rf"\b{DAY} next week|next week (?:on )?{DAY}\b", text.left, re.IGNORECASE):
        if text.take(rf"{start}next week"):
            return replace(found, day=monday + timedelta(days=7)), "Next week starts on Monday."
    if text.take(rf"{start}next month"):
        first = _months_later(today.replace(day=1), 1)
        return replace(found, day=first), "This is the first day of next month."
    if text.take(rf"{start}next year"):
        return replace(found, day=date(today.year + 1, 1, 1)), "This is the first day of next year."
    return found, ""


def _take_weekday(
    text: _Text, found: _Found, now: datetime, zone: str
) -> tuple[date | None, date | None, str]:
    """Take a weekday. Also return another meaning, and a note."""
    today = now.date()
    next_monday = today + timedelta(days=7 - today.weekday())
    if match := text.take(rf"{DAY} (?:of )?next week") or text.take(rf"next week (?:on )?{DAY}"):
        return next_monday + _weekday(match[1]) * ONE_DAY, None, ""
    if match := text.take(rf"{DAY} after next"):
        day = next_monday + timedelta(days=7 + _weekday(match[1]))
        return day, day - timedelta(days=7), "“After next” was read as the week after next week."
    match = text.take(rf"(?:(this|next|coming) )?{DAY}")
    if not match:
        return None, None, ""
    weekday = _weekday(match[2])
    if found.day:  # "Friday 6 March" says the same twice. Check that it is the same.
        if found.rule and found.day.weekday() != weekday:
            return found.day + ONE_DAY * ((weekday - found.day.weekday()) % 7), None, ""
        if found.day.weekday() != weekday:
            raise _problem(f"{found.day:%d.%m.%Y} is a {found.day:%A}. Check the day.")
        return None, None, ""
    coming = today + ONE_DAY * ((weekday - today.weekday()) % 7)
    if (match[1] or "").lower() == "next":
        day = next_monday + weekday * ONE_DAY
        if today < coming < day:
            return day, coming, "“Next” was read as next week."
        return day, None, ""
    if coming > today:
        return coming, None, ""
    if found.clock and _exact(today, found.clock, zone) > now:
        return today, today + timedelta(days=7), "This is today."
    return today + timedelta(days=7), None, ""


def _build(found: _Found, now: datetime, zone: str) -> Understood:
    """Put the parts together."""
    if found.exact:
        end = found.exact.astimezone(UTC) + USUAL_LENGTH
        return Understood(Moment(at=found.exact, zone=zone), Moment(at=end, zone=zone))
    if found.day is None and found.clock is None and found.rule is None:
        raise _problem("Say when, such as “next Friday 5pm” or “every weekday at 9”.")

    today, clock = now.date(), found.clock
    is_over = clock and not found.after_midnight and _exact(today, clock, zone) <= now
    day = found.day or (today + ONE_DAY if is_over else today)
    if day.year > 2199:
        raise _problem("Use a year from 1900 to 2199.")
    repeat = None
    if found.rule:
        weekdays = found.rule.get("weekdays")
        while weekdays and WEEKDAYS[day.weekday()] not in weekdays:
            day += ONE_DAY
        try:
            repeat = Repeat.model_validate(found.rule)
        except ValueError:
            raise _problem("Lumi cannot repeat an event like this.") from None
        if repeat.until and repeat.until < day:
            raise _problem("It would end before it starts.")

    if clock is None:
        if found.length:
            raise _problem("Say at what time it starts, such as “tomorrow at 9 for 2 hours”.")
        return Understood(day, found.last_day or day, repeat)
    if found.after_midnight:
        day += ONE_DAY
        if repeat and repeat.weekdays:
            moved = [WEEKDAYS[(WEEKDAYS.index(name) + 1) % 7] for name in repeat.weekdays]
            repeat = Repeat.model_validate({**repeat.model_dump(), "weekdays": moved})
        elif repeat and repeat.week_of_month:
            raise _problem("Lumi cannot repeat an event like this.")
    start = _exact(day, clock, zone)
    if found.end_clock:
        end_day = day if found.end_clock > clock else day + ONE_DAY
        end = _exact(end_day, found.end_clock, zone)
    else:
        end = start + (found.length or USUAL_LENGTH)
    return Understood(Moment(at=start, zone=zone), Moment(at=end, zone=zone), repeat)


def _exact(day: date, clock: time, zone: str) -> datetime:
    return datetime.combine(day, clock, ZoneInfo(zone)).astimezone(UTC)


def _warn(found: _Found, result: Understood, now: datetime) -> str:
    start = result.start
    if isinstance(start, date):
        return "This is in the past." if start < now.date() else ""
    if start.at.astimezone(UTC) < now.astimezone(UTC):
        return "This is in the past."
    if found.after_midnight:
        return "Midnight was read as the end of the day."
    if found.clock and start.at.time() != found.clock:
        return f"The clocks change on this day and skip {found.clock:%H:%M}."
    return ""
