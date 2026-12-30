"""Finds the passages that fit a question, and can say why each one is where it is.

1. Search by words: SQLite's FTS5 finds passages with the words of the question, also in another
   form, such as "approved" for "approves".
2. Search by meaning: a small local model finds passages about the same thing in other words.
3. Both lists are merged. A passage counts more, the higher it is, and most if it is in both.
4. The best ones are ranked again with a closer look at each. This is where the reasons come from.
"""

import asyncio
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from app.repositories.index import Choice, Document, Found, Vectors
from app.services.knowledge import Knowledge, is_inside
from app.services.safety import Safety
from app.services.shield import cut_orders

METHOD = "words + meaning, ranking 1"
"""Give it a new name with each change of the numbers below. The quality screen shows it."""
FROM_EACH = 40
MERGE = 60  # The usual number for this way of merging. It keeps the first places from dominating.
WEIGHTS = {"meaning": 0.45, "words": 0.3, "title": 0.1, "exact": 0.1, "newer": 0.05}
MOST_OF_ONE_FILE = 3
ENOUGH = 0.35
"""A passage fits if its meaning or its share of the words reaches this, or if it has some of
both. All others have nothing to do with the question, and finding nothing is better."""
SOME_MEANING, SOME_WORDS = 0.2, 0.15

# Python does not count the vowel signs of Hindi, Arabic or Thai as part of a word. They are.
LETTER = r"[\w\u0300-\u036f\u064b-\u065f\u0900-\u0963\u0966-\u0dff\u0e00-\u0eff]"

STOP_WORDS = set(
    "a about above after again all also am an and any are as at be been before being between both "
    "but by can could did do does doing for from had has have having he her here hers him his how "
    "i if in into is it its just many may me more most much my no not now of off on once only or "
    "other our out over own please same say says she should show so some such tell than that the "
    "their them then there these they this those through to too under until up us very was we "
    "were what when where which while who whom whose why will with would you your".split()
)


@dataclass(frozen=True)
class Hit:
    passage: Found
    score: float
    """From 0 to 1."""
    parts: dict[str, float]
    """How much each reason adds to the score."""
    words: list[str]
    """The words of the question that are in the passage."""
    meaning: float | None
    by: tuple[str, ...]
    """Which of the two searches found it."""
    copies: list[str] = field(default_factory=list)
    """Other files with exactly the same passage."""


class Retrieval:
    def __init__(self, knowledge: Knowledge, safety: Safety | None = None) -> None:
        self._knowledge, self._safety = knowledge, safety
        self.index = knowledge.index

    @property
    def has_meaning(self) -> bool:
        return self._knowledge.meaning.is_ready

    async def choice(self, kinds: Sequence[str] = (), since: datetime | None = None) -> Choice:
        """Name what may be searched now. The gate and the rules decide, not the index."""
        gate = await self._knowledge.files.gate()
        folders = await self._knowledge.store.folders()
        allowed = [folder.id for folder in folders if is_inside(gate, str(folder.path))]
        closed = list[int]()
        if self._safety and self._safety.limits_files():
            documents = await asyncio.to_thread(self.index.documents)
            verdicts = await self._safety.sort_files([item.path for item in documents])
            closed = [d.id for d in documents if verdicts[d.path].decision != "allow"]
        return Choice(allowed, kinds, int(since.timestamp() * 1e9) if since else 0, closed)

    async def find(self, question: str, choice: Choice, limit: int = 8) -> list[Hit]:
        """Return the best passages. Files that have changed since are read again first."""
        hits = await self._find(question, choice, limit)
        if hits and await self.refresh([hit.passage for hit in hits]):
            hits = await self._find(question, choice, limit)
        if self._safety and choice.without:
            await self._look_at_closed(question, choice)
        clean = await self.shield([hit.passage for hit in hits])
        return [replace(hit, passage=new) for hit, new in zip(hits, clean, strict=True)]

    async def _look_at_closed(self, question: str, choice: Choice) -> None:
        """See if closed files would fit. Only then is the user told or asked about them."""
        assert self._safety
        closed = replace(choice, without=(), only=choice.without)
        words = any_of(content_words(question))
        ids = await asyncio.to_thread(self.index.by_words, words, closed, FROM_EACH)
        found = await asyncio.to_thread(self.index.passages, ids)
        paths = {hit.passage.document.path for hit in rank(question, found, {})}
        verdicts = await self._safety.sort_files(paths)
        await self._safety.closed_files(verdicts)

    def closed_now(self) -> str:
        """Tell an assistant that there is more, but that it may not read it."""
        closed = self._safety.now.closed if self._safety and self._safety.now else set()
        if not closed:
            return ""
        return (
            f"{len(closed)} more files may fit, but a rule of the user does not let you read them. "
            "Tell the user. If the rule asks first, the question is on their screen."
        )

    async def shield(self, passages: Sequence[Found]) -> list[Found]:
        """Make passages ready for an assistant: orders in them are cut out, and the user is told.

        If the user reads their own files, nothing is changed.
        """
        if self._safety is None or self._safety.now is None:
            return [*passages]
        clean = []
        for found in passages:
            text, orders = cut_orders(found.text)
            heading, more = cut_orders(found.heading)
            await self._safety.found_orders([*orders, *more], found.document.name)
            clean.append(replace(found, text=text, heading=heading))
        await self._safety.have_read({found.document.path for found in passages})
        return clean

    async def allowed(self, passages: Sequence[Found]) -> list[Found]:
        """Leave out what does not pass the gate at this moment."""
        paths = await self.allowed_paths([found.document.path for found in passages])
        return [found for found in passages if found.document.path in paths]

    async def allowed_paths(self, paths: Sequence[str]) -> set[str]:
        gate = await self._knowledge.files.gate()
        there = {path for path in set(paths) if is_inside(gate, path)}
        if self._safety is None:
            return there
        verdicts = await self._safety.sort_files(there)
        return {path for path in there if verdicts[path].decision == "allow"}

    async def refresh(self, passages: Sequence[Found]) -> bool:
        """Read files again that have changed since. Return whether any had."""
        return await self.refresh_documents([found.document for found in passages])

    async def refresh_documents(self, documents: Sequence[Document]) -> bool:
        return await self._knowledge.refresh(documents)

    async def _find(self, question: str, choice: Choice, limit: int) -> list[Hit]:
        index, meaning = self.index, self._knowledge.meaning
        if not choice.folder_ids:
            return []
        words = content_words(question)
        by_words = await asyncio.to_thread(index.by_words, any_of(words), choice, FROM_EACH)
        vectors = await asyncio.to_thread(meaning.read, [question])
        near: list[tuple[int, float]] = []
        if vectors is not None:
            near = await asyncio.to_thread(index.by_meaning, vectors[0], choice, FROM_EACH)
        merged: dict[int, float] = {}
        for ids in (by_words, [number for number, _ in near]):
            for place, number in enumerate(ids, 1):
                merged[number] = merged.get(number, 0) + 1 / (MERGE + place)
        best = sorted(merged, key=lambda number: -merged[number])[:FROM_EACH]
        found = await self.allowed(await asyncio.to_thread(index.passages, best))
        close = dict(near)
        if vectors is not None:
            missing = [item.id for item in found if item.id not in close]
            more = await asyncio.to_thread(index.vectors_of, missing)
            close |= {number: _dot(vector, vectors[0]) for number, vector in more.items()}
        hits = rank(question, found, close)
        for place, hit in enumerate(hits):
            by: tuple[str, ...] = ("words",) if hit.passage.id in by_words else ()
            by += ("meaning",) if hit.passage.id in {number for number, _ in near} else ()
            hits[place] = replace(hit, by=by)
        return _spread(hits, limit)


def content_words(text: str) -> list[str]:
    """The words that say what the text is about, each one once."""
    words = re.findall(rf"{LETTER}(?:[{LETTER[1:-1]}'’.,-]*{LETTER})?", text.lower())
    kept = [word for word in words if word not in STOP_WORDS]
    return [*dict.fromkeys(kept or words)]


def any_of(words: Sequence[str]) -> str:
    """Write the words as a search of FTS5. The quotes make every sign plain text."""
    return " OR ".join(f'"{word}"' for word in words)


def stem(word: str) -> str:
    """Cut the usual English endings, so that "budgets" and "budgeted" count as "budget"."""
    word = word.lower().removesuffix("'s").removesuffix("’s")
    for ending in ("ings", "ing", "edly", "ed", "ies", "es", "s", "ly"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            word = word[: -len(ending)]
            return word + "y" if ending == "ies" else word
    return word


def stems(text: str) -> set[str]:
    return {stem(word) for word in re.findall(rf"{LETTER}[{LETTER[1:-1]}'’]*", text.lower())}


def rank(question: str, found: Sequence[Found], close: dict[int, float]) -> list[Hit]:
    """Take a closer look at each passage. A rare word of the question counts more."""
    asked = {stem(word): word for word in content_words(question)}
    texts = {item.id: stems(f"{item.heading} {item.text}") for item in found}
    names = {item.id: stems(f"{item.document.name} {item.heading}") for item in found}
    rarity = {
        word: math.log(1 + len(found) / (1 + sum(word in there for there in texts.values())))
        for word in asked
    }
    whole = sum(rarity.values()) or 1
    phrases = [part.lower() for part in re.findall(r"[“\"]([^”\"]+)[”\"]", question)]
    phrases += [f"{a} {b}" for a, b in zip([*asked.values()], [*asked.values()][1:], strict=False)]
    times = sorted({item.document.stamp for item in found})
    hits = []
    for item in found:
        there = texts[item.id] | names[item.id]
        shared = [word for word in asked if word in there]
        meaning = close.get(item.id)
        plain = f"{item.heading} {item.text}".lower()
        looks = {
            "words": sum(rarity[word] for word in shared) / whole,
            "title": len(names[item.id] & asked.keys()) / max(len(asked), 1),
            "exact": sum(part in plain for part in phrases) / max(len(phrases), 1),
            "newer": times.index(item.document.stamp) / max(len(times) - 1, 1),
        }
        weights = dict(WEIGHTS)
        if meaning is None:  # Without the model, the words have to do its work.
            weights["words"] += weights.pop("meaning")
        else:
            looks["meaning"] = max(0.0, min(1.0, meaning * 1.25))
        has_both = (meaning or 0) >= SOME_MEANING and looks["words"] >= SOME_WORDS
        if max(meaning or 0, looks["words"]) < ENOUGH and not has_both:
            continue
        parts = {name: round(weights[name] * looks[name], 4) for name in weights}
        shown = [asked[word] for word in shared]
        hits.append(Hit(item, round(sum(parts.values()), 4), parts, shown, meaning, ()))
    return sorted(hits, key=lambda hit: (-hit.score, hit.passage.id))


def _spread(hits: list[Hit], limit: int) -> list[Hit]:
    """Show the same text once, and not too much of one file, so that others are seen too."""
    chosen: dict[str, Hit] = {}
    of_file: dict[int, int] = {}
    for hit in hits:
        digest, document = hit.passage.digest, hit.passage.document
        if digest in chosen:
            known = chosen[digest]
            if document.path not in (known.passage.document.path, *known.copies):
                known.copies.append(document.path)
        elif len(chosen) < limit and of_file.get(document.id, 0) < MOST_OF_ONE_FILE:
            chosen[digest] = replace(hit, copies=[])
            of_file[document.id] = of_file.get(document.id, 0) + 1
    return [*chosen.values()]


def explain(hits: Sequence[Hit], place: int) -> str:
    """Say in words why a passage is at its place, compared with the next one."""
    hit = hits[place]
    how = {
        ("words", "meaning"): "Found by its words and by its meaning",
        ("words",): "Found by its words",
        ("meaning",): "Found by its meaning",
    }.get(hit.by, "Found")
    reasons = []
    if hit.words:
        reasons.append("it mentions " + ", ".join(f"“{word}”" for word in hit.words[:4]))
    if (hit.meaning or 0) >= 0.5:
        reasons.append("it is about the same thing as the question")
    if hit.parts["title"] > 0:
        reasons.append("the name of the file or its heading fits")
    if place + 1 < len(hits):
        other = hits[place + 1]
        if hit.passage.document.stamp > other.passage.document.stamp:
            reasons.append("it is newer than the next one")
    why = f", because {_listed(reasons)}" if reasons else ""
    return f"{how}. It is number {place + 1} of {len(hits)}{why}."


def _listed(parts: Sequence[str]) -> str:
    return " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))


def changed_at(found: Found) -> datetime:
    return datetime.fromtimestamp(found.document.stamp / 1e9, UTC)


def _dot(one: Vectors, other: Vectors) -> float:
    return float(one @ other)
