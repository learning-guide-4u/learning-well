"""Keeps the index in step with the files in the folders that the user has chosen.

Going through a folder is a job like an import. It can stop at any moment, also in a crash: each
file is saved in one step together with the state of the job, so the next start goes on there.
"""

import asyncio
import logging
import os
import stat
import time
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from uuid import UUID

from app.core.boundary import Boundary, OutsideError, PathError
from app.core.database import to_text
from app.core.errors import LumiError
from app.core.observability import recorder
from app.repositories.documents import DocumentStore, IndexedFolder
from app.repositories.index import Damage, Document, Index, IndexDamagedError, Run
from app.repositories.records import NotFoundError
from app.repositories.work import Job, WorkStore
from app.services.connections import find_names
from app.services.files import FileService
from app.services.jobs import CannotWorkError, Report
from app.services.meaning import Meaning
from app.services.readers import (
    KINDS,
    MOST_FILE_BYTES,
    NOT_YET,
    Content,
    UnreadableError,
    read_document,
)
from app.services.safety import Safety

LOOK_EVERY_SECONDS = 120.0
MOST_FILES = 20_000
HEAVY_BYTES = 500_000
HEAVY_KINDS = (".pdf",)
LONGEST_READING_SECONDS = 180
MEANING_AT_ONCE = 64
CLOSED_FOLDERS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information"}
IN_THE_CLOUD = 0x400000  # Windows would first have to download the file.
BUSY = "open in another program, or closed by Windows"

logger = logging.getLogger(__name__)


@dataclass
class Listing:
    """What is in a folder now."""

    files: list[Document] = field(default_factory=list)
    other: int = 0
    unseen: list[str] = field(default_factory=list)
    """Folders inside it that Windows does not let Lumi open."""


@dataclass(frozen=True)
class FolderState:
    folder: IndexedFolder
    is_there: bool
    files: int
    failed: int
    passages: int
    without_meaning: int
    is_damaged: bool
    job_id: UUID | None
    run: Run | None


class Knowledge:
    def __init__(
        self,
        store: DocumentStore,
        index: Index,
        meaning: Meaning,
        files: FileService,
        work: WorkStore,
        safety: Safety | None = None,
    ) -> None:
        self._safety = safety
        self.store, self.index, self.meaning = store, index, meaning
        self.files, self._work = files, work
        self._helper: ProcessPoolExecutor | None = None
        self._changing = asyncio.Lock()
        self.damage = Damage()
        self.start_jobs: Callable[[], None] = lambda: None
        """Tells the job runner that something is waiting."""
        self.after_run: Callable[[Sequence[str]], Awaitable[None]] | None = None
        """Is told which files have changed."""

    # Folders

    async def folders(self) -> list[FolderState]:
        folders, jobs = await self.store.folders(), await self.store.open_jobs()
        try:
            counts = await asyncio.to_thread(self.index.counts)
            runs = await asyncio.to_thread(self.index.runs)
        except IndexDamagedError:
            self.damage, counts, runs = Damage(is_unusable=True), {}, {}
        bad = await self._damaged_folders()
        return [
            FolderState(
                folder,
                await asyncio.to_thread(os.path.isdir, folder.path),
                *counts.get(folder.id, (0, 0, 0, 0)),
                is_damaged=folder.id in bad,
                job_id=jobs.get(folder.id),
                run=runs.get(folder.id),
            )
            for folder in folders
        ]

    async def problems(self) -> list[Document]:
        """List the files that could not be read, or only in part."""
        gate = await self.files.gate()
        documents = await asyncio.to_thread(self.index.documents)
        found = [item for item in documents if item.problem or item.remark]
        found.sort(key=lambda item: (not item.problem, item.path))
        return [item for item in found if is_inside(gate, item.path)]

    async def add(self, path: str) -> IndexedFolder:
        """Start to index a folder. It must be inside a folder that Lumi may use."""
        gate = await self.files.gate()
        real = gate.check(path).path
        if not await asyncio.to_thread(os.path.isdir, real):
            raise PathError("There is no such folder.")
        async with self._changing:
            inside = []
            for other in await self.store.folders():
                if real == other.path:
                    raise LumiError("This folder is indexed already.")
                if real.is_relative_to(other.path):
                    raise LumiError(f"This folder is indexed already, as a part of {other.path}.")
                if other.path.is_relative_to(real):
                    inside.append(other.id)
            await self.store.remove_folders(inside)
            folder = await self.store.add_folder(real)
            await asyncio.to_thread(self.index.take_over, folder.id, inside)
        await self.start(folder.id)
        return folder

    async def remove(self, folder_id: UUID) -> None:
        """Forget everything about a folder. The files in it stay as they are."""
        async with self._changing:
            await self.store.remove_folders([folder_id])
        await self._forget_others()

    async def follow_gate(self) -> None:
        """Forget the folders that Lumi may not use any more."""
        gate = await self.files.gate()
        closed = [f.id for f in await self.store.folders() if not is_inside(gate, str(f.path))]
        if closed:
            await self.store.remove_folders(closed)
        await self._forget_others()

    async def _forget_others(self) -> None:
        kept = [folder.id for folder in await self.store.folders()]
        with suppress(IndexDamagedError):
            await asyncio.to_thread(self.index.keep_folders, kept)

    async def start(self, folder_id: UUID, repair: bool = False) -> UUID:
        """Let a job go through the folder. If one is waiting or running already, return it."""
        async with self._changing:
            folder = await self._folder(folder_id)
            if known := (await self.store.open_jobs()).get(folder_id):
                return known
            job = Job(
                kind="index",
                title=folder.path.name,
                due_at=datetime.now(UTC),
                content={"folder_id": str(folder_id), "repair": repair},
            )
            await self._work.add_job(job)
        self.start_jobs()
        return job.id

    async def _folder(self, folder_id: UUID) -> IndexedFolder:
        for folder in await self.store.folders():
            if folder.id == folder_id:
                return folder
        raise NotFoundError("This folder is not indexed.")

    async def _damaged_folders(self) -> set[UUID]:
        folders = {folder.id for folder in await self.store.folders()}
        if self.damage.is_unusable or self.damage.words:
            return folders
        if not self.damage:
            return set()
        documents = await asyncio.to_thread(self.index.documents)
        return {item.folder_id for item in documents if item.id in self.damage.documents}

    # The job

    async def work(self, job: Job, report: Report) -> str:
        """Bring the index up to date with a folder, and return what was done."""
        try:
            folder = await self._folder(UUID(job.content["folder_id"]))
        except NotFoundError:
            raise CannotWorkError("This folder is not indexed any more.") from None
        gate = await self.files.gate()
        if not is_inside(gate, str(folder.path)):
            raise CannotWorkError("Lumi may not use this folder any more.")
        if not await asyncio.to_thread(os.path.isdir, folder.path):
            raise CannotWorkError("The folder is not there. If it is on another drive, connect it.")
        try:
            if job.content["repair"] and not await self._has_begun(job, folder):
                await report(0, 0, "Looking for damage")
                await self._repair(folder)
            run, changed = await self._go_through(job, folder, gate, report)
            if job.content["repair"]:
                self.damage = await asyncio.to_thread(self.index.check)
        except IndexDamagedError as error:
            self.damage = Damage(is_unusable=True)
            raise CannotWorkError(str(error)) from None
        if self.after_run and changed:
            await report(run.done, run.total, "Comparing what the documents say")
            await self.after_run(changed)
        counted = {
            "changed": run.changed,
            "unchanged": run.unchanged,
            "moved": run.moved,
            "deleted": run.removed,
            "could not be read": run.failed,
        }
        parts = [f"{count} {what}" for what, count in counted.items() if count]
        return ", ".join(parts) or "There is no document in this folder."

    async def _has_begun(self, job: Job, folder: IndexedFolder) -> bool:
        """Whether an earlier try of this job has already come past the repair."""
        try:
            run = (await asyncio.to_thread(self.index.runs)).get(folder.id)
        except IndexDamagedError:
            return False
        return run is not None and run.id == str(job.id)

    async def _repair(self, folder: IndexedFolder) -> None:
        damage = await asyncio.to_thread(self.index.check)
        with recorder.step("repair index", files=len(damage.documents)) as step:
            step.add(is_new=damage.is_unusable, words=damage.words)
            if damage.is_unusable:
                await asyncio.to_thread(self.index.delete)
                for other in await self.store.folders():
                    if other.id != folder.id:
                        await self.start(other.id)
                return
            await asyncio.to_thread(self.index.forget_content, damage.documents)
            if damage.words:
                await asyncio.to_thread(self.index.repair_words)
        others = await asyncio.to_thread(self.index.documents)
        for folder_id in {d.folder_id for d in others if d.id in damage.documents} - {folder.id}:
            await self.start(folder_id)

    async def _go_through(
        self, job: Job, folder: IndexedFolder, gate: Boundary, report: Report
    ) -> tuple[Run, list[str]]:
        listing = await asyncio.to_thread(list_files, gate, folder, self._may_read)
        known = {d.path: d for d in await asyncio.to_thread(self.index.documents, folder.id)}
        run = (await asyncio.to_thread(self.index.runs)).get(folder.id)
        if run is None or run.id != str(job.id) or run.finished_at:
            started = to_text(datetime.now(UTC))
            run = Run(str(job.id), folder.id, job.content["repair"], started)
        else:
            run.resumed_from = run.done
        handled = [path for path, item in known.items() if item.run_id == run.id]
        todo = [
            item
            for item in listing.files
            if not (old := known.get(item.path)) or not is_same(old, item) or _is_busy(old)
        ]
        run.total, run.other = len(listing.files), listing.other
        run.done = run.total - len(todo)
        run.unchanged = run.done - len({*handled} & {item.path for item in listing.files})
        await asyncio.to_thread(self.index.save_run, run)

        there = {item.path for item in listing.files}
        gone = {
            path: item
            for path, item in known.items()
            if path not in there and not path.startswith(tuple(listing.unseen))
        }
        changed = [*handled]
        waiting = 0
        for item in todo:
            await report(run.done, run.total, item.name)
            gate = await self.files.gate()  # The user may close a folder meanwhile.
            run.done += 1
            if passages := await self._read(gate, item, known.get(item.path), gone, run):
                changed.append(item.path)
                waiting += passages
            if waiting >= MEANING_AT_ONCE:
                await self._add_meaning(folder.id)
                waiting = 0
        if todo and self._safety:
            await self._safety.note_files("knowledge", len(todo))
        if gone:
            run.removed += len(gone)
            await asyncio.to_thread(self.index.remove, [*gone], run)
        await report(run.done, run.total, "Working out what the passages mean")
        await self._add_meaning(folder.id)
        run.finished_at = to_text(datetime.now(UTC))
        await asyncio.to_thread(self.index.save_run, run)
        return run, changed

    def _may_read(self, path: str) -> bool:
        """What a rule blocks for Knowledge or for all does not even come into the index."""
        safety = self._safety
        return not safety or safety.ask_rules("knowledge", "read", path).decision != "block"

    async def _add_meaning(self, folder_id: UUID) -> None:
        if not self.meaning.is_ready:
            return
        while rows := await asyncio.to_thread(
            self.index.without_vector, folder_id, MEANING_AT_ONCE
        ):
            vectors = await asyncio.to_thread(self.meaning.read, [text for _, text in rows])
            if vectors is None:
                return
            await asyncio.to_thread(self.index.add_vectors, [n for n, _ in rows], vectors)

    async def _read(
        self,
        gate: Boundary,
        item: Document,
        old: Document | None,
        gone: dict[str, Document],
        run: Run | None,
    ) -> int:
        """Read one file and save it. Return how many passages are new.

        One bad file never stops the others. Why it could not be read is saved in its place.
        """
        run_id = run.id if run else old.run_id if old else ""
        try:
            if item.problem:
                raise UnreadableError(item.problem)
            item, content = await asyncio.to_thread(read_file, gate, item)
            item = replace(item, run_id=run_id)
            same = old if old and old.digest == item.digest else None
            moved = next((d for d in gone.values() if d.digest == item.digest), None)
            if known := same or (moved if old is None else None):
                kept = replace(item, problem=known.problem, passages=known.passages)
                kept = replace(kept, remark="" if known.remark == BUSY else known.remark)
                if run and same:
                    run.unchanged += 1
                elif run:
                    run.moved += 1
                await asyncio.to_thread(self.index.change, known, kept, run)
                gone.pop(known.path, None)
                return 0
            found = await self._extract(content, item.name)
        except FileNotFoundError, OutsideError:
            if old:  # It was deleted a moment ago.
                gone[old.path] = old
            return 0
        except PermissionError:
            if run:
                run.failed += 1
            if old and old.passages:  # What Lumi knows from before is better than nothing.
                await asyncio.to_thread(self.index.change, old, replace(old, remark=BUSY), run)
            else:
                busy = replace(item, problem=BUSY, run_id=run_id)
                await asyncio.to_thread(self.index.save, busy, [], [], [], run)
            return 0
        except (UnreadableError, OSError) as error:
            if run:
                run.failed += 1
            why = str(error) if isinstance(error, LumiError) else "the disk could not read it"
            broken = replace(item, problem=why, run_id=run_id)
            await asyncio.to_thread(self.index.save, broken, [], [], [], run)
            return 0
        if run:
            run.changed += 1
        names = await asyncio.to_thread(find_names, item.path, found.passages, found.tables)
        item = replace(item, remark=found.remark)
        await asyncio.to_thread(self.index.save, item, found.passages, found.tables, names, run)
        return len(found.passages)

    async def _extract(self, content: bytes, name: str) -> Content:
        """Read a large document or a PDF in another process. If it hangs, that process is ended."""
        if len(content) < HEAVY_BYTES and not name.lower().endswith(HEAVY_KINDS):
            return await asyncio.to_thread(read_document, content, name)
        if self._helper is None:
            self._helper = ProcessPoolExecutor(max_workers=1)
        helper = self._helper
        loop = asyncio.get_running_loop()
        try:
            async with asyncio.timeout(LONGEST_READING_SECONDS):
                return await loop.run_in_executor(helper, read_document, content, name)
        except TimeoutError, BrokenExecutor:
            self._helper = None
            helper.kill_workers()
            raise UnreadableError("reading it took too long or failed") from None

    # Staying up to date

    async def refresh(self, documents: Sequence[Document]) -> bool:
        """Before an answer: read files again that have changed since. Return whether any had."""
        gate = await self.files.gate()
        is_changed = False
        for old in {item.path: item for item in documents}.values():
            root = next((f for f in await self.store.folders() if f.id == old.folder_id), None)
            if root is None or not await asyncio.to_thread(os.path.isdir, root.path):
                continue  # The drive is not connected, so nobody can tell.
            now = await asyncio.to_thread(look_at, gate, old)
            if now and (is_same(old, now) or _is_busy(old)):
                continue
            is_changed = True
            if now:
                await self._read(gate, now, old, {}, None)
                await self._add_meaning(old.folder_id)
            else:
                await asyncio.to_thread(self.index.remove, [old.path])
        return is_changed

    async def watch(self) -> None:
        """Look for changed files from time to time, until Lumi stops."""
        is_checked = False
        while True:
            try:
                await self.follow_gate()
                if not is_checked:
                    self.damage = await asyncio.to_thread(self.index.check)
                    is_checked = True
                if not self.damage:
                    await self._start_where_needed()
            except Exception:
                logger.exception("The folders could not be compared with the index")
            await asyncio.sleep(LOOK_EVERY_SECONDS)

    async def _start_where_needed(self) -> None:
        jobs = await self.store.open_jobs()
        runs = await asyncio.to_thread(self.index.runs)
        gate = await self.files.gate()
        for folder in await self.store.folders():
            run = runs.get(folder.id)
            # The user has stopped the last job, so Lumi does not begin again by itself.
            is_stopped = run is not None and run.finished_at is None
            if (
                folder.id in jobs
                or is_stopped
                or not await asyncio.to_thread(os.path.isdir, folder.path)
            ):
                continue
            listing = await asyncio.to_thread(list_files, gate, folder, self._may_read)
            known = {
                item.path: item for item in await asyncio.to_thread(self.index.documents, folder.id)
            }
            now = {item.path: item for item in listing.files}
            is_new = any(
                path not in known or not (is_same(known[path], item) or _is_busy(known[path]))
                for path, item in now.items()
            )
            waiting = await asyncio.to_thread(self.index.without_vector, folder.id, 1)
            is_gone = any(
                path not in now and not path.startswith(tuple(listing.unseen)) for path in known
            )
            if run is None or is_new or is_gone or (waiting and self.meaning.is_ready):
                await self.start(folder.id)

    def close(self) -> None:
        if self._helper:
            self._helper.kill_workers()


def is_inside(gate: Boundary, path: str) -> bool:
    """Whether the path is allowed now, and still is the real place and not a link to another."""
    try:
        return gate.check(path).path == Path(path)
    except LumiError:
        return False


def is_same(old: Document, now: Document) -> bool:
    return (old.size, old.stamp) == (now.size, now.stamp)


def _is_busy(document: Document) -> bool:
    return BUSY in (document.problem, document.remark)


def list_files(
    gate: Boundary, folder: IndexedFolder, may_read: Callable[[str], bool] = lambda _: True
) -> Listing:
    """Go through a folder with everything in it. Links are not followed."""
    listing = Listing()
    open_folders = [gate.check(str(folder.path)).exact]
    while open_folders:
        current = open_folders.pop()
        try:
            with os.scandir(current) as entries:
                found = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            listing.unseen.append(current.removeprefix("\\\\?\\"))
            continue
        for entry in found:
            if entry.name.startswith((".", "~$")) or entry.is_symlink() or entry.is_junction():
                continue
            try:
                if entry.is_dir():
                    if entry.name.lower() not in CLOSED_FOLDERS:
                        open_folders.append(entry.path)
                    continue
                item = _describe(folder.id, entry.path, entry.stat())
            except OSError:
                continue  # It was deleted a moment ago.
            if item is None:
                listing.other += 1
            elif is_inside(gate, item.path) and may_read(item.path):
                listing.files.append(item)
            if len(listing.files) > MOST_FILES:
                raise CannotWorkError(f"This folder has more than {MOST_FILES} documents.")
    listing.files.sort(key=lambda item: item.path)
    return listing


def _describe(folder_id: UUID, path: str, info: os.stat_result) -> Document | None:
    """Return what the disk says about a file, or nothing if it is no document."""
    path = path.removeprefix("\\\\?\\")
    name = PureWindowsPath(path).name
    suffix = PureWindowsPath(name.lower()).suffix
    attributes = getattr(info, "st_file_attributes", 0)
    if attributes & stat.FILE_ATTRIBUTE_HIDDEN or suffix not in KINDS.keys() | NOT_YET:
        return None
    problem = ""
    if suffix in NOT_YET:
        problem = f"Lumi cannot read {suffix} files"
    elif info.st_size > MOST_FILE_BYTES:
        problem = f"larger than {MOST_FILE_BYTES // 1_000_000} MB"
    elif attributes & IN_THE_CLOUD:
        problem = "only in the cloud, not on this computer"
    kind = KINDS.get(suffix, "other")
    return Document(folder_id, path, name, kind, info.st_size, info.st_mtime_ns, problem=problem)


def look_at(gate: Boundary, document: Document) -> Document | None:
    """Return the state of a file on the disk now, or nothing if it is gone or closed."""
    if not is_inside(gate, document.path):
        return None
    try:
        info = os.stat(gate.check(document.path).exact)
    except OSError:
        return None
    return _describe(document.folder_id, document.path, info)


def read_file(gate: Boundary, item: Document) -> tuple[Document, bytes]:
    """Read a file of which nobody writes a new version meanwhile. Return its exact state too."""
    for _ in range(3):
        place = gate.check(item.path)
        with open(place.exact, "rb") as file:
            content = file.read(MOST_FILE_BYTES + 1)
            info = os.fstat(file.fileno())
        if not gate.still_leads_to(place) or place.path != Path(item.path):
            raise OutsideError
        after = os.stat(place.exact)
        if (info.st_size, info.st_mtime_ns) == (after.st_size, after.st_mtime_ns) and len(
            content
        ) == info.st_size:
            digest = sha256(content).hexdigest()
            now = replace(item, size=info.st_size, stamp=info.st_mtime_ns, digest=digest)
            return now, content
        time.sleep(0.3)
    raise UnreadableError("another program keeps changing it")
