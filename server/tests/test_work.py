"""The job queue, the limiter, uploads, imports and the live feed."""

import asyncio
import io
import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import Database
from app.core.observability import latest_runs, read_run
from app.core.records import Priority
from app.core.settings import SettingsStore
from app.repositories.work import MOST_TRIES, Job, WorkStore
from app.services import jobs as job_service
from app.services import uploads as upload_service
from app.services.jobs import CannotWorkError, JobRunner, LiveFeed, Report, Worker
from app.services.uploads import check_content
from tests.conftest import LocalClient, sign_in
from tests.sample_documents import pdf

API = "/api/v1"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(job_service, "LOOK_EVERY_SECONDS", 0.02)
    monkeypatch.setattr(job_service, "FIRST_WAIT", timedelta(0))


class Workshop:
    """Does the jobs of the tests, and notes what happens."""

    def __init__(self) -> None:
        self.started: list[str] = []
        self.most_at_once = 0
        self.at_once = 0
        self.may_finish = asyncio.Event()

    async def work(self, job: Job, report: Report) -> str:
        self.started.append(job.title)
        self.at_once += 1
        self.most_at_once = max(self.most_at_once, self.at_once)
        try:
            await report(1, 4, "Part 2")
            if job.title == "breaks":
                raise ValueError("a secret text of the user")
            if job.title == "useless":
                raise CannotWorkError("The file is gone.")
            await self.may_finish.wait()
            return "ready"
        finally:
            self.at_once -= 1


class Bench:
    def __init__(self, store: SettingsStore) -> None:
        self.settings = store
        self.database = Database(store.current.data_folder)
        self.work = WorkStore(self.database)
        self.shop = Workshop()
        self.feed = LiveFeed()
        self.runner = self.new_runner()

    def new_runner(self) -> JobRunner:
        async def nothing() -> None:
            pass

        workers = {
            "import": Worker(self.shop.work),
            "reminder": Worker(self.shop.work, is_quick=True),
        }
        return JobRunner(self.work, self.settings, self.feed, workers, nothing)

    async def add(self, title: str, **values: Any) -> UUID:
        job = Job(**{"kind": "import", "title": title, "due_at": datetime.now(UTC), **values})
        await self.work.add_job(job)
        return job.id

    async def until(self, job_id: UUID, status: str) -> Job:
        for _ in range(500):
            job = await self.work.job(job_id)
            if job.status == status:
                return job
            await asyncio.sleep(0.01)
        raise AssertionError(job)


def on_bench(store: SettingsStore, work: Any) -> None:
    async def run() -> None:
        bench = Bench(store)
        task = asyncio.create_task(bench.runner.run())
        try:
            await work(bench)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await bench.database.close()

    asyncio.run(run())


def test_only_some_jobs_run_at_once_and_reminders_need_no_place(store: SettingsStore) -> None:
    async def work(bench: Bench) -> None:
        ids = [await bench.add(f"import {number}") for number in range(6)]
        await bench.until(ids[1], "running")
        ring = await bench.add("ring", kind="reminder")
        await bench.until(ring, "running")
        await asyncio.sleep(0.1)
        assert bench.runner.places_in_use == 2

        store.update({"max_parallel_jobs": 4})  # Without a restart.
        await bench.until(ids[3], "running")
        await asyncio.sleep(0.1)
        assert bench.runner.places_in_use == 4
        bench.shop.may_finish.set()
        for job_id in ids:
            assert (await bench.until(job_id, "done")).note == "ready"
        assert bench.shop.most_at_once == 5

    on_bench(store, work)


def test_the_order_of_priorities_and_waiting(store: SettingsStore) -> None:
    async def work(bench: Bench) -> None:
        store.update({"max_parallel_jobs": 1, "paused_jobs": ["import"]})
        now = datetime.now(UTC)
        await bench.add("low", priority=Priority.LOW)
        await bench.add("normal")
        await bench.add("high", priority=Priority.HIGH)
        last = await bench.add("low, but old", priority=Priority.LOW, due_at=now - timedelta(1))
        await asyncio.sleep(0.1)
        assert bench.shop.started == []  # The queue is paused.
        bench.shop.may_finish.set()
        store.update({"paused_jobs": []})
        await bench.until(last, "done")
        while len(bench.shop.started) < 4:
            await asyncio.sleep(0.01)
        assert bench.shop.started == ["low, but old", "high", "normal", "low"]

    on_bench(store, work)


def test_a_job_that_keeps_failing_ends_on_the_dead_list(
    store: SettingsStore, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []

    async def work(bench: Bench) -> None:
        original = bench.work.try_later

        async def note_wait(job_id: UUID, at: datetime, note: str) -> None:
            waits.append(round((at - datetime.now(UTC)).total_seconds() * 1000))
            await original(job_id, datetime.now(UTC), note)

        monkeypatch.setattr(job_service, "FIRST_WAIT", timedelta(seconds=10))
        monkeypatch.setattr(bench.work, "try_later", note_wait)
        job = await bench.until(await bench.add("breaks"), "failed")
        assert job.tries == MOST_TRIES == len(bench.shop.started)
        assert job.note == "Something went wrong inside Lumi (ValueError)."
        assert [round(wait / 1000) for wait in waits] == [10, 20, 40, 80]

        bench.shop.may_finish.set()
        await bench.runner.try_again(job.id)
        assert (await bench.until(job.id, "failed")).tries == MOST_TRIES
        assert len(bench.shop.started) == 2 * MOST_TRIES

        useless = await bench.until(await bench.add("useless"), "failed")
        assert (useless.tries, useless.note) == (1, "The file is gone.")

    on_bench(store, work)
    folder = store.current.data_folder
    runs = [read_run(folder, run_id)[0] for run_id in latest_runs(folder, 100)]
    results = [run.details["result"] for run in runs if run.name == "job"]
    assert sorted(set(results)) == ["failed", "retrying"] and len(results) == 11


def test_cancel_in_every_state(store: SettingsStore) -> None:
    async def work(bench: Bench) -> None:
        ids = [await bench.add(f"import {number}") for number in range(3)]
        await bench.until(ids[1], "running")
        await asyncio.sleep(0.05)
        running = await bench.runner.cancel(ids[0])
        waiting = await bench.runner.cancel(ids[2])
        assert running.status == "cancelled"
        assert running.note == "Cancelled after 1 of 4. What was added stays."
        assert waiting.status == "cancelled"
        bench.shop.may_finish.set()
        await bench.until(ids[1], "done")
        assert (await bench.runner.cancel(ids[1])).status == "done"  # Too late.
        for _ in range(20):  # Cancel at the very moment of the start.
            job_id = await bench.add("at once")
            bench.runner.look_now()
            for _ in range(5):
                await asyncio.sleep(0)
            await bench.runner.cancel(job_id)
            assert (await bench.work.job(job_id)).status in ("cancelled", "done")
        await asyncio.sleep(0.1)
        assert bench.runner.places_in_use == 0

    on_bench(store, work)


def test_jobs_survive_a_restart_and_a_crash(store: SettingsStore) -> None:
    async def work(bench: Bench) -> None:
        job_id = await bench.add("import")
        await bench.until(job_id, "running")

    on_bench(store, work)

    async def after_restart(bench: Bench) -> None:
        [job] = (await bench.work.jobs([], 0, 10))[0]
        bench.shop.may_finish.set()
        assert (await bench.until(job.id, "done")).tries == 1  # A normal stop does not count.

        # A crash leaves the job as running. After too many crashes it is not started again.
        crashed, poison = Job("import", "a", datetime.now(UTC)), Job("import", "b", job.due_at)
        crashed.status = poison.status = "running"
        crashed.tries, poison.tries = 1, MOST_TRIES
        await bench.work.add_job(crashed)
        await bench.work.add_job(poison)
        second = asyncio.create_task(bench.new_runner().run())
        assert (await bench.until(crashed.id, "done")).tries == 2
        assert "suddenly" in (await bench.until(poison.id, "failed")).note
        second.cancel()

    on_bench(store, after_restart)


@pytest.mark.parametrize("is_cut_off", [True, False])
def test_stopping_just_when_a_job_starts_costs_no_try(
    store: SettingsStore, is_cut_off: bool
) -> None:
    async def work(bench: Bench) -> None:
        start_job = bench.work.start_job
        stopped = asyncio.Event()

        async def start_and_stop(job_id: UUID) -> bool:
            is_started = await start_job(job_id)
            second.cancel()
            stopped.set()
            if is_cut_off:  # The job is marked as running, but its task was never made.
                await asyncio.sleep(1)
            return is_started

        bench.work.start_job = start_and_stop  # type: ignore[method-assign]
        second = asyncio.create_task(bench.new_runner().run())
        await stopped.wait()
        await asyncio.gather(second, return_exceptions=True)
        [job] = (await bench.work.jobs([], 0, 10))[0]
        assert (job.status, job.tries) == ("waiting", 0)

    async def run() -> None:
        bench = Bench(store)
        await bench.add("import")
        await work(bench)
        await bench.database.close()

    asyncio.run(run())


def test_a_slow_window_gets_only_the_latest_news() -> None:
    async def work() -> None:
        feed = LiveFeed()
        news = feed.follow(0.05)
        assert await anext(news) == []
        for number in range(10_000):
            feed.tell("job", "a", number)
        feed.tell("upload", "b", "new")
        assert await anext(news) == [("job", 9999), ("upload", "new")]
        assert await anext(news) == []  # A sign of life.
        await news.aclose()  # type: ignore[attr-defined]
        assert not feed._trays

    asyncio.run(work())


# Uploads and imports


@pytest.fixture
def lumi(app: FastAPI) -> Iterator[TestClient]:
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def begin(client: TestClient, name: str, content: bytes) -> dict[str, Any]:
    body = {"save_id": str(uuid4()), "name": name, "size": len(content), "modified_at": 5}
    upload: dict[str, Any] = client.post(f"{API}/uploads", json=body).json()
    return upload


def send(client: TestClient, name: str, content: bytes, piece: int = 1_000_000) -> dict[str, Any]:
    upload = begin(client, name, content)
    while "error" not in upload and upload["status"] == "uploading":
        start = upload["received"]
        path = f"{API}/uploads/{upload['id']}/piece"
        answer = client.put(path, params={"start": start}, content=content[start : start + piece])
        upload = answer.json()
    return upload


def imported(client: TestClient, status: str = "done") -> dict[str, Any]:
    for _ in range(1000):
        job: dict[str, Any] = client.get(f"{API}/uploads").json()["uploads"][0]["job"]
        if job["status"] == status:
            return job
        time.sleep(0.02)
    raise AssertionError(job)


def notes(client: TestClient) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"kind": "note", "sort": "title", "descending": False, "limit": 200}
    items = client.get(f"{API}/records", params=query).json()["items"]
    return [item["record"] for item in items]


def archive(files: dict[str, bytes]) -> bytes:
    content = io.BytesIO()
    with ZipFile(content, "w", ZIP_DEFLATED) as target:
        for name, value in files.items():
            target.writestr(name, value)
    return content.getvalue()


def word(text: str) -> bytes:
    space = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    lines = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.split("\n"))
    document = f"<w:document {space}><w:body>{lines}</w:body></w:document>"
    return archive({"word/document.xml": document.encode()})


CALENDAR = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:one
SUMMARY:Partner call
DTSTART;TZID=Asia/Kolkata:20260305T103000
DTEND;TZID=Asia/Kolkata:20260305T113000
END:VEVENT
END:VCALENDAR
"""


def test_an_upload_goes_on_after_an_interruption(lumi: TestClient) -> None:
    text = "नमस्ते 🚀 ".encode() * 1000
    first = begin(lumi, "Hello.txt", text)
    path = f"{API}/uploads/{first['id']}/piece"
    lumi.put(path, params={"start": 0}, content=text[:3000])
    assert lumi.put(path, params={"start": 0}, content=text[:3000]).json()["received"] == 3000
    gap = lumi.put(path, params={"start": 5000}, content=text[5000:])
    assert gap.status_code == 409 and "first 3000 bytes" in gap.json()["error"]["message"]
    assert lumi.put(path, params={"start": 3000}, content=text).status_code == 409  # Too much.

    # The page was closed. The user chooses the same file again.
    again = begin(lumi, "Hello.txt", text)
    assert (again["id"], again["received"]) == (first["id"], 3000)
    send(lumi, "Hello.txt", text, piece=4000)

    assert imported(lumi)["note"] == "1 added"
    [note] = notes(lumi)
    assert (note["title"], note["text"]) == ("Hello", text.decode())


def test_an_archive_is_imported_once(lumi: TestClient, store: SettingsStore) -> None:
    content = archive(
        {
            "docs/b.md": b"# Beacon",
            "docs/a.docx": word("Alpha &amp; more\nSecond line"),
            "../../evil.txt": b"harmless here",
            "cal/partner.ics": CALENDAR,
            "docs/empty.txt": b" ",
            "docs/tool.exe": b"MZ",
            "__MACOSX/b.md": b"junk",
        }
    )
    send(lumi, "dump.zip", content)
    job = imported(lumi)
    assert job["note"] == "4 added, 1 could not be read. First: empty.txt: There is no text in it."
    assert [(note["title"], note["text"]) for note in notes(lumi)] == [
        ("a", "Alpha & more\nSecond line"),
        ("b", "# Beacon"),
        ("evil", "harmless here"),
    ]
    assert list((store.current.data_folder / "uploads").iterdir()) == []
    assert not (store.current.data_folder.parent / "evil.txt").exists()

    send(lumi, "dump again.zip", content)
    assert imported(lumi)["note"].startswith("0 added, 4 were there already")


def test_a_pdf_becomes_a_note(lumi: TestClient) -> None:
    send(lumi, "chapter.pdf", pdf(["First page", "Second page"]))
    assert imported(lumi)["note"] == "1 added"
    assert [(n["title"], n["text"]) for n in notes(lumi)] == [
        ("chapter", "First page\n\nSecond page")
    ]


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("report.pdf", b"plain text", "not a PDF file"),
        ("report.txt", b"MZ\x90\0program", "not a text file"),
        ("report.md", b"\0\1\2" * 99, "not a text file"),
        ("report.docx", b"plain text", "not a Word file"),
        ("report.docx", archive({"a.txt": b"a"}), "not a plain Word document"),
        ("macro.docx", archive({"word/document.xml": b"", "word/vbaProject.bin": b""}), "plain"),
        ("week.ics", b"no calendar", "not a calendar file"),
        ("dump.zip", b"PK\x03\x04 broken", "damaged"),
        ("dump.zip", archive({"a.exe": b"a", "inner.zip": b"a"}), "no document in it"),
    ],
)
def test_a_file_that_is_not_what_it_says(
    lumi: TestClient, store: SettingsStore, name: str, content: bytes, reason: str
) -> None:
    upload = send(lumi, name, content)
    assert upload["status"] == "blocked" and reason in upload["note"]
    assert list((store.current.data_folder / "uploads").iterdir()) == []
    assert lumi.get(f"{API}/jobs").json()["total"] == 0


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("setup.exe", b"MZ", "document type"),
        ("a.pages", b"x", "document type"),
        ("a.txt", b"", "empty"),
    ],
)
def test_a_file_that_is_refused_at_once(
    lumi: TestClient, name: str, content: bytes, reason: str
) -> None:
    assert reason in str(begin(lumi, name, content))


def test_an_archive_that_unpacks_to_a_huge_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload_service, "MOST_UNPACKED_BYTES", 1000)
    file = tmp_path / "bomb"
    file.write_bytes(archive({"a.txt": b"a" * 2000}))
    assert "far more" in check_content(file, "bomb.zip")
    monkeypatch.setattr(upload_service, "MOST_DOCUMENT_BYTES", 1000)
    document = upload_service.read_document(file, "bomb.zip", "a.txt", "UTC")
    assert not document.entries and "more than" in document.problems[0]


def test_a_long_import_can_be_cancelled_and_go_on(lumi: TestClient) -> None:
    content = archive({f"note {number:03}.txt": f"Text {number}".encode() for number in range(300)})
    send(lumi, "many.zip", content)
    while len(notes(lumi)) < 5:
        time.sleep(0.01)
    started = time.monotonic()
    assert lumi.get(f"{API}/status").status_code == 200
    assert time.monotonic() - started < 0.5
    job_id = lumi.get(f"{API}/uploads").json()["uploads"][0]["job"]["id"]
    cancelled = lumi.post(f"{API}/jobs/{job_id}/cancel").json()
    assert cancelled["status"] == "cancelled" and "of 300" in cancelled["note"]
    total = len(notes(lumi))
    assert 0 < total < 300
    lumi.post(f"{API}/jobs/{job_id}/retry")
    job = imported(lumi)
    assert job["note"] == f"{300 - total} added, {total} were there already"


def test_a_large_document_is_read_in_another_process(
    lumi: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload_service, "HEAVY_BYTES", 10)
    send(lumi, "large.txt", b"Some words. " * 20)
    assert imported(lumi)["note"] == "1 added"


def test_removing_an_upload(lumi: TestClient, store: SettingsStore) -> None:
    content = b"text " * 100
    upload = begin(lumi, "a.txt", content)
    path = f"{API}/uploads/{upload['id']}"
    lumi.put(f"{path}/piece", params={"start": 0}, content=content[:100])
    assert lumi.delete(path).status_code == 204
    assert lumi.get(f"{API}/uploads").json()["uploads"] == []
    assert list((store.current.data_folder / "uploads").iterdir()) == []
    assert lumi.put(f"{path}/piece", params={"start": 100}, content=b"a").status_code == 404


# Reminders and the feed through the API


def add_reminder(client: TestClient, at: datetime, **more: Any) -> dict[str, Any]:
    start = {"at": at.isoformat(), "zone": "Asia/Kolkata"}
    record = {"kind": "reminder", "title": "Send budget", "start": start, **more}
    body = {"save_id": str(uuid4()), "record": record}
    answer = client.post(f"{API}/records", json=body)
    assert answer.status_code == 201, answer.text
    saved: dict[str, Any] = answer.json()["record"]
    return saved


def test_a_reminder_rings_until_it_is_seen(lumi: TestClient) -> None:
    soon = datetime.now(UTC) + timedelta(seconds=0.4)
    saved = add_reminder(lumi, soon)
    [item] = lumi.get(f"{API}/reminders").json()["items"]
    assert item["reminder"]["id"] == saved["id"] and item["last"] is None
    assert datetime.fromisoformat(item["next_at"]) == soon

    unseen: list[dict[str, Any]] = []
    while not unseen:
        unseen = lumi.get(f"{API}/jobs").json()["unseen"]
    assert unseen[0]["title"] == "Send budget" and unseen[0]["missed"] == ""
    lumi.post(f"{API}/jobs/{unseen[0]['id']}/seen")
    assert lumi.get(f"{API}/jobs").json()["unseen"] == []
    [item] = lumi.get(f"{API}/reminders").json()["items"]
    assert item["next_at"] is None and item["last"]["status"] == "done"

    lumi.delete(f"{API}/records/{saved['id']}")
    assert lumi.get(f"{API}/reminders").json()["items"] == []
    assert lumi.get(f"{API}/jobs").json()["total"] == 1  # The history stays.


def test_paused_jobs_say_why_they_wait(lumi: TestClient, store: SettingsStore) -> None:
    assert lumi.put(f"{API}/jobs/paused", json={"kinds": ["import"]}).status_code == 204
    send(lumi, "a.txt", b"hello")
    time.sleep(0.1)
    found = lumi.get(f"{API}/jobs").json()
    assert found["paused"] == ["import"] and found["counts"] == {"waiting": 1}
    assert found["jobs"][0]["waits_for"] == "pause"
    lumi.put(f"{API}/jobs/paused", json={"kinds": []})
    assert imported(lumi)["waits_for"] == ""


def test_the_feed_carries_everything(app: FastAPI, lumi: TestClient) -> None:
    async def work() -> list[dict[str, Any]]:
        lines: list[dict[str, Any]] = []
        async for news in app.state.jobs.feed.follow(5):
            for about, item in news:
                lines.append({"about": about, "status": item.status})
                if about == "job" and item.status == "done":
                    return lines
            if not news:
                asyncio.get_running_loop().run_in_executor(None, send, lumi, "a.txt", b"hello")
        return lines

    # The test client cannot read an endless answer, so the feed itself is asked here.
    assert lumi.portal
    lines = lumi.portal.call(work)
    assert {line["about"] for line in lines} == {"job", "upload"}
    assert json.dumps(lines[-1]) == '{"about": "job", "status": "done"}'


def test_results_are_used_again_only_while_nothing_changed(
    lumi: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import calendar

    calls = 0
    original = calendar.read_calendar

    async def counted(*arguments: Any) -> Any:
        nonlocal calls
        calls += 1
        return await original(*arguments)

    monkeypatch.setattr(calendar, "read_calendar", counted)
    query = {"first": "2026-03-01", "last": "2026-03-07", "zone": "UTC"}
    for _ in range(3):
        assert lumi.get(f"{API}/calendar", params=query).json()["items"] == []
    assert calls <= 2  # The runner may save its first plan in between.
    send(lumi, "week.ics", CALENDAR)
    imported(lumi)
    items = lumi.get(f"{API}/calendar", params=query).json()["items"]
    assert [item["title"] for item in items] == ["Partner call"]
