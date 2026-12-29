"""Finds documents that say different things about the same, and never decides who is right.

Lumi compares statements, such as "The total budget for Alpha is 48,000". Two statements are about
the same thing if they have the same words, apart from the value and words like "approved". This
is strict on purpose: a few misses are better than a list of false alarms. The language model may
report more of them while it answers, but only with exact quotes from the passages.
"""

import asyncio
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid7

from app.repositories.documents import Contradiction, DocumentStore, Finder, Side
from app.repositories.index import Choice, Document, Found, Index
from app.services.readers import as_number
from app.services.retrieval import STOP_WORDS, Retrieval, changed_at, stem, stems

MOST_STATEMENTS = 3000
MOST_SIDES = 4

_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = rf"(?:{'|'.join(_MONTHS)})[a-z]*\.?"
_DAY = re.compile(
    r"\b(?:(?P<y>\d{4})-(?P<m>\d\d)-(?P<d>\d\d)|"  # 2026-03-09
    rf"(?P<d2>\d{{1,2}})(?:st|nd|rd|th)? (?P<m2>{_MONTH})(?:,? (?P<y2>\d{{4}}))?|"  # 9 March 2026
    rf"(?P<m3>{_MONTH}) (?P<d3>\d{{1,2}})(?:st|nd|rd|th)?(?:,? (?P<y3>\d{{4}}))?)\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(
    r"(?<![\w.,-])(?P<sign>[$€£₹]|Rs\.? ?|USD |EUR |INR |GBP )?(?P<n>\d[\d,.]*\d|\d)"
    r"(?P<more> ?(?:k|m|bn|thousand|million|billion|lakh|crore)\b)?(?P<percent> ?%| percent\b)?",
    re.IGNORECASE,
)
_TIMES = {
    "k": 10**3, "thousand": 10**3, "lakh": 10**5, "m": 10**6, "million": 10**6,
    "crore": 10**7, "bn": 10**9, "billion": 10**9,
}  # fmt: skip
_LABEL = re.compile(
    r"\b(week|quarter|q|section|page|run|phase|version|v|step|chapter|figure|table|no|number|item|"
    r"room|part|sprint|day|level|line|row|issue|appendix)\.? ?#?$|#$",
    re.IGNORECASE,
)
# They say how sure a statement is, not what it is about.
_FILLERS = {
    stem(word)
    for word in "approved final current draft planned estimated expected new latest revised "
    "proposed total overall amount sum figure set stands agreed remains fixed around about roughly "
    "approximately exactly currently maximum still already confirmed date per usd eur inr".split()
} | {stem(word) for word in STOP_WORDS}


@dataclass(frozen=True)
class Statement:
    passage: Found
    about: frozenset[str]
    words: str
    """The words to search for others about the same thing."""
    kind: str
    value: str
    shown: str
    quote: str


def statements(passage: Found) -> Iterator[Statement]:
    """Find the sentences and table cells with exactly one value."""
    is_table = passage.document.kind == "table"
    for line in passage.text.split("\n"):
        if is_table:
            yield from _cells(passage, line)
            continue
        if line.startswith("#") or line.strip() == passage.heading:
            continue  # A heading such as "Report 12" is a name, and says nothing.
        for sentence in sentences(line):
            values = [*_values(sentence)]
            if len(values) == 1:
                start, end, kind, value = values[0]
                rest = f"{sentence[:start]} {sentence[end:]}"
                yield from _statement(passage, rest, kind, value, sentence[start:end], sentence)


def sentences(line: str) -> list[str]:
    line = re.sub(r"^\s*(?:[-*•>]|\d+[.)])\s+", "", line)
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=\S)", line) if part.strip()]


def _cells(passage: Found, line: str) -> Iterator[Statement]:
    """A cell is about its column, and about the words in the same row."""
    pairs = [part.partition(": ")[::2] for part in line.split("; ")]
    words = " ".join(cell for _, cell in pairs if as_number(cell) is None and not _DAY.search(cell))
    if not words:
        return
    for name, cell in pairs:
        values = [*_values(cell)]
        if len(values) == 1 and values[0][:2] == (0, len(cell)):
            yield from _statement(passage, f"{words} {name}", *values[0][2:], cell, line)


def _statement(
    passage: Found, rest: str, kind: str, value: str, shown: str, quote: str
) -> Iterator[Statement]:
    words = {stem(word): word for word in re.findall(r"\w[\w'’]*", rest.lower())}
    about = {key: word for key, word in words.items() if key not in _FILLERS}
    if about and len(about) <= 12:
        search = " ".join(f'"{word}"' for word in about.values())
        yield Statement(passage, frozenset(about), search, kind, value, shown.strip(), quote)


def _values(text: str) -> Iterator[tuple[int, int, str, str]]:
    """Yield where each value starts and ends, its kind, and its plain form for comparing."""
    taken: list[tuple[int, int]] = []
    for day in _DAY.finditer(text):
        found = {name.rstrip("23"): part for name, part in day.groupdict().items() if part}
        month = found["m"]
        number = int(month) if month.isdigit() else _MONTHS.index(month[:3].lower()) + 1
        taken.append(day.span())
        yield *day.span(), "date", f"{found.get('y', '')}-{number:02}-{int(found['d']):02}"
    for match in _NUMBER.finditer(text):
        start, end = match.span()
        if any(start < last and end > first for first, last in taken):
            continue
        number_text = match["n"].rstrip(".,")
        is_year = re.fullmatch(r"(19|20)\d\d", number_text) and not match["sign"]
        amount = as_number(number_text)
        if amount is None or is_year or _LABEL.search(text[:start]) or match["n"] != number_text:
            continue
        amount *= _TIMES.get((match["more"] or "").strip().lower(), 1)
        yield start, end, "percent" if match["percent"] else "number", f"{amount.normalize():f}"


def is_other(one: Statement, two: Statement) -> bool:
    """Whether two statements are about the same thing but give another value."""
    if one.kind != two.kind or one.passage.document.path == two.passage.document.path:
        return False
    if one.kind == "date":  # Without a year, only the day and month count.
        short = not (one.value[0] != "-" and two.value[0] != "-")
        return one.value[-5:] != two.value[-5:] if short else one.value != two.value
    return one.value != two.value


def is_about_same(one: Statement, two: Statement, projects: dict[int, set[str]]) -> bool:
    first, second = one.passage, two.passage
    mine = projects.get(first.document.id, set())
    other = projects.get(second.document.id, set())
    if mine and other and not mine & other:
        return False  # The budgets of two projects may differ, of course.
    if not one.about & two.about:
        return False
    # A word that only one side has must be clear from the heading or project of the other side.
    clear_one = stems(f"{first.heading} {' '.join(mine)}")
    clear_two = stems(f"{second.heading} {' '.join(other)}")
    if not (two.about - one.about <= clear_one and one.about - two.about <= clear_two):
        return False
    return len(one.about | two.about) >= 2 or bool(mine & other)


class Contradictions:
    def __init__(self, store: DocumentStore, index: Index, retrieval: Retrieval) -> None:
        self.store, self._index, self._retrieval = store, index, retrieval

    def _projects(self, choice: Choice) -> dict[int, set[str]]:
        found: dict[int, set[str]] = {}
        for kind, name, document in self._index.names(choice):
            if kind == "project":
                short = name.lower().removeprefix("project ").removesuffix(" project")
                found.setdefault(document.id, set()).add(short)
        return found

    async def look_in(self, paths: Sequence[str]) -> None:
        """Compare the statements of changed files with all others. Nothing leaves the computer."""
        choice = await self._retrieval.choice()
        for found in await asyncio.to_thread(self._look, set(paths), choice):
            await self.store.add_contradiction(found)
        await self.all()

    def _look(self, paths: set[str], choice: Choice) -> list[Contradiction]:
        projects = self._projects(choice)
        found: dict[str, Contradiction] = {}
        counted = 0
        for document in self._index.documents():
            if document.path not in paths or document.folder_id not in choice.folder_ids:
                continue
            for passage in self._index.of_document(document.id):
                for one in statements(passage):
                    counted += 1
                    if counted > MOST_STATEMENTS:
                        return [*found.values()]
                    others = self._index.in_text(one.words, choice, 30)
                    if item := _compare(one, others, projects, "indexing"):
                        found[item.key] = item
        return [*found.values()]

    async def among(self, passages: Sequence[Found]) -> list[Contradiction]:
        """Compare the passages that were found for a question with each other."""
        choice = await self._retrieval.choice()
        projects = await asyncio.to_thread(self._projects, choice)
        found: dict[str, Contradiction] = {}
        for passage in passages:
            for one in statements(passage):
                if item := _compare(one, passages, projects, "answering"):
                    found[item.key] = item
        return await self.keep([*found.values()])

    async def against(self, text: str) -> list[Side]:
        """List what documents say against a statement that is not from a document."""
        document = Document(UUID(int=0), "", "", "text", 0, 0)
        passage = Found(0, UUID(int=0), 0, "", "", text, "", document)
        choice, found = await self._retrieval.choice(), list[Found]()
        ones = [*statements(passage)]
        for one in ones:
            found += await asyncio.to_thread(self._index.in_text, one.words, choice, 30)
        there = await self._retrieval.allowed(found)
        projects = await asyncio.to_thread(self._projects, choice) if there else {}
        return [
            _side(other, two.quote, two.shown)
            for one in ones
            for other in there
            for two in statements(other)
            if is_other(one, two) and is_about_same(one, two, projects)
        ]

    async def keep(self, found: Sequence[Contradiction]) -> list[Contradiction]:
        """Save them, and return them with what the user has decided before."""
        for item in found:
            await self.store.add_contradiction(item)
        keys = {item.key for item in found}
        return [item for item in await self.store.contradictions() if item.key in keys]

    async def all(self) -> list[Contradiction]:
        """List all that still hold. One goes away when a file no longer says its part."""
        gate_passes = self._retrieval.allowed
        documents = {item.path: item for item in await asyncio.to_thread(self._index.documents)}
        kept, gone = list[Contradiction](), list[UUID]()
        for item in await self.store.contradictions():
            sides = []
            for side in item.sides:
                same = await asyncio.to_thread(self._index.with_key, UUID(side.passage))
                if not same and side.path in documents:
                    same = await asyncio.to_thread(self._index.of_document, documents[side.path].id)
                same = [found for found in same if side.quote in found.text]
                same.sort(key=lambda found: found.document.path != side.path)
                if there := await gate_passes(same[:5]):
                    sides.append(_side(there[0], side.quote, side.value))
            if len(sides) == len(item.sides):
                kept.append(replace(item, sides=sides))
            else:
                gone.append(item.id)
        if gone:
            await self.store.remove_contradictions(gone)
        return kept


def _compare(
    one: Statement, others: Sequence[Found], projects: dict[int, set[str]], found_by: Finder
) -> Contradiction | None:
    values = {one.value: one}
    for passage in others:
        for two in statements(passage):
            if not is_other(one, two) or not is_about_same(one, two, projects):
                continue
            known = values.get(two.value)
            if known is None or known.passage.document.stamp < two.passage.document.stamp:
                values[two.value] = two
    if len(values) < 2:
        return None
    sides = [_side(item.passage, item.quote, item.shown) for item in values.values()]
    names = projects.get(one.passage.document.id, set())
    about = [word.strip('"') for word in one.words.split()]
    first = [word for word in sorted(names) if word not in about] if len(names) == 1 else []
    topic = " ".join([*first, *about])
    return make(topic[:1].upper() + topic[1:], sides, found_by)


def make(topic: str, sides: Sequence[Side], found_by: Finder) -> Contradiction:
    """The key comes from the quotes. So a renamed file keeps what the user has decided."""
    newest = sorted(sides, key=lambda side: side.changed_at, reverse=True)[:MOST_SIDES]
    quotes = sorted({" ".join(side.quote.lower().split()) for side in newest})
    key = sha256("\n".join(quotes).encode()).hexdigest()
    return Contradiction(key, topic[:200], newest, found_by, uuid7(), datetime.now(UTC))


def _side(passage: Found, quote: str, value: str) -> Side:
    document = passage.document
    return Side(
        document.path,
        document.name,
        passage.place,
        quote,
        value,
        changed_at(passage).isoformat(),
        str(passage.key),
    )


def side_of(passage: Found, quote: str, value: str) -> Side:
    """Take the whole sentence around a quote, so that everybody quotes the same thing."""
    parts = passage.text.split("\n")
    if passage.document.kind != "table":
        parts = [sentence for line in parts for sentence in sentences(line)]
    whole = next((part for part in parts if quote in part), quote)
    return _side(passage, whole, value)
