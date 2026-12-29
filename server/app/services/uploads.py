"""Takes files in pieces, checks what they really are, and imports the documents in them.

The user's file may be anything, so nothing in it is trusted: its name says nothing about its
content, an archive is never unpacked to the disk, and every size is limited while reading.
"""

import asyncio
import hashlib
import io
import re
import shutil
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple
from uuid import UUID, uuid5
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, ZipInfo

from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.records import Event, Note, RecordError, Role, change_record, known_zones, new_record
from app.core.repeats import orphans
from app.repositories.records import RecordStore
from app.repositories.work import Job, Upload, UploadStatus, WorkStore
from app.services.calendar_files import read_file
from app.services.files import FileError, decode
from app.services.jobs import CannotWorkError, LiveFeed, Report
from app.services.readers import pdf_pages

IMPORT_IDS = UUID("0d7b8a52-6a3e-4f0c-a2f1-3f4bb0a4c9d7")
MOST_BYTES = 500_000_000
MOST_DOCUMENTS = 10_000
MOST_KEPT = 10_000
MOST_DOCUMENT_BYTES = 10_000_000
MOST_UNPACKED_BYTES = 2_000_000_000
# Starting another process takes about half a second, so it pays off only for larger documents.
HEAVY_BYTES = 500_000
KINDS = {
    ".txt": "text",
    ".md": "text",
    ".csv": "text",
    ".ics": "calendar",
    ".docx": "Word",
    ".pdf": "PDF",
    ".zip": "archive",
}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UploadError(LumiError):
    """The upload cannot go on."""


class PieceError(LumiError):
    """This piece does not follow the last one. The sender asks how far Lumi is, and goes on."""


class Document(NamedTuple):
    """What came out of one document: the values of notes or events, and what was left out."""

    entries: list[tuple[str, dict[str, Any]]]
    problems: list[str]


class UploadService:
    def __init__(
        self, folder: Path, store: WorkStore, records: RecordStore, feed: LiveFeed
    ) -> None:
        self._folder = folder / "uploads"
        self._store = store
        self._records = records
        self._feed = feed
        self._locks: defaultdict[UUID, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._helper: ProcessPoolExecutor | None = None
        self.zone = "UTC"
        """Where the user is. It counts for a calendar file that names no zone for its times."""

    async def begin(self, upload_id: UUID, name: str, size: int, stamp: int) -> Upload:
        """Start an upload. The same unfinished file goes on where it stopped."""
        kind = PurePosixPath(name.lower()).suffix
        if kind not in KINDS:
            raise UploadError(f"Not a document type that Lumi can read. Use {', '.join(KINDS)}.")
        if not 0 < size <= MOST_BYTES:
            most = MOST_BYTES // 1_000_000
            raise UploadError("This file is empty." if size == 0 else f"Up to {most} MB, please.")
        self._folder.mkdir(exist_ok=True)
        if shutil.disk_usage(self._folder).free < size + 200_000_000:
            raise UploadError("There is not enough space left on the disk.")
        return self._tell(await self._store.add_upload(upload_id, name, size, stamp))

    async def add_piece(self, upload_id: UUID, start: int, piece: bytes) -> Upload:
        """Save the next piece. A piece that arrives twice is fine. After the last one, check it."""
        async with self._locks[upload_id]:
            upload = await self._store.upload(upload_id)
            end = start + len(piece)
            if upload.status != "uploading" or end <= upload.received:
                return upload
            if start != upload.received or end > upload.size:
                raise PieceError(f"Lumi has the first {upload.received} bytes. Go on from there.")
            await asyncio.to_thread(self._write, upload_id, start, piece)
            if end < upload.size:
                return self._tell(await self._store.change_upload(upload_id, end))
            with recorder.step("check upload", bytes=upload.size) as step:
                reason = await asyncio.to_thread(check_content, self._file(upload_id), upload.name)
                step.add(result=reason or "ok")
            job = None
            status: UploadStatus = "blocked"
            if reason:
                self._file(upload_id).unlink(missing_ok=True)
            else:
                status = "sent"
                job = Job(
                    kind="import",
                    title=upload.name,
                    due_at=upload.updated_at,
                    key=f"upload {upload_id}",
                    content={"upload_id": str(upload_id)},
                )
            changed = await self._store.change_upload(upload_id, end, status, reason, job)
            return self._tell(changed)

    async def remove(self, upload_id: UUID) -> None:
        """Forget an upload and its file. What was imported from it stays."""
        async with self._locks[upload_id]:
            await self._store.remove_upload(upload_id)
            self._file(upload_id).unlink(missing_ok=True)
        self._feed.tell("upload", upload_id, None)

    async def tidy(self) -> None:
        """Remove files that no upload or open import needs any more."""
        if not self._folder.exists():
            return
        needed = {
            str(upload.id)
            for upload, job in await self._store.uploads(MOST_KEPT)
            if upload.status == "uploading" or (job and job.status not in ("done", "dropped"))
        }
        for file in self._folder.iterdir():
            if file.name not in needed:
                file.unlink(missing_ok=True)

    async def import_documents(self, job: Job, report: Report) -> str:
        """The job: turn each document into a note, and each calendar file into events.

        The id of a note is made from its file name and its text, so a renamed copy is a new note.
        Nothing is added twice, neither when the job runs again after a crash, nor when the user
        sends the same file again.
        """
        file = self._file(UUID(job.content["upload_id"]))
        if not file.exists():
            raise CannotWorkError("The file is not here any more. Please send it again.")
        names = await asyncio.to_thread(list_documents, file, job.title)
        added = known = 0
        problems: list[str] = []
        for number, name in enumerate(names):
            await report(number, len(names), PurePosixPath(name).name)
            document = await self._read(file, job.title, name)
            problems += document.problems
            for start in range(0, len(document.entries), 200):
                part = document.entries[start : start + 200]
                there = await self._records.known_ids([UUID(e["id"]) for _, e in part])
                for kind, values in part:
                    if UUID(values["id"]) in there:
                        known += 1
                        continue
                    try:
                        record = new_record(kind, values)
                        if isinstance(record, Event) and (lost := orphans(record)):
                            kept = [item for item in record.exceptions if item not in lost]
                            record = change_record(record, {"exceptions": kept})
                        save_id = f"import {record.id}"
                        await self._records.create(record, Role.USER, save_id, tell=False)
                        added += 1
                    except RecordError as error:
                        problems.append(f"{PurePosixPath(name).name}: {error}")
        await report(len(names), len(names), "")
        file.unlink(missing_ok=True)
        parts = [f"{added} added"]
        if known:
            parts.append(f"{known} were there already")
        if problems:
            parts.append(f"{len(problems)} could not be read. First: {problems[0]}")
        if not added and not known and problems:
            raise CannotWorkError(problems[0])
        return ", ".join(parts)[:500]

    def close(self) -> None:
        if self._helper:
            self._helper.shutdown(wait=False, cancel_futures=True)

    async def _read(self, file: Path, own_name: str, name: str) -> Document:
        """Read a large document in another process, so that Lumi goes on answering meanwhile."""
        size = await asyncio.to_thread(document_size, file, own_name, name)
        if size < HEAVY_BYTES and not name.lower().endswith(".pdf"):
            return await asyncio.to_thread(read_document, file, own_name, name, self.zone)
        if self._helper is None:
            self._helper = ProcessPoolExecutor(max_workers=1)
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(
                self._helper, read_document, file, own_name, name, self.zone
            )
        except RuntimeError:
            self._helper = None  # The process has crashed. The next try gets a new one.
            raise

    def _write(self, upload_id: UUID, start: int, piece: bytes) -> None:
        file = self._file(upload_id)
        if start and (not file.exists() or file.stat().st_size < start):
            raise UploadError("The first part is gone. Cancel this upload and send it again.")
        with file.open("r+b" if start else "wb") as target:
            target.seek(start)
            target.truncate()  # Half a piece may be left from a crash.
            target.write(piece)

    def _file(self, upload_id: UUID) -> Path:
        """The name comes from the id, so the name of the user's file can do no harm."""
        return self._folder / str(upload_id)

    def _tell(self, upload: Upload) -> Upload:
        self._feed.tell("upload", upload.id, upload)
        return upload


def check_content(file: Path, name: str) -> str:
    """Return why a file is refused, or an empty text if it is what its name says."""
    kind = KINDS[PurePosixPath(name.lower()).suffix]
    with file.open("rb") as opened:
        start = opened.read(8192)
    is_archive = start.startswith(b"PK\x03\x04")
    if kind in ("text", "calendar"):
        if is_archive or start.startswith((b"MZ", b"\x7fELF", b"%PDF")):
            return f"Blocked: this is not a {kind} file, although its name says so."
        if file.stat().st_size > MOST_DOCUMENT_BYTES:
            return f"Blocked: a document can have up to {MOST_DOCUMENT_BYTES // 1_000_000} MB."
        try:
            text, _ = decode(file.read_bytes())
        except FileError:
            return f"Blocked: this is not a {kind} file, although its name says so."
        if kind == "calendar" and "BEGIN:VCALENDAR" not in text[:2000].upper():
            return "Blocked: this is not a calendar file, although its name says so."
        return ""
    if kind == "PDF" and start.startswith(b"%PDF"):
        return ""
    if not is_archive:
        return f"Blocked: this is not a {kind} file, although its name says so."
    try:
        with ZipFile(file) as archive:
            return _check_archive(archive.infolist(), kind)
    except BadZipFile, ValueError, OSError:
        return "Blocked: the file is damaged."


def _check_archive(items: list[ZipInfo], kind: str) -> str:
    names = {item.filename for item in items}
    if any(item.flag_bits & 1 for item in items):
        return "Blocked: it is protected with a password."
    if len(items) > MOST_DOCUMENTS or sum(i.file_size for i in items) > MOST_UNPACKED_BYTES:
        return "Blocked: it holds far more than its size shows."
    if kind == "Word":
        if "word/document.xml" not in names or "word/vbaProject.bin" in names:
            return "Blocked: this is not a plain Word document, although its name says so."
    elif not any(_is_document(item.filename) for item in items):
        return "Blocked: there is no document in it that Lumi can read."
    return ""


def _is_document(name: str) -> bool:
    path = PurePosixPath(name.replace("\\", "/"))
    is_hidden = any(part.startswith((".", "__MACOSX")) and part != ".." for part in path.parts)
    kind = KINDS.get(path.suffix.lower())
    return kind not in (None, "archive") and not is_hidden and not name.endswith("/")


def list_documents(file: Path, own_name: str) -> list[str]:
    if KINDS[PurePosixPath(own_name.lower()).suffix] != "archive":
        return [own_name]
    with ZipFile(file) as archive:
        return sorted({name for name in archive.namelist() if _is_document(name)})


def document_size(file: Path, own_name: str, name: str) -> int:
    if name == own_name:
        return file.stat().st_size
    with ZipFile(file) as archive:
        return archive.getinfo(name).file_size


def read_document(file: Path, own_name: str, name: str, zone: str) -> Document:
    """Read one document. This part does all the heavy work and may run in another process."""
    short_name = PurePosixPath(name.replace("\\", "/")).name
    try:
        if name == own_name:
            content = file.read_bytes()
        else:
            with ZipFile(file) as archive:
                content = _unpack(archive, name)
        kind = KINDS[PurePosixPath(short_name.lower()).suffix]
        if kind == "calendar":
            return _events(decode(content)[0], short_name, zone)
        if kind == "PDF":
            text = "\n\n".join(pdf_pages(content)).strip()
        else:
            text = _word_text(content) if kind == "Word" else decode(content)[0]
    except (LumiError, BadZipFile, ElementTree.ParseError, KeyError, OSError, ValueError) as error:
        reason = str(error) if isinstance(error, LumiError) else "The document is damaged."
        return Document([], [f"{short_name}: {reason}"])
    except NotImplementedError, RuntimeError:
        return Document([], [f"{short_name}: It is packed in a way that Lumi cannot read."])
    if not text.strip():
        return Document([], [f"{short_name}: There is no text in it."])
    title = PurePosixPath(short_name).stem[:200]
    digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
    values = {
        "id": str(uuid5(IMPORT_IDS, f"note {short_name} {digest}")),
        "title": title,
        "text": text.replace("\r\n", "\n"),
    }
    return Document([(Note.model_fields["kind"].default, values)], [])


def _unpack(archive: ZipFile, name: str) -> bytes:
    """Read a part of an archive. The size that the archive names may be a lie, so it is counted."""
    with archive.open(name) as part:
        content = part.read(MOST_DOCUMENT_BYTES + 1)
    if len(content) > MOST_DOCUMENT_BYTES:
        raise UploadError(f"It has more than {MOST_DOCUMENT_BYTES // 1_000_000} MB.")
    return content


def _word_text(content: bytes) -> str:
    with ZipFile(io.BytesIO(content)) as archive:
        document = _unpack(archive, "word/document.xml")
    if b"<!DOCTYPE" in document or b"<!ENTITY" in document:
        raise UploadError("It has parts that a Word document must not have.")
    return "\n".join(_paragraphs(ElementTree.fromstring(document))).strip()


def _paragraphs(document: ElementTree.Element) -> Iterator[str]:
    signs = {f"{WORD}tab": "\t", f"{WORD}br": "\n"}
    for paragraph in document.iter(f"{WORD}p"):
        yield "".join(
            part.text or "" if part.tag == f"{WORD}t" else signs.get(part.tag, "")
            for part in paragraph.iter()
        )


def _events(text: str, name: str, zone: str) -> Document:
    named = re.search(r"^X-WR-TIMEZONE:(\S+)", text, re.MULTILINE)
    if named and named[1] in known_zones():
        zone = named[1]
    found = read_file(text, zone)
    entries = []
    for event in found.events:
        own_id = event.pop("uid")
        entries.append(("event", {"id": str(uuid5(IMPORT_IDS, f"event {own_id}")), **event}))
    problems = [f"{name}: {problem}" for problem in found.problems]
    return Document(entries, problems)
