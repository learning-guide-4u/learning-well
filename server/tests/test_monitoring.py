"""What Lumi says about itself, and how it recovers when something breaks."""

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from uuid import uuid7

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.exceptions import HTTPException

from app import cli
from app.core import crashes
from app.core.crashes import CrashReports, add_state, mark_running, mark_stopped, read_state
from app.core.database import (
    BACKUP_FOLDER,
    DATABASE_NAME,
    KEPT_DAILY,
    back_up,
    back_up_daily,
    find_damage,
    fingerprint,
    last_backup,
    repair_database,
)
from app.core.errors import LumiError
from app.core.observability import recorder
from app.core.providers import KeyRing
from app.core.settings import SettingsError, SettingsStore
from app.main import create_app
from app.repositories.usage import ModelCall
from app.services import keeping, monitoring
from app.services.drills import DRILLS, Drill, run_drill
from app.services.keeping import send_reports
from tests.conftest import TOKEN, LocalClient, sign_in
from tests.fake_models import FakeModels, use, used
from tests.test_assistants import OPUS, client, fakes, say
from tests.test_cli import home

__all__ = ["client", "fakes", "home"]
API = "/api/v1"
SECRET = "My sister Anna lives in Pune"


# Finding a run


def test_a_request_is_found_without_its_private_text(client: TestClient) -> None:
    with recorder.run("job", kind="import", reason=SECRET, tries=2) as run:
        with recorder.step("ask model", model="x/y", result=SECRET):
            pass
    found = client.get(f"{API}/activity/{run.run_id}").json()
    assert (found["what"], found["status"]) == ("Job", "ok")
    assert found["steps"][0]["details"] == {"kind": "import", "tries": "2"}
    assert [step["depth"] for step in found["steps"]] == [0, 1]
    assert found["hidden"] == 2 and SECRET not in json.dumps(found)

    # The id that every answer carries leads to the request.
    run_id = client.get(f"{API}/status").headers["X-Run-Id"]
    request = client.get(f"{API}/activity/{run_id}").json()
    assert request["steps"][0]["details"]["action"] == "v1.system.read_status"


def test_an_error_shows_its_kind_but_not_its_words(client: TestClient) -> None:
    with pytest.raises(LumiError), recorder.run("job") as run:
        raise LumiError(SECRET)
    found = client.get(f"{API}/activity/{run.run_id}").json()
    assert found["steps"][0]["details"] == {"error": "LumiError"}


def test_an_answer_is_found_with_its_cost(client: TestClient, fakes: FakeModels) -> None:
    fakes.answers[OPUS] = [
        [use("add_task", title=SECRET), used(1000, 50)],
        ["Added.", used(1200, 10)],
    ]
    reply = say(client, SECRET)
    found = client.get(f"{API}/activity/{reply['id']}").json()
    assert found["what"] == "Answer in a chat" and float(found["usd"]) > 0
    names = [step["name"] for step in found["steps"]]
    assert names == ["Ask the model", "Ask the model", "Added"]
    assert found["steps"][-1]["details"] == {"kind": "task"}
    assert SECRET not in json.dumps(found)

    recent = client.get(f"{API}/activity").json()
    assert recent["items"][0]["id"] == reply["id"] and recent["items"][0]["calls"] == 2
    assert SECRET not in json.dumps(recent)


def test_an_unknown_run_says_why(client: TestClient) -> None:
    missing = client.get(f"{API}/activity/{uuid7()}")
    assert missing.status_code == 404 and "90 days" in missing.json()["error"]["message"]
    wrong = client.get(f"{API}/activity/812")
    assert wrong.status_code == 400 and "36 characters" in wrong.json()["error"]["message"]


def test_a_run_of_a_workflow_does_not_show_the_names_of_the_user(
    app: FastAPI, client: TestClient
) -> None:
    from app.repositories.runs import Run, RunStep

    run = Run("workflow", SECRET, {}, {})
    run.root_id = run.id

    async def add() -> None:
        await app.state.runs.store.add(run)
        step = RunStep(run.id, "a", SECRET, 0, "done", ms=5, output={"text": SECRET})
        await app.state.runs.store.save_step(step)

    assert client.portal
    client.portal.call(add)
    found = client.get(f"{API}/activity/{run.id}").json()
    assert (found["what"], found["steps"][0]["name"]) == ("Workflow", "Step 1")
    assert SECRET not in json.dumps(found)


# Costs


def spend(app: FastAPI, client: TestClient, days: dict[int, float]) -> None:
    async def add() -> None:
        for back, usd in days.items():
            call = ModelCall(uuid7(), OPUS, "reply", cost=int(usd * 10**12))
            call.started_at = datetime.now(UTC) - timedelta(days=back)
            await app.state.gateway.usage.save_call(call, {"sent": []}, None)

    assert client.portal
    client.portal.call(add)


def test_the_cost_report(app: FastAPI, client: TestClient) -> None:
    empty = client.get(f"{API}/costs").json()
    assert (empty["end"], empty["quarter"], empty["totals"], empty["so_far"]) == (None, None, [], 0)

    spend(app, client, {0: 0.5, 1: 2, 2: 1, 4: 3, 6: 1})  # Day 3 and 5 were quiet, and count.
    report = client.get(f"{API}/costs").json()
    assert report["based_on"] == 6
    assert report["end"]["low"] <= report["end"]["middle"] <= report["end"]["high"]
    assert report["end"]["low"] >= report["so_far"] - 0.001
    assert len(report["totals"]) == 101 and report["totals"] == sorted(report["totals"])
    assert report["course"][0]["day"] == report["days"][-1]["day"]
    assert 90 * 0.4 < report["quarter"]["middle"] < 90 * 2.2


def test_too_little_data_gives_no_forecast(app: FastAPI, client: TestClient) -> None:
    spend(app, client, {0: 1, 3: 1})
    report = client.get(f"{API}/costs").json()
    assert report["based_on"] == 3 and report["end"] is None


# Health


def health(client: TestClient) -> dict[str, dict[str, str]]:
    items = client.get(f"{API}/health-report").json()["items"]
    return {item["key"]: item for item in items}


def test_health_in_plain_words(app: FastAPI, client: TestClient, store: SettingsStore) -> None:
    folder = store.current.data_folder
    assert health(client)["export"]["state"] == "note"
    assert "No model was asked" in health(client)["models"]["says"]
    client.get(f"{API}/export")
    assert "just now" in health(client)["export"]["says"]

    async def fail() -> None:
        for result in ("ok", "timeout"):
            call = ModelCall(uuid7(), OPUS, "reply", result=result)
            await app.state.gateway.usage.save_call(call, {"sent": []}, None)

    assert client.portal
    client.portal.call(fail)
    models = health(client)["models"]
    assert models["state"] == "problem" and "1 of 2 calls failed" in models["says"]

    add_state(folder, damage="yes")
    first = client.get(f"{API}/health-report").json()["items"][0]
    assert first["state"] == "problem"  # What is urgent comes first.
    assert "python -m app repair" in health(client)["backup"]["says"]


def test_a_slower_lumi_is_noticed(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    now: dict[str, list[float]] = {}

    def times(_: Path, days: list[object]) -> dict[str, list[float]]:
        return now if len(days) == 2 else {"tasks": [100.0] * 9, "rare": [1.0]}

    monkeypatch.setattr(monitoring, "_request_times", times)
    look = app.state.monitoring._look_at_speed
    assert "not enough" in look().says
    now.update(tasks=[110.0] * 9, rare=[900.0])
    assert look().state == "good"  # One slow request says nothing.
    now.update(tasks=[300.0] * 9)
    assert look().state == "note" and "3.0 times" in look().says


def test_the_times_come_from_the_activity(client: TestClient, store: SettingsStore) -> None:
    client.get(f"{API}/status")
    today = datetime.now(UTC).date()
    found = monitoring._request_times(store.current.data_folder, [today])
    assert found["v1.system.read_status"][0] > 0


# Crash reports


def raise_secret(name: str = SECRET) -> None:
    raise ValueError(f"bad value {name}")


def note(reports: CrashReports, work: Callable[[], None]) -> None:
    logger = logging.getLogger("app.test")
    logger.addHandler(reports)
    try:
        work()
    except Exception:
        logger.exception("It failed for %s", SECRET)
    finally:
        logger.removeHandler(reports)


def test_a_crash_report_holds_nothing_private(tmp_path: Path) -> None:
    reports = CrashReports(tmp_path)

    def broken() -> None:
        SettingsStore(tmp_path / SECRET, {})._combine(None)  # type: ignore[arg-type]

    note(reports, raise_secret)
    note(reports, broken)
    note(reports, broken)
    first, second = reports.all()
    assert {first.error, second.error} == {"ValueError", "AttributeError"}
    ours = first if first.error == "AttributeError" else second
    assert ours.count == 2 and ours.steps[-1].startswith("core.settings._combine:")
    text = "".join(file.read_text(encoding="utf-8") for file in reports.folder.glob("*"))
    for private in ("Anna", "Pune", "bad value", str(tmp_path), Path.home().name):
        assert private not in text


def test_an_expected_error_is_no_crash(tmp_path: Path) -> None:
    def refuse() -> None:
        raise LumiError("Wait until the reply is finished.")

    reports = CrashReports(tmp_path)
    note(reports, refuse)
    assert reports.all() == []


def test_a_damaged_report_does_not_hurt(tmp_path: Path) -> None:
    reports = CrashReports(tmp_path)
    note(reports, raise_secret)
    [file] = reports.folder.glob("*.json")
    file.write_text("{", encoding="utf-8")
    assert reports.all() == []
    note(reports, raise_secret)
    assert len(reports.all()) == 1


def test_reports_leave_only_after_a_yes(
    store: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, dict[str, Any]]] = []

    class Answer:
        def __enter__(self) -> None: ...

        def __exit__(self, *_: object) -> None: ...

    def post(request: Any, timeout: int) -> Answer:
        sent.append((request.full_url, json.loads(request.data)))
        return Answer()

    monkeypatch.setattr(crashes, "urlopen", post)
    monkeypatch.setattr(keeping, "SEND_EVERY_SECONDS", 0.01)
    reports = CrashReports(store.current.data_folder)

    async def wait() -> None:
        task = asyncio.create_task(send_reports(reports, store))
        await asyncio.sleep(0.2)
        task.cancel()

    note(reports, raise_secret)
    asyncio.run(wait())
    assert sent == []  # Off is the start.
    store.update({"share_crash_reports": True})
    note(reports, raise_secret)
    asyncio.run(wait())
    assert sent == []  # There is no address.
    store.update({"crash_report_address": "https://reports.example.com/lumi"})
    asyncio.run(wait())
    [(address, body)] = sent
    assert address == "https://reports.example.com/lumi"
    assert body == {**reports.all()[0].__dict__}  # Exactly what the screen shows.
    with pytest.raises(SettingsError):
        store.update({"crash_report_address": "http://reports.example.com"})


def test_the_screen_shows_and_clears_the_reports(app: FastAPI, client: TestClient) -> None:
    app.state.monitoring.crashes.note(ValueError(SECRET))
    found = client.get(f"{API}/health-report").json()
    assert found["reports"][0]["error"] == "ValueError"
    assert (found["is_shared"], found["has_address"], found["version"]) == (False, False, "1.0.0")
    assert health(client)["errors"]["state"] == "note"
    client.delete(f"{API}/crash-reports")
    assert client.get(f"{API}/health-report").json()["reports"] == []


def test_a_sudden_stop_is_noticed(tmp_path: Path) -> None:
    assert mark_running(tmp_path) is False
    assert mark_running(tmp_path) is True
    mark_stopped(tmp_path)
    assert mark_running(tmp_path) is False
    (tmp_path / "health.json").write_text("[", encoding="utf-8")
    assert read_state(tmp_path) == {}


# Copies and repairs


def test_one_copy_a_day_and_seven_are_kept(store: SettingsStore) -> None:
    folder = store.current.data_folder
    first = back_up_daily(folder)
    assert first and back_up_daily(folder) is None
    import os

    for back in range(1, 11):
        old = (datetime.now(UTC) - timedelta(days=back)).timestamp()
        for copy in (folder / BACKUP_FOLDER).glob("*.db"):
            os.utime(copy, (old, old))
        assert back_up_daily(folder)
    assert len([*(folder / BACKUP_FOLDER).glob("*.db")]) == KEPT_DAILY


def test_a_damaged_database_is_never_copied_over_a_good_copy(store: SettingsStore) -> None:
    folder = store.current.data_folder
    good = back_up(folder, "daily")
    damage(folder / DATABASE_NAME)
    import os

    os.utime(good, (0, 0))
    with pytest.raises(LumiError, match="damaged"):
        back_up_daily(folder)
    assert last_backup(folder) == good
    used_copy, kept = repair_database(folder)
    assert used_copy == good and kept and kept.exists()
    assert not find_damage(folder / DATABASE_NAME)


def test_without_a_copy_the_damaged_file_stays(store: SettingsStore) -> None:
    folder = store.current.data_folder
    damage(folder / DATABASE_NAME)
    with pytest.raises(LumiError, match="no good copy"):
        repair_database(folder)
    assert (folder / DATABASE_NAME).exists()


def damage(file: Path) -> None:
    with file.open("r+b") as opened:
        opened.write(b"not a database at all")


def test_the_fingerprint_follows_the_content(store: SettingsStore) -> None:
    file = store.current.data_folder / DATABASE_NAME
    before = fingerprint(file)
    with closing(sqlite3.connect(file)) as database, database:
        database.execute("VACUUM")
    assert fingerprint(file) == before
    with closing(sqlite3.connect(file)) as database, database:
        database.execute(
            "INSERT INTO cases VALUES ('a', 'own:1', '{}', 1, '2026-01-01T00:00:00+00:00')"
        )
    after = fingerprint(file)
    assert after.code != before.code and after.rows["cases"] == 1


# The drills. The commands use the same ones.


@pytest.mark.parametrize("item", DRILLS, ids=lambda item: item.name)
def test_drill(item: Drill) -> None:
    outcome = asyncio.run(run_drill(item))
    assert outcome.is_passed, outcome.says


def test_a_failed_drill_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def slow(_: Path) -> tuple[float, str]:
        return 9, "Late."

    async def broken(_: Path) -> tuple[float, str]:
        raise OSError

    items = (Drill("Slow", "-", 1, slow), Drill("Broken", "-", 1, broken))
    monkeypatch.setattr(cli, "DRILLS", items)
    assert cli.main(["drill"]) == 1
    assert "0 of 2 drills passed" in capsys.readouterr().out


# The commands


def test_start_does_everything(home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    opened: list[str] = []
    monkeypatch.setattr("app.cli.webbrowser.open", opened.append)
    monkeypatch.setattr("app.cli.find_web", lambda: tmp_path)

    def serve(self: Any) -> None:
        self.when_ready()

    monkeypatch.setattr("app.cli.LumiServer.run", serve)
    monkeypatch.setattr("app.cli.Thread", FakeThread)
    assert cli.main(["start"]) == 0
    assert (home / "data" / DATABASE_NAME).exists()
    assert "/connect#backend=" in opened[0] and opened[0].startswith("http://127.0.0.1:")

    monkeypatch.setattr("app.cli.find_web", lambda: None)
    assert cli.main(["start"]) == 2


class FakeThread:
    def __init__(self, target: Callable[[], None], daemon: bool) -> None:
        self.start = target


def test_after_a_sudden_stop_the_data_is_checked(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["setup"])
    assert cli.main(["run"]) == 0
    folder = home / "data"
    mark_running(folder)
    monkeypatch.setattr("app.cli.LumiServer.run", lambda self: self.when_ready())
    assert cli.main(["run"]) == 0
    assert read_state(folder)["recovery_seconds"]
    assert CrashReports(folder).all()[0].error == crashes.STOPPED

    assert cli.main(["backup"]) == 0
    mark_running(folder)
    damage(folder / DATABASE_NAME)
    assert cli.main(["run"]) == 2
    assert "python -m app repair" in capsys.readouterr().err
    assert cli.main(["repair"]) == 0
    assert cli.main(["run"]) == 0
    capsys.readouterr()
    assert cli.main(["repair"]) == 0
    assert "nothing to repair" in capsys.readouterr().out


def test_health_and_fingerprint_as_commands(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["setup"])
    cli.main(["run"])
    assert cli.main(["health"]) == 0
    assert "Space on the disk" in capsys.readouterr().out
    assert cli.main(["fingerprint"]) == 0
    assert "Fingerprint: " in capsys.readouterr().out
    assert cli.main(["fingerprint", "nothing.db"]) == 2


def test_check_quality_as_a_command(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["setup"])
    cli.main(["run"])
    for name in ("LLM_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert cli.main(["check-quality"]) == 2
    assert "needs a language model" in capsys.readouterr().err


# The screens


def test_lumi_serves_its_own_screens(store: SettingsStore, tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>Lumi</title>", encoding="utf-8")
    (web / "assets" / "main-abc.js").write_text("1", encoding="utf-8")
    (tmp_path / "secret.txt").write_text(SECRET, encoding="utf-8")
    app = create_app(store, SecretStr(TOKEN), KeyRing({}), web)
    with LocalClient(app, headers=sign_in(app)) as client:
        for address in ("/", "/tasks", "/monitoring/quality"):
            page = client.get(address)
            assert page.text == "<title>Lumi</title>"
            assert page.headers["X-Frame-Options"] == "DENY"
            assert page.headers["Cache-Control"] == "no-cache"
        assert "immutable" in client.get("/assets/main-abc.js").headers["Cache-Control"]
        assert client.get("/assets/gone.js").status_code == 404
        assert client.get("/api/v1/nothing").status_code == 404
        assert client.get("/api/v1/nothing").json()["error"]["code"] == "not_found"
        for trick in ("/..%2Fsecret.txt", "/%2e%2e/secret.txt", "/..%5Csecret.txt"):
            assert SECRET not in client.get(trick).text
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/docs").status_code == 200


@pytest.mark.parametrize(
    "trick", ["//host.example/share/x.js", "/%5C%5Chost.example%5Cshare", "/C:/x.js", "/a/../x.js"]
)
def test_no_address_makes_windows_call_another_computer(
    trick: str, store: SettingsStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "index.html").write_text("Lumi", encoding="utf-8")
    app = create_app(store, SecretStr(TOKEN), KeyRing({}), tmp_path)
    page = next(route for route in app.routes if getattr(route, "path", "") == "/{path:path}")

    def looked_at(path: Path) -> Path:
        raise AssertionError(f"{path} was looked at")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "resolve", looked_at)
        with pytest.raises(HTTPException) as refused:
            asyncio.run(page.endpoint(unquote(trick[1:])))  # type: ignore[attr-defined]
    assert refused.value.status_code == 404
