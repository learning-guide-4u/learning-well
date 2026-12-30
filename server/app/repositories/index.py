"""The index of the user's documents: passages, their words, their meaning, and the tables.

It is a database file of its own, next to the user's data. Everything in it was read from files and
can be read again, so a damaged index is no loss: Lumi repairs it or builds a new one.
"""

import json
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import astuple, dataclass, field, fields, replace
from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import UUID, uuid5

import numpy as np
from numpy.typing import NDArray

from app.core.errors import LumiError

INDEX_NAME = "index.db"
VERSION = 1
"""Goes up when the structure or a reader changes. Lumi then builds the index anew."""
VECTOR_SIZE = 384
PASSAGE_IDS = UUID("5b1f8d1e-3c57-4e0b-9a55-0c9a2f6f7f11")
_DAMAGED = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)

type Vectors = NDArray[np.float32]

STRUCTURE = f"""
CREATE TABLE documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, folder_id TEXT NOT NULL, path TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL, stamp INTEGER NOT NULL,
    digest TEXT NOT NULL, problem TEXT NOT NULL, remark TEXT NOT NULL, passages INTEGER NOT NULL,
    run_id TEXT NOT NULL
);
CREATE INDEX documents_by_folder ON documents (folder_id);
CREATE INDEX documents_by_digest ON documents (digest);
CREATE TABLE passages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    key TEXT NOT NULL, number INTEGER NOT NULL, heading TEXT NOT NULL, place TEXT NOT NULL,
    text TEXT NOT NULL, digest TEXT NOT NULL, vector BLOB
);
CREATE INDEX passages_by_document ON passages (document_id, number);
CREATE INDEX passages_by_key ON passages (key);
CREATE INDEX passages_by_digest ON passages (digest);
CREATE TABLE tables (
    document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE, content TEXT NOT NULL
);
CREATE INDEX tables_by_document ON tables (document_id);
CREATE TABLE names (
    document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    kind TEXT NOT NULL, name TEXT NOT NULL
);
CREATE INDEX names_by_document ON names (document_id);
CREATE TABLE runs (
    id TEXT PRIMARY KEY, folder_id TEXT NOT NULL, is_repair INTEGER NOT NULL,
    started_at TEXT NOT NULL, finished_at TEXT, done INTEGER NOT NULL, total INTEGER NOT NULL,
    changed INTEGER NOT NULL, unchanged INTEGER NOT NULL, moved INTEGER NOT NULL,
    removed INTEGER NOT NULL, failed INTEGER NOT NULL, other INTEGER NOT NULL,
    resumed_from INTEGER NOT NULL
);
CREATE VIRTUAL TABLE words USING fts5(
    name, heading, text, content='', contentless_delete=1,
    tokenize="porter unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'"
);
PRAGMA user_version = {VERSION};
"""


class IndexDamagedError(LumiError):
    def __init__(self) -> None:
        super().__init__("The index is damaged. Repair it on the Documents screen.")


@dataclass(frozen=True)
class Passage:
    text: str
    place: str
    """Where it is, such as "page 4"."""
    heading: str = ""


@dataclass
class Table:
    name: str
    """The name of the sheet. A CSV file has none."""
    columns: list[str]
    rows: list[list[str]]
    numbers: list[int]
    """Which row of the file each one is."""
    remarks: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Document:
    """A file as it was when Lumi read it."""

    folder_id: UUID
    path: str
    name: str
    kind: str
    size: int
    stamp: int
    """When it was last changed, as the disk tells it."""
    digest: str = ""
    problem: str = ""
    """Why it could not be read. Then it has no passages."""
    remark: str = ""
    passages: int = 0
    run_id: str = ""
    id: int = 0


@dataclass(frozen=True)
class Found:
    """A passage with the document that it comes from."""

    id: int
    key: UUID
    """Made from the content of the file, so it stays the same if the file is only renamed."""
    number: int
    heading: str
    place: str
    text: str
    digest: str
    document: Document


@dataclass
class Run:
    """What came out of going through a folder once."""

    id: str
    folder_id: UUID
    is_repair: bool
    started_at: str
    finished_at: str | None = None
    done: int = 0
    total: int = 0
    changed: int = 0
    unchanged: int = 0
    moved: int = 0
    removed: int = 0
    failed: int = 0
    other: int = 0
    """Files of a kind that holds no text, such as photos."""
    resumed_from: int = 0
    """How many files were done when it was interrupted."""


@dataclass(frozen=True)
class Damage:
    is_unusable: bool = False
    words: bool = False
    """The list of words does not fit the passages."""
    documents: list[int] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.is_unusable or self.words or bool(self.documents)


@dataclass(frozen=True)
class Choice:
    """Which documents count for a search."""

    folder_ids: Sequence[UUID]
    kinds: Sequence[str] = ()
    since: int = 0
    """Only files that were changed after this, in the unit of the disk."""
    without: Sequence[int] = ()
    """Documents that a rule closes for the assistant that asks."""
    only: Sequence[int] = ()


_DOCUMENT = ", ".join(item.name for item in fields(Document))
_FOUND = "p.id, p.key, p.number, p.heading, p.place, p.text, p.digest, " + ", ".join(
    f"d.{item.name}" for item in fields(Document)
)


class Index:
    """All methods wait for the disk, so they are called in a thread."""

    def __init__(self, folder: Path) -> None:
        self.file = folder / INDEX_NAME
        self._changes = 0
        self._loaded: tuple[int, Any] = (-1, None)
        self._loading = Lock()

    @contextmanager
    def _use(self) -> Iterator[sqlite3.Connection]:
        """Open the index for one step. Everything in the step is saved together, or nothing."""
        database = sqlite3.connect(self.file, timeout=30, isolation_level=None)
        try:
            database.execute("PRAGMA journal_mode = WAL")
            # A power cut may take back the last steps, but never damages the file. Lumi then only
            # has to read a few files again, so it need not wait for the disk each time.
            database.execute("PRAGMA synchronous = NORMAL")
            database.execute("PRAGMA foreign_keys = ON")
            database.execute("PRAGMA secure_delete = ON")
            database.execute("BEGIN IMMEDIATE")
            [version] = database.execute("PRAGMA user_version").fetchone()
            if version != VERSION:
                _build(database)
            yield database
            database.execute("COMMIT")
        except sqlite3.DatabaseError as error:
            if (getattr(error, "sqlite_errorcode", 0) & 0xFF) in _DAMAGED:
                raise IndexDamagedError from error
            raise
        finally:
            database.close()  # What was not committed is taken back.

    def delete(self) -> None:
        """Throw the index away. The next step starts a new one."""
        for ending in ("", "-wal", "-shm"):
            for tries_left in reversed(range(30)):
                try:
                    Path(f"{self.file}{ending}").unlink(missing_ok=True)
                    break
                except PermissionError:  # Somebody is reading it at this moment.
                    if not tries_left:
                        raise
                    time.sleep(0.1)
        self._changes += 1

    # Documents

    def documents(self, folder_id: UUID | None = None) -> list[Document]:
        chosen = "" if folder_id is None else "WHERE folder_id = ?"
        values = [] if folder_id is None else [str(folder_id)]
        with self._use() as database:
            rows = database.execute(f"SELECT {_DOCUMENT} FROM documents {chosen}", values)
            return [_document(row) for row in rows]

    def save(
        self,
        document: Document,
        passages: Sequence[Passage],
        tables: Sequence[Table],
        names: Sequence[tuple[str, str]],
        run: Run | None,
    ) -> None:
        """Replace what was known about a file. It is saved together with the state of the run.

        A text that is in the index already keeps its numbers, so after a small change to a long
        file only little has to be worked out.
        """
        with self._use() as database:
            known = {
                digest: _known_vector(database, digest)
                for digest in {text_digest(passage.text) for passage in passages}
            }
            _remove(database, "path = ?", document.path)
            values = astuple(replace(document, passages=len(passages)))[:-1]
            marks = ", ".join("?" * len(values))
            columns = _DOCUMENT.removesuffix(", id")
            number = database.execute(
                f"INSERT INTO documents ({columns}) VALUES ({marks})", [_plain(v) for v in values]
            ).lastrowid
            for place, passage in enumerate(passages):
                key = uuid5(PASSAGE_IDS, f"{document.digest} {place}")
                digest = text_digest(passage.text)
                values = (number, str(key), place, passage.heading, passage.place, passage.text)
                database.execute(
                    "INSERT INTO passages (document_id, key, number, heading, place, text, digest, "
                    "vector) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (*values, digest, known[digest]),
                )
            _add_words(database, number)
            database.executemany(
                "INSERT INTO tables VALUES (?, ?)",
                [(number, json.dumps(vars(table), ensure_ascii=False)) for table in tables],
            )
            database.executemany(
                "INSERT INTO names VALUES (?, ?, ?)", [(number, *name) for name in names]
            )
            _save_run(database, run)
        self._changes += 1

    def change(self, old: Document, new: Document, run: Run | None) -> None:
        """The content is the same, but the file has a new name, place, time or state."""
        with self._use() as database:
            _remove(database, "path = ? AND id != ?", new.path, old.id)
            values = [_plain(value) for value in astuple(new)[:-1]]
            columns = ", ".join(f"{item.name} = ?" for item in fields(Document)[:-1])
            database.execute(f"UPDATE documents SET {columns} WHERE id = ?", [*values, old.id])
            if new.name != old.name:
                database.execute(f"DELETE FROM words WHERE rowid IN ({_OF_DOCUMENT})", [old.id])
                _add_words(database, old.id)
            _save_run(database, run)
        self._changes += 1

    def remove(self, paths: Sequence[str], run: Run | None = None) -> None:
        with self._use() as database:
            for path in paths:
                _remove(database, "path = ?", path)
            _save_run(database, run)
        self._changes += 1

    def keep_folders(self, folder_ids: Sequence[UUID]) -> None:
        """Remove everything that belongs to no folder in this list."""
        marks = ", ".join("?" * len(folder_ids))
        names = [str(folder_id) for folder_id in folder_ids]
        with self._use() as database:
            _remove(database, f"folder_id NOT IN ({marks})", *names)
            database.execute(f"DELETE FROM runs WHERE folder_id NOT IN ({marks})", names)
            # Until now the words are only marked as deleted. This takes them out of the file.
            database.execute("INSERT INTO words (words) VALUES ('optimize')")
        self._changes += 1

    def take_over(self, folder_id: UUID, old: Sequence[UUID]) -> None:
        """A larger folder was added, so it gets the documents of the folders inside it."""
        with self._use() as database:
            for item in old:
                database.execute(
                    "UPDATE documents SET folder_id = ? WHERE folder_id = ?",
                    (str(folder_id), str(item)),
                )

    # Runs

    def save_run(self, run: Run) -> None:
        with self._use() as database:
            _save_run(database, run)

    def runs(self) -> dict[UUID, Run]:
        """Return the last run of each folder."""
        with self._use() as database:
            rows = database.execute("SELECT * FROM runs ORDER BY started_at").fetchall()
        return {UUID(row[1]): Run(row[0], UUID(row[1]), bool(row[2]), *row[3:]) for row in rows}

    # Search

    def by_words(self, words: str, choice: Choice, limit: int) -> list[int]:
        """Return the passages that hold any of the words, the best first."""
        if not words:
            return []
        where, values = _where(choice)
        with self._use() as database:
            rows = database.execute(
                "SELECT p.id FROM (SELECT rowid, bm25(words, 4.0, 2.0, 1.0) AS score FROM words "
                "WHERE words MATCH ? LIMIT -1) w JOIN passages p ON p.id = w.rowid "
                f"JOIN documents d ON d.id = p.document_id WHERE {where} "
                "ORDER BY w.score, p.id LIMIT ?",
                [words, *values, limit],
            )
            return [row[0] for row in rows]

    def by_meaning(self, vector: Vectors, choice: Choice, limit: int) -> list[tuple[int, float]]:
        """Return the passages whose meaning is closest, with how close each one is."""
        where, values = _where(choice)
        with self._use() as database:
            rows = database.execute(f"SELECT d.id FROM documents d WHERE {where}", values)
            chosen = np.array([row[0] for row in rows], dtype=np.int64)
            ids, owners, matrix = self._vectors(database)
        close = matrix @ vector
        close[~np.isin(owners, chosen)] = -1.0
        best = np.argsort(-close, kind="stable")[:limit]
        return [(int(ids[place]), float(close[place])) for place in best if close[place] > 0]

    def vectors_of(self, passage_ids: Sequence[int]) -> dict[int, Vectors]:
        with self._use() as database:
            ids, _, matrix = self._vectors(database)
        places = {int(number): place for place, number in enumerate(ids)}
        return {number: matrix[places[number]] for number in passage_ids if number in places}

    def without_vector(self, folder_id: UUID, limit: int) -> list[tuple[int, str]]:
        """List passages whose meaning is not worked out yet."""
        with self._use() as database:
            return database.execute(
                "SELECT p.id, trim(p.heading || char(10) || p.text, char(10)) FROM passages p "
                "JOIN documents d ON d.id = p.document_id "
                "WHERE d.folder_id = ? AND p.vector IS NULL ORDER BY p.id LIMIT ?",
                (str(folder_id), limit),
            ).fetchall()

    def add_vectors(self, passage_ids: Sequence[int], vectors: Vectors) -> None:
        with self._use() as database:
            database.executemany(
                "UPDATE passages SET vector = ? WHERE id = ?",
                [
                    (vector.astype(np.float16).tobytes(), number)
                    for number, vector in zip(passage_ids, vectors, strict=True)
                ],
            )
        self._changes += 1

    def _vectors(self, database: sqlite3.Connection) -> Any:
        """All vectors as one table in the memory. It is loaded again after a change."""
        with self._loading:
            changes = self._changes
            if self._loaded[0] != changes:
                rows = database.execute(
                    "SELECT id, document_id, vector FROM passages "
                    "WHERE length(vector) = ? ORDER BY id",
                    [VECTOR_SIZE * 2],
                ).fetchall()
                joined = b"".join(row[2] for row in rows)
                matrix = np.frombuffer(joined, np.float16).reshape(-1, VECTOR_SIZE)
                ids = np.array([row[0] for row in rows], dtype=np.int64)
                owners = np.array([row[1] for row in rows], dtype=np.int64)
                self._loaded = (changes, (ids, owners, matrix.astype(np.float32)))
            return self._loaded[1]

    def passages(self, passage_ids: Sequence[int]) -> list[Found]:
        """Return the passages in the order of the list."""
        marks = ", ".join("?" * len(passage_ids))
        found = {item.id: item for item in self._find(f"p.id IN ({marks})", *passage_ids)}
        return [found[number] for number in passage_ids if number in found]

    def with_key(self, key: UUID) -> list[Found]:
        """Copies of the same file have the same passages, so there can be several."""
        return self._find("p.key = ?", str(key))

    def of_document(self, document_id: int, first: int = 0, last: int = 1_000_000) -> list[Found]:
        return self._find(
            "p.document_id = ? AND p.number BETWEEN ? AND ?", document_id, first, last
        )

    def in_text(self, words: str, choice: Choice, limit: int) -> list[Found]:
        """Find passages by an exact search in the language of FTS5."""
        return self.passages(self.by_words(words, choice, limit))

    def _find(self, where: str, *values: Any) -> list[Found]:
        with self._use() as database:
            rows = database.execute(
                f"SELECT {_FOUND} FROM passages p JOIN documents d ON d.id = p.document_id "
                f"WHERE {where} ORDER BY p.document_id, p.number",
                values,
            )
            return [_found(row) for row in rows]

    def tables(self, choice: Choice) -> list[tuple[Document, Table]]:
        where, values = _where(choice)
        names = ", ".join(f"d.{item.name}" for item in fields(Document))
        with self._use() as database:
            rows = database.execute(
                f"SELECT t.content, {names} FROM tables t "
                f"JOIN documents d ON d.id = t.document_id WHERE {where} ORDER BY d.path, t.rowid",
                values,
            )
            return [(_document(row[1:]), Table(**json.loads(row[0]))) for row in rows]

    def names(self, choice: Choice) -> list[tuple[str, str, Document]]:
        """List the people and projects that the documents name, with the document of each."""
        where, values = _where(choice)
        names = ", ".join(f"d.{item.name}" for item in fields(Document))
        with self._use() as database:
            rows = database.execute(
                f"SELECT n.kind, n.name, {names} FROM names n "
                f"JOIN documents d ON d.id = n.document_id WHERE {where} ORDER BY n.rowid",
                values,
            )
            return [(row[0], row[1], _document(row[2:])) for row in rows]

    # State and repair

    def counts(self) -> dict[UUID, tuple[int, int, int, int]]:
        """Return for each folder: files, files with a problem, passages, and those that are not
        yet compared by meaning."""
        with self._use() as database:
            rows = database.execute(
                "SELECT folder_id, count(*), sum(problem != ''), sum(passages), "
                "(SELECT count(*) FROM passages p JOIN documents o ON o.id = p.document_id "
                "WHERE o.folder_id = d.folder_id AND p.vector IS NULL) "
                "FROM documents d GROUP BY folder_id"
            )
            return {UUID(row[0]): (row[1], row[2], row[3], row[4]) for row in rows}

    def check(self) -> Damage:
        """Look for damage. Each passage is compared with the short code of its text."""
        try:
            with self._use() as database:
                [state] = database.execute("PRAGMA quick_check(1)").fetchone()
                if state != "ok":
                    return Damage(is_unusable=True)
                bad = set[int]()
                counted: dict[int, int] = {}
                for owner, text, digest, size in database.execute(
                    "SELECT document_id, text, digest, length(vector) FROM passages"
                ):
                    counted[owner] = counted.get(owner, 0) + 1
                    if text_digest(text) != digest or size not in (None, VECTOR_SIZE * 2):
                        bad.add(owner)
                for owner, passages in database.execute("SELECT id, passages FROM documents"):
                    if counted.get(owner, 0) != passages:
                        bad.add(owner)
                return Damage(words=_are_words_wrong(database), documents=sorted(bad))
        except IndexDamagedError, sqlite3.DatabaseError:
            return Damage(is_unusable=True)

    def repair_words(self) -> None:
        with self._use() as database:
            database.execute("INSERT INTO words (words) VALUES ('delete-all')")
            for [number] in database.execute("SELECT id FROM documents").fetchall():
                _add_words(database, number)

    def forget_content(self, document_ids: Sequence[int]) -> None:
        """Let these files look changed, so that the next run reads them again."""
        with self._use() as database:
            for number in document_ids:
                database.execute(
                    "UPDATE documents SET stamp = 0, size = -1, digest = '' WHERE id = ?", [number]
                )


_OF_DOCUMENT = "SELECT id FROM passages WHERE document_id = ?"


def text_digest(text: str) -> str:
    return sha256(text.encode("utf-8", "replace")).hexdigest()[:24]


def _build(database: sqlite3.Connection) -> None:
    """Make an empty index. One from another version of Lumi is replaced."""
    names = database.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "AND name NOT LIKE 'words_%'"
    ).fetchall()
    database.execute("COMMIT")
    database.execute("PRAGMA foreign_keys = OFF")
    database.execute("BEGIN IMMEDIATE")
    for [name] in names:
        database.execute(f"DROP TABLE {name}")
    for command in STRUCTURE.split(";\n"):
        database.execute(command)
    database.execute("COMMIT")
    database.execute("PRAGMA foreign_keys = ON")
    database.execute("BEGIN IMMEDIATE")


def _known_vector(database: sqlite3.Connection, digest: str) -> bytes | None:
    row = database.execute(
        "SELECT vector FROM passages WHERE digest = ? AND length(vector) = ?",
        (digest, VECTOR_SIZE * 2),
    ).fetchone()
    return row[0] if row else None


def _add_words(database: sqlite3.Connection, document_id: int | None) -> None:
    database.execute(
        "INSERT INTO words (rowid, name, heading, text) SELECT p.id, d.name, p.heading, p.text "
        "FROM passages p JOIN documents d ON d.id = p.document_id WHERE d.id = ?",
        [document_id],
    )


def _remove(database: sqlite3.Connection, where: str, *values: Any) -> None:
    for [number] in database.execute(f"SELECT id FROM documents WHERE {where}", values).fetchall():
        database.execute(f"DELETE FROM words WHERE rowid IN ({_OF_DOCUMENT})", [number])
        database.execute("DELETE FROM documents WHERE id = ?", [number])


def _are_words_wrong(database: sqlite3.Connection) -> bool:
    try:
        database.execute("INSERT INTO words (words) VALUES ('integrity-check')")
    except sqlite3.DatabaseError:
        return True
    [passages] = database.execute("SELECT count(*) FROM passages").fetchone()
    [words] = database.execute("SELECT count(*) FROM words_docsize").fetchone()
    return bool(passages != words)


def _save_run(database: sqlite3.Connection, run: Run | None) -> None:
    if run:
        values = [_plain(value) for value in astuple(run)]
        marks = ", ".join("?" * len(values))
        database.execute(f"INSERT OR REPLACE INTO runs VALUES ({marks})", values)


def _where(choice: Choice) -> tuple[str, list[Any]]:
    conditions = [f"d.folder_id IN ({', '.join('?' * len(choice.folder_ids))})"]
    values: list[Any] = [str(folder_id) for folder_id in choice.folder_ids]
    if choice.kinds:
        conditions.append(f"d.kind IN ({', '.join('?' * len(choice.kinds))})")
        values += choice.kinds
    if choice.since:
        conditions.append("d.stamp >= ?")
        values.append(choice.since)
    for word, numbers in (("NOT IN", choice.without), ("IN", choice.only)):
        if numbers:
            conditions.append(f"d.id {word} (SELECT value FROM json_each(?))")
            values.append(json.dumps([*numbers]))
    return " AND ".join(conditions), values


def _plain(value: Any) -> Any:
    return str(value) if isinstance(value, UUID) else value


def _document(row: Sequence[Any]) -> Document:
    return Document(UUID(row[0]), *row[1:])


def _found(row: Sequence[Any]) -> Found:
    number, key, place, heading, where, text, digest, *document = row
    return Found(number, UUID(key), place, heading, where, text, digest, _document(document))
