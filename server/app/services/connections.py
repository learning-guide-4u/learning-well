"""Finds out who worked with whom on which project, only from sentences and tables that say so.

Lumi first collects names where a document states them clearly, such as "Team: Ana, Ben" or a
column "Owner". Then it looks for passages in which these names stand together. So each connection
comes with its proof, and no name is guessed from a capital letter alone.
"""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PureWindowsPath

from app.repositories.index import Choice, Found, Index, Passage, Table

MOST_NAMES = 300
MOST_PROOFS = 40

_NAME = r"[^\W\d_a-z][\w'’-]+(?: [^\W\d_a-z][\w'’.-]*){0,3}"
_PEOPLE_LINE = re.compile(
    r"^\W*(?:project |core )?(?:team|attendees|participants|present|people|members|authors?|owner|"
    r"lead|manager|prepared by|written by|reviewers?|contacts?)(?: members)?\W*[:–-]\W*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)
_PROJECT_LINE = re.compile(r"^\W*project(?: name)?\W*:\W*(.+)$", re.IGNORECASE | re.MULTILINE)
_PROJECT = re.compile(rf"\b(?:Project ({_NAME})|({_NAME}) project)\b")
_WORKED = re.compile(
    rf"({_NAME}(?:(?:, | and |, and ){_NAME})*) (?:has |have |had )?(?:both |also |jointly )?"
    r"(?:work(?:s|ed)?|collaborat(?:es?|ed)|co-?wrote|leads?|led|manage[sd]?|join(?:s|ed)?|"
    r"built|wrote|designed|reviewed) "
)
_PERSON_COLUMN = re.compile(
    r"\b(name|person|people|owner|lead|manager|employee|member|author|assignee|contact|who)\b", re.I
)
_PROJECT_COLUMN = re.compile(r"\b(project|programme|program)\b", re.I)
# Words with a capital letter that are not names of people.
_NOT_NAMES = set(
    "The This That These Those A An And But Or If In On At For From With We They He She It I You "
    "Our Their His Her My Your All Both Team Project Everyone Nobody Someone Who What When Where "
    "Why How Yes No None Not Also Then After Before Monday Tuesday Wednesday Thursday Friday "
    "Saturday Sunday January February March April May June July August September October November "
    "December Total Budget Draft Final Report Summary Status Date Notes Next Week".split()
)


@dataclass(frozen=True)
class Proof:
    """A passage in which the names stand together."""

    passage: Found
    people: list[str]
    projects: list[str]


def find_names(
    path: str, passages: Sequence[Passage], tables: Sequence[Table]
) -> list[tuple[str, str]]:
    """Collect the people and projects that a document states clearly."""
    people: dict[str, None] = {}
    projects: dict[str, None] = {}
    parts = PureWindowsPath(path).parts
    for before, part in zip(parts, parts[1:-1], strict=False):
        if before.lower() == "projects":
            projects[part.replace("-", " ").replace("_", " ").title()] = None
    for passage in passages:
        text = f"{passage.heading}\n{passage.text}"
        for line in _PEOPLE_LINE.findall(text):
            people |= dict.fromkeys(_split_names(line))
        for line in _WORKED.findall(text):
            names = _split_names(line)
            if len(names) > 1 or " " in line:  # One word alone could be a place.
                people |= dict.fromkeys(names)
        for line in _PROJECT_LINE.findall(text):
            projects |= dict.fromkeys(filter(None, [_clean(re.split(r"[,;.(]", line)[0])]))
        for first, second in _PROJECT.findall(text):
            projects |= dict.fromkeys(filter(None, [_clean(first or second)]))
    for table in tables:
        for place, column in enumerate(table.columns):
            cells = [row[place] for row in table.rows if row[place]]
            if _PROJECT_COLUMN.search(column):
                projects |= dict.fromkeys(filter(None, map(_clean, cells)))
            elif _PERSON_COLUMN.search(column) and not re.search("file|item|product", column, re.I):
                people |= dict.fromkeys(name for cell in cells for name in _split_names(cell))
    for project in projects:
        people.pop(project, None)
    return [
        *(("person", name) for name in [*people][:MOST_NAMES]),
        *(("project", name) for name in [*projects][:MOST_NAMES]),
    ]


def _split_names(line: str) -> list[str]:
    parts = re.split(r"[,;/&|]| and | und |\t", re.sub(r"\([^)]*\)", "", line))
    return [name for name in map(_clean, parts) if name]


def _clean(text: str) -> str:
    words = text.strip(" .*_:-–\"'“”").split()
    while words and words[0] in _NOT_NAMES:
        words.pop(0)
    name = " ".join(words)
    is_name = re.fullmatch(_NAME, name) and not set(words) & _NOT_NAMES and len(name) <= 60
    return name if is_name else ""


_TOGETHER = re.compile(r"\b(work|collaborat|co-?operat|team|together|project|with whom)", re.I)


class Connections:
    """Looks up the names in the index at the moment of the question, so it is always up to date."""

    def __init__(self, index: Index) -> None:
        self._index = index

    def about(self, question: str, choice: Choice) -> tuple[list[Proof], list[str]]:
        """Find the proofs that fit a question. Return them with all people that are known."""
        people, projects = dict[str, None](), dict[str, None]()
        for kind, name, _ in self._index.names(choice):
            (people if kind == "person" else projects)[name] = None
        people = _without_first_names(people)
        spellings = _spellings(people)
        meant = {
            name
            for name in [*people, *projects]
            if any(
                _has(question.lower(), spelling.lower()) for spelling in spellings.get(name, [name])
            )
        }
        if not meant and not _TOGETHER.search(question):
            return [], [*people]
        proofs: dict[int, Proof] = {}
        for person in [name for name in people if name in meant] or [*people]:
            words = " OR ".join(f'"{name}"' for name in spellings[person])
            for passage in self._index.in_text(words, choice, 100):
                if passage.id not in proofs and (
                    proof := self._proof(passage, people, projects, spellings)
                ):
                    proofs[passage.id] = proof
        fitting = [proof for proof in proofs.values() if meant <= {*proof.people, *proof.projects}]
        # If no passage names everything, each part of the question gets its own proofs.
        chosen = fitting or [p for p in proofs.values() if meant & {*p.people, *p.projects}]
        chosen = chosen or ([] if meant else [*proofs.values()])
        return sorted(chosen, key=lambda p: -len(p.people))[:MOST_PROOFS], [*people]

    @staticmethod
    def _proof(
        passage: Found,
        people: Iterable[str],
        projects: Iterable[str],
        spellings: dict[str, list[str]],
    ) -> Proof | None:
        text = f"{passage.heading}\n{passage.text}"

        def named(part: str) -> list[str]:
            return [p for p in people if any(_has(part, name) for name in spellings[p])]

        there = named(text)
        if passage.document.kind == "table":  # Two rows of a table have nothing to do together.
            rows = [found for row in passage.text.split("\n") if len(found := named(row)) > 1]
            there = max(rows, key=len, default=there[:1])
        where = f"{passage.document.path}\n{text}".replace("-", " ").replace("_", " ")
        found = [name for name in projects if _has(where.lower(), name.lower())]
        # One person alone still counts if the passage names the project.
        return Proof(passage, there, found) if len(there) > 1 or (there and found) else None


def _without_first_names(people: Iterable[str]) -> dict[str, None]:
    """ "Ana" and "Ana Rao" are one person, if there is no other Ana with a full name."""
    full = Counter(person.split()[0] for person in people if " " in person)
    return {person: None for person in people if " " in person or full[person] != 1}


def _spellings(people: Iterable[str]) -> dict[str, list[str]]:
    """A first name alone means a person only if no other person has the same one."""
    first = Counter(person.split()[0] for person in people)
    return {
        person: [person, name] if first[name := person.split()[0]] == 1 else [person]
        for person in people
    }


def _has(text: str, name: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None
