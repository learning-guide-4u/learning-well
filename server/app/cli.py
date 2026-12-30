"""All commands of Lumi. `python -m app --help` lists them."""

import argparse
import asyncio
import json
import logging
import secrets
import socket
import subprocess
import sys
import webbrowser
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread
from time import monotonic
from types import FrameType
from typing import Any
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from fastapi import FastAPI

from app.api.web import find_web
from app.core.crashes import CrashReports, add_state, mark_running, mark_stopped
from app.core.data_folder import create_data_folder, open_data_folder
from app.core.database import (
    DATABASE_NAME,
    Database,
    back_up,
    find_damage,
    fingerprint,
    made_at,
    repair_database,
    undo_upgrade,
    upgrade_database,
)
from app.core.errors import LumiError
from app.core.logs import configure_logging, set_log_level
from app.core.observability import (
    FOLDER_NAME,
    StepRecord,
    latest_runs,
    read_run,
    recorder,
    total_cost,
)
from app.core.providers import ANY_KEY, KeyRing
from app.core.redaction import Redactor, find_secrets
from app.core.sessions import SessionSigner
from app.core.settings import (
    TOKEN_VARIABLE,
    Settings,
    SettingsStore,
    load_api_token,
    load_environment,
    lumi_home,
)
from app.main import create_app
from app.repositories.evaluation import QualityTest
from app.repositories.hooks import HookStore
from app.repositories.records import RecordStore
from app.repositories.safety import check_file
from app.services.assistants import NOW
from app.services.drills import DRILLS, run_drill
from app.services.evaluation import (
    CATEGORIES,
    Evaluation,
    changed_assistants,
    result_of,
    save_wording,
    tested_wording,
    texts_of,
)
from app.services.hooks import add_hook, script_folders
from app.services.leaving import finish_erasing, restore
from app.services.meaning import Meaning
from app.services.outside import serve
from app.services.sample_data import Report, load_sample_data

logger = logging.getLogger(__name__)

# Only programs on this computer can reach this address.
HOST = "127.0.0.1"


def setup(home: Path, data_folder: str | None) -> None:
    """Create the .env file, the API token and the data folder. Safe to run again."""
    home.mkdir(parents=True, exist_ok=True)
    env_file = home / ".env"
    existing = env_file.read_text(encoding="utf-8-sig") if env_file.exists() else ""
    missing = ""
    if TOKEN_VARIABLE not in load_environment(home):
        missing += f"{TOKEN_VARIABLE}={secrets.token_urlsafe(32)}\n"
    if ANY_KEY not in existing:
        missing += f"# A key of any provider, such as Claude, ChatGPT or Gemini:\n{ANY_KEY}=\n"
    if missing:
        if existing and not existing.endswith("\n"):
            existing += "\n"
        env_file.touch(mode=0o600)
        env_file.write_text(existing + missing, encoding="utf-8")
    store = SettingsStore(home, load_environment(home))
    if data_folder is not None:
        chosen = Path(data_folder).expanduser().absolute()
        create_data_folder(chosen)
        store.update({"data_folder": str(chosen)})
    else:
        create_data_folder(store.saved.data_folder)
    print("Lumi is ready.")
    print(f"  Settings file: {store.file}")
    print(f"  Data folder:   {store.saved.data_folder}")
    print(f"  API token:     {TOKEN_VARIABLE} in {env_file}")
    print(f"  LLM key:       put it behind {ANY_KEY}= in the same file")
    if not Meaning(home).is_ready:
        print("To search documents by meaning too, run once: python -m app get-model")


def get_model(home: Path) -> None:
    """Download the small model that compares meanings. It then works offline."""
    meaning = Meaning(home)
    if not meaning.is_ready:
        print("Downloading the model for the search by meaning, about 90 MB.")
        meaning.download()
    print(f"The model is in {meaning.folder}. From now on it works without the internet.")


def start(home: Path) -> None:
    """Do all that is needed to use Lumi: prepare it, start it and open it."""
    if find_web() is None:
        raise LumiError(
            "The screens are not built yet. In the folder client, run: npm.cmd run build"
        )
    environment = load_environment(home)
    if TOKEN_VARIABLE not in environment:
        setup(home, None)
        environment = load_environment(home)
    settings = SettingsStore(home, environment).current
    if not settings.data_folder.exists():
        create_data_folder(settings.data_folder)
    own_page = f"http://{HOST}:{settings.api_port}"
    if is_answering(settings.api_port):
        print("Lumi is running already.")
        open_page(home, own_page)
        return
    print("Press Ctrl+C to stop Lumi.")
    run(home, {}, lambda: open_page(home, own_page))


def run(
    home: Path, overrides: dict[str, str], when_ready: Callable[[], None] | None = None
) -> None:
    environment = load_environment(home)
    if finish_erasing(home):
        print("Your data was still being erased when Lumi stopped. Now it is gone.")
    store = SettingsStore(home, environment, overrides)
    api_token = load_api_token(environment)
    settings = store.current
    open_data_folder(settings.data_folder)
    redactor = Redactor(find_secrets(environment))
    recorder.configure(settings.data_folder, redactor)
    recovery: float | None = None
    with recorder.run("start-up", port=settings.api_port):
        require_free_port(settings.api_port)
        if mark_running(settings.data_folder):
            print("Lumi ended suddenly the last time. Checking the data ...")
            recovery = monotonic()
            CrashReports(settings.data_folder).note_sudden_stop()
            if (settings.data_folder / DATABASE_NAME).exists():
                require_whole(settings.data_folder)
        configure_logging(settings.data_folder, settings.log_level, redactor)
        with recorder.step("database upgrade") as step:
            step.add(changed=upgrade_database(settings.data_folder))
    store.listeners.append(lambda changed: set_log_level(changed.log_level))
    logger.info("Starting Lumi on http://%s:%d", HOST, settings.api_port)
    keys = KeyRing(environment, home)
    keys.listeners.append(lambda changed: redactor.add(find_secrets(changed)))
    if problem := keys.problem():
        logger.warning(problem)
    elif not keys.ready():
        logger.warning(
            "The LLM key is missing, so a chat only searches your notes and tasks. "
            "Put a key of any provider into the line %s in %s. Lumi notices it without a restart.",
            ANY_KEY,
            home / ".env",
        )
    # Requests are recorded by Lumi itself, so the web server does not log them.
    app = create_app(store, api_token, keys, find_web())
    reports: CrashReports = app.state.monitoring.crashes
    logging.getLogger().addHandler(reports)

    def ready() -> None:
        if recovery is not None:
            now = datetime.now(UTC).isoformat(timespec="seconds")
            seconds = f"{monotonic() - recovery:.1f}"
            add_state(settings.data_folder, recovered_at=now, recovery_seconds=seconds)
            logger.info("The data is whole. Lumi was back after %s s", seconds)
        if when_ready:
            Thread(target=when_ready, daemon=True).start()

    config = uvicorn.Config(
        app,
        host=HOST,
        port=settings.api_port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=2,
    )
    # Ctrl+C is the usual way to stop Lumi. The server passes it on after it has stopped properly.
    server = LumiServer(config)
    server.when_ready = ready
    with suppress(KeyboardInterrupt):
        server.run()
    mark_stopped(settings.data_folder)
    logger.info("Lumi has stopped")


class LumiServer(uvicorn.Server):
    """Ends the live feed and the open replies first, so that stopping Lumi is quick."""

    when_ready: Callable[[], None] = staticmethod(lambda: None)

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if self.started:
            self.when_ready()

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        self.config.app.state.end_streams()  # type: ignore[union-attr]
        super().handle_exit(sig, frame)


def require_whole(data_folder: Path) -> None:
    if damage := find_damage(data_folder / DATABASE_NAME):
        raise LumiError(
            f"The database is damaged ({damage}). Nothing was changed. "
            "To go back to the newest good copy, run: python -m app repair"
        )


def require_free_port(port: int) -> None:
    with socket.socket() as test:
        try:
            test.bind((HOST, port))
        except OSError as error:
            raise LumiError(
                f"Port {port} cannot be used. Lumi may already be running. "
                "If another program uses this port, change the api_port setting."
            ) from error


def open_app(home: Path) -> None:
    """Open Lumi in the browser, already signed in, with a link that works once."""
    environment = load_environment(home)
    settings = SettingsStore(home, environment).current
    if not settings.allowed_origins:
        raise LumiError("The allowed_origins setting is empty, so no page may use Lumi.")
    page = settings.allowed_origins[0]
    own_page = f"http://{HOST}:{settings.api_port}"
    if not is_answering(urlsplit(page).port or 80) and is_answering(settings.api_port):
        if find_web():
            page = own_page
    page_port = urlsplit(page).port or 80
    if not is_answering(settings.api_port):
        raise LumiError(
            f"Nothing answers on port {settings.api_port}. "
            "Start the server first: python -m app run"
        )
    if not is_answering(page_port):
        raise LumiError(
            f"Nothing answers at {page}. "
            "Start the client first: npm.cmd start, in the client folder"
        )
    open_page(home, page)


def open_page(home: Path, page: str) -> None:
    """Open a page of Lumi with a link that signs in, and that works once."""
    environment = load_environment(home)
    settings = SettingsStore(home, environment).current
    code = SessionSigner(load_api_token(environment)).create_link_code()
    # The browser never sends the part after # to a server, so the code stays out of its logs.
    values = urlencode({"backend": f"{HOST}:{settings.api_port}", "code": code})
    link = f"{page}/connect#{values}"
    print("Opening Lumi in your browser.")
    if not webbrowser.open(link):
        print(f"The browser did not open. Open this link within a minute. It works once:\n{link}")


def offer_tools(home: Path) -> None:
    """Let another program of the user ask the running Lumi, over MCP."""
    environment = load_environment(home)
    port = SettingsStore(home, environment).current.api_port
    token = load_api_token(environment)
    opener = build_opener(ProxyHandler({}))  # Never through a proxy, it stays on this computer.

    def ask(name: str, values: dict[str, Any]) -> tuple[str, bool]:
        session = SessionSigner(token).sign_in(token.get_secret_value())
        content = {"values": {key: str(value) for key, value in values.items()}}
        request = Request(
            f"http://{HOST}:{port}/api/v1/outside/{quote(name, safe='')}",
            json.dumps(content).encode(),
            {
                "Authorization": f"Bearer {session.token.get_secret_value()}",
                "Content-Type": "application/json",
            },
        )
        try:
            with opener.open(request, timeout=60) as response:
                said = json.load(response)
            return said["text"], said["is_wrong"]
        except URLError, TimeoutError, ValueError:
            return "Lumi is not running, or it could not answer this.", True

    serve(ask)


def is_answering(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


def go_back(home: Path, confirmed: bool) -> None:
    """Undo the last change to the database structure."""
    settings = SettingsStore(home, load_environment(home)).current
    open_data_folder(settings.data_folder)
    if not confirmed:
        raise LumiError(
            "This changes the database back to the structure of the previous release. "
            "What only the new structure can hold is lost. A backup is made first. "
            "If you are sure, run: python -m app undo-upgrade --confirm"
        )
    if is_answering(settings.api_port):
        raise LumiError("Stop Lumi first.")
    copy = undo_upgrade(settings.data_folder)
    print(f"Done. The backup is {copy}")
    print("Now start the previous release of Lumi. This release would upgrade the database again.")


def restore_export(home: Path, file: Path, confirmed: bool) -> None:
    """Bring back everything from an export."""
    store = SettingsStore(home, load_environment(home))
    open_data_folder(store.current.data_folder)
    if is_answering(store.current.api_port):
        raise LumiError("Stop Lumi first.")
    done = restore(home, store, file, confirmed)
    print(f"{sum(done.content.rows.values())} entries are back.")
    if done.is_same:
        print(f"They are exactly what was exported. Fingerprint: {done.content.code}")
    if done.content.last_change:
        last = datetime.fromisoformat(done.content.last_change).astimezone()
        print(f"The last change in it is from {last:%Y-%m-%d %H:%M}. Later ones are not in it.")
    if done.backup:
        print(f"What was there before is in the backup {done.backup}")
    print("Start Lumi: python -m app start")


def verify_log(file: Path) -> int:
    """Check an exported log. Needs neither Lumi's data nor a key."""
    try:
        content = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LumiError(f"{file} cannot be read.") from error
    result = check_file(content)
    if result.is_whole:
        print(f"{result.checked} entries checked. No change found.")
        print(f"The last seal is {result.seal}")
        print("Compare it with the one that Lumi shows. If they are equal, nothing is missing.")
        return 0
    print(f"Problem found: {result.problem}")
    return 1


def repair(home: Path, confirmed: bool) -> None:
    """Go back to the newest good copy, if the database is damaged."""
    settings = SettingsStore(home, load_environment(home)).current
    folder = settings.data_folder
    open_data_folder(folder)
    if is_answering(settings.api_port):
        raise LumiError("Stop Lumi first.")
    damage = find_damage(folder / DATABASE_NAME)
    if not damage and not confirmed:
        print("The database is whole. There is nothing to repair.")
        return
    if damage:
        print(f"The database is damaged: {damage}.")
    good, kept = repair_database(folder)
    made = made_at(good).astimezone()
    print(f"Lumi is back at the copy from {made:%Y-%m-%d %H:%M}. Later changes are not in it.")
    if kept:
        print(f"The file from before is kept: {kept}")
    add_state(folder, damage="")


def make_backup(home: Path) -> None:
    folder = SettingsStore(home, load_environment(home)).current.data_folder
    open_data_folder(folder)
    require_whole(folder)
    copy = back_up(folder, "by-hand")
    print(f"The copy is {copy}")
    show_fingerprint(home, copy)


def show_fingerprint(home: Path, file: Path | None) -> None:
    """Print a short code for the content. Two databases with the same code hold the same."""
    if file is None:
        folder = SettingsStore(home, load_environment(home)).current.data_folder
        open_data_folder(folder)
        file = folder / DATABASE_NAME
    if damage := find_damage(file):
        raise LumiError(f"{file} cannot be read ({damage}).")
    found = fingerprint(file)
    print(f"Fingerprint: {found.code}")
    print(", ".join(f"{name}: {count}" for name, count in found.rows.items() if count))


def show_health(home: Path) -> None:
    app, close = offline_app(home)
    try:
        for item in asyncio.run(with_closing(app.state.monitoring.health(), close)):
            sign = {"good": "ok     ", "note": "look at", "problem": "PROBLEM"}[item.state]
            print(f"{sign}  {item.name}: {item.says}")
    except OSError as error:
        raise LumiError("The data folder cannot be read.") from error


def offline_app(home: Path) -> tuple[FastAPI, Callable[[], Awaitable[None]]]:
    """All parts of Lumi, without the web server and without work in the background."""
    environment = load_environment(home)
    store = SettingsStore(home, environment)
    folder = store.current.data_folder
    open_data_folder(folder)
    upgrade_database(folder)
    recorder.configure(folder, Redactor(find_secrets(environment)))
    app = create_app(store, load_api_token(environment), KeyRing(environment, home))
    return app, app.state.close


async def with_closing[T](work: Awaitable[T], close: Callable[[], Awaitable[None]]) -> T:
    try:
        return await work
    finally:
        await close()


def check_quality(home: Path, repeats: int, most_usd: str, saves: bool, every: bool) -> int:
    """Test the wording of the prompts. 0: fine, 1: worse, 3: not enough proof."""
    changed = changed_assistants()
    app, close = offline_app(home)
    testing: Evaluation = app.state.evaluation

    async def work() -> int:
        try:
            order = await app.state.gateway.order()
            usable = [model for model in order if not app.state.gateway.problem(model)]
            if not usable:
                raise LumiError("This needs a language model. Put a key into the .env file first.")
            content: dict[str, Any] = {
                "model": usable[0].id,
                "assistant": changed[0] if len(changed) == 1 and not every else "",
                "repeats": repeats,
                "most_usd": most_usd,
            }
            if changed:
                content |= {"old": tested_wording()["texts"], "new": texts_of(NOW)}
                print(f"Changed since the last test: {', '.join(changed)}")
            test = QualityTest("compare" if changed else "test", content)
            await testing.store.add(test)

            async def report(done: int, total: int, note: str) -> None:
                print(f"\r{note}", end="", flush=True)

            print(f"Asking {usable[0].name}. The limit is ${most_usd}.")
            await testing.run(test, report)
            print()
            test = await testing.store.test(test.id)
            if test.status != "done":
                raise LumiError(test.problem)
            result = result_of((await testing.store.scores([test.id]))[test.id])
            for part in result.categories:
                old = f"{part.old.middle:.2f} -> " if part.old else ""
                new = part.new
                print(
                    f"  {CATEGORIES[part.category]:<20} {old}{new.middle:.2f}"
                    f"  (likely {new.low:.2f} to {new.high:.2f})"
                )
            print(result.says)
            if result.is_passed is False:
                compared = result.whole and result.whole.comparison
                unsure = compared and compared.verdict == "unsure" and not compared.broken
                is_worse = any(
                    part.comparison and part.comparison.verdict == "worse"
                    for part in result.categories
                )
                return 3 if unsure and not is_worse else 1
            if saves:
                save_wording(test, result)
                print("Saved as the tested wording. Commit the file baseline.json with the change.")
            return 0
        finally:
            await app.state.gateway.saved()
            await close()

    return asyncio.run(work())


def drill() -> int:
    """Break a practice copy of Lumi in all known ways. Return 1 if one drill fails."""
    print("Each drill breaks a practice copy in a temporary folder. Your data is not touched.")
    failed = 0
    for item in DRILLS:
        outcome = asyncio.run(run_drill(item))
        failed += not outcome.is_passed
        sign = "ok    " if outcome.is_passed else "FAILED"
        print(f"\n{sign}  {item.name}")
        print(f"        Must be true: {item.target}, within {item.seconds:g} s")
        print(f"        Took {outcome.seconds:.1f} s. {outcome.says}")
    print(f"\n{len(DRILLS) - failed} of {len(DRILLS)} drills passed.")
    return 1 if failed else 0


def load_samples(home: Path, folder: Path) -> None:
    """Add the sample data to the database. Safe to run again, also while Lumi is running."""
    environment = load_environment(home)
    data_folder = SettingsStore(home, environment).current.data_folder
    open_data_folder(data_folder)
    recorder.configure(data_folder, Redactor(find_secrets(environment)))
    upgrade_database(data_folder)

    async def load() -> Report:
        database = Database(data_folder)
        try:
            return await load_sample_data(folder, RecordStore(database))
        finally:
            await database.close()

    with recorder.run("load samples") as run:
        report = asyncio.run(load())
        run.add(added=report.added.total(), problems=len(report.problems))
    added = ", ".join(f"{kind}: {count}" for kind, count in report.added.items()) or "nothing new"
    print(f"Added {added}.")
    if report.already_there:
        print(f"{report.already_there} entries were loaded before and stay as they are.")
    if report.completed:
        print(f"{report.completed} of them got the details that Lumi could not store before.")
    for name, fields in report.left_out.items():
        if fields:
            print(f"{name}: Lumi cannot store these fields yet: {', '.join(sorted(fields))}.")
    for problem in report.problems:
        print(problem)


def manage_hooks(home: Path, options: argparse.Namespace) -> None:
    """Add, remove or list the scripts that are told about changes."""
    data_folder = SettingsStore(home, load_environment(home)).current.data_folder
    open_data_folder(data_folder)
    upgrade_database(data_folder)

    async def work() -> None:
        database = Database(data_folder)
        store = HookStore(database)
        try:
            if options.action == "add":
                hook = await add_hook(store, options.name, options.on, options.script)
                print(f"Added. {hook.name} hears about: {', '.join(hook.changes)}")
                print("From now on Lumi itself never changes files in these folders:")
                for folder in script_folders([hook]):
                    print(f"  {folder}")
            elif options.action == "remove":
                await store.remove(options.name)
                print("Removed.")
            elif options.action == "told":
                messages, total = await store.messages(0, 20)
                for item in reversed(messages):
                    time = item.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
                    answer = item.answer.splitlines()[-1] if item.answer else ""
                    print(f"{time}  {item.status:<8} {item.change:<15} {item.hook}  {answer}")
                print(f"{total} messages in all.")
            else:
                for hook in await store.all():
                    print(f"{hook.name}: {', '.join(hook.changes)}")
                    print(f"  {subprocess.list2cmdline(hook.command)}")
        finally:
            await database.close()

    asyncio.run(work())


def show_settings(home: Path) -> None:
    store = SettingsStore(home, load_environment(home))
    for name in Settings.model_fields:
        print(f"{name} = {getattr(store.current, name)}  ({store.sources[name]})")


def show_activity(home: Path, run_id: str | None) -> None:
    """List the latest runs, or show the steps of one run."""
    data_folder = SettingsStore(home, load_environment(home)).current.data_folder
    open_data_folder(data_folder)
    if run_id:
        steps = read_run(data_folder, run_id)
        for step in steps:
            print(describe_step(step))
            for name, value in step.details.items():
                print(f"    {name}: {value}")
        print(f"Total cost: ${total_cost(steps)}")
        return
    for latest_id in latest_runs(data_folder, 10):
        try:
            print(f"{describe_step(read_run(data_folder, latest_id)[0])}  {latest_id}")
        except LumiError as error:
            print(f"{error}  {latest_id}")
    print(f"Folder: {data_folder / FOLDER_NAME}")


def describe_step(step: StepRecord) -> str:
    started = step.started_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    duration = "" if step.duration_ms is None else f"{step.duration_ms} ms"
    text = f"{started}  {step.status:<10}  {duration:>10}  {step.name}"
    return f"{text}  ({step.error})" if step.error else text


def parse_override(text: str) -> tuple[str, str]:
    name, separator, value = text.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError("use name=value")
    return name.strip(), value.strip()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app", description="Lumi server")
    commands = parser.add_subparsers(dest="command", required=True)
    setup_parser = commands.add_parser("setup", help="prepare Lumi on this computer")
    setup_parser.add_argument("--data-folder", help="where to keep your data")
    commands.add_parser("start", help="prepare Lumi if needed, start it and open it")
    commands.add_parser("get-model", help="download the model for the search by meaning, once")
    run_parser = commands.add_parser("run", help="start the server")
    run_parser.add_argument(
        "--set",
        dest="overrides",
        metavar="NAME=VALUE",
        type=parse_override,
        action="append",
        default=[],
        help="change a setting for this run only",
    )
    commands.add_parser("open", help="open Lumi in the browser, already signed in")
    back_parser = commands.add_parser(
        "undo-upgrade", help="change the database back for the previous release"
    )
    back_parser.add_argument("--confirm", action="store_true", help="do it")
    samples_parser = commands.add_parser("load-samples", help="add the sample data")
    samples_parser.add_argument("folder", type=Path, help="the folder with the sample data")
    verify_parser = commands.add_parser("verify-log", help="check an exported log for changes")
    verify_parser.add_argument("file", type=Path, help="the file from the Audit log screen")
    restore_parser = commands.add_parser("restore", help="bring back everything from an export")
    restore_parser.add_argument("file", type=Path, help="the zip file")
    restore_parser.add_argument("--confirm", action="store_true", help="replace what is there")
    commands.add_parser("backup", help="copy the database now, and check the copy")
    repair_parser = commands.add_parser("repair", help="replace a damaged database by a good copy")
    repair_parser.add_argument(
        "--confirm",
        action="store_true",
        help="go back to the last copy, also if nothing is damaged",
    )
    print_parser = commands.add_parser("fingerprint", help="show a short code for all the data")
    print_parser.add_argument("file", nargs="?", type=Path, help="a copy, to compare it")
    commands.add_parser("health", help="say in plain words how Lumi is")
    commands.add_parser("drill", help="break a practice copy, and see how Lumi recovers")
    quality_parser = commands.add_parser(
        "check-quality", help="test the prompts, before a change is shared"
    )
    quality_parser.add_argument("--repeats", type=int, default=3, help="answers for each question")
    quality_parser.add_argument("--most-usd", default="2.00", help="stop at this cost")
    quality_parser.add_argument("--save", action="store_true", help="remember what was tested")
    quality_parser.add_argument("--all", action="store_true", help="also ask unchanged assistants")
    commands.add_parser("mcp", help="let another program use Lumi's tools, over MCP")
    commands.add_parser("settings", help="show each setting and where it comes from")
    activity_parser = commands.add_parser("activity", help="show what Lumi did")
    activity_parser.add_argument("run_id", nargs="?", help="show the steps of one run")
    hooks_parser = commands.add_parser("hooks", help="tell your own scripts about changes")
    actions = hooks_parser.add_subparsers(dest="action")
    add_parser = actions.add_parser("add", help="add a script")
    add_parser.add_argument("name", help="your name for it")
    add_parser.add_argument(
        "--on",
        action="append",
        required=True,
        metavar="CHANGE",
        help="such as task.completed, or task for every change of a task. Can be repeated",
    )
    add_parser.add_argument("script", nargs="+", help="the script, and what to start it with")
    remove_parser = actions.add_parser("remove", help="remove a script")
    remove_parser.add_argument("name")
    actions.add_parser("list", help="show the scripts")
    actions.add_parser("told", help="show what the scripts were told")
    options = parser.parse_args(arguments)

    home = lumi_home()
    try:
        if options.command == "setup":
            setup(home, options.data_folder)
        elif options.command == "start":
            start(home)
        elif options.command == "backup":
            make_backup(home)
        elif options.command == "repair":
            repair(home, options.confirm)
        elif options.command == "fingerprint":
            show_fingerprint(home, options.file)
        elif options.command == "health":
            show_health(home)
        elif options.command == "drill":
            return drill()
        elif options.command == "check-quality":
            return check_quality(home, options.repeats, options.most_usd, options.save, options.all)
        elif options.command == "get-model":
            get_model(home)
        elif options.command == "run":
            run(home, dict(options.overrides))
        elif options.command == "open":
            open_app(home)
        elif options.command == "undo-upgrade":
            go_back(home, options.confirm)
        elif options.command == "load-samples":
            load_samples(home, options.folder)
        elif options.command == "verify-log":
            return verify_log(options.file)
        elif options.command == "restore":
            restore_export(home, options.file, options.confirm)
        elif options.command == "mcp":
            offer_tools(home)
        elif options.command == "hooks":
            manage_hooks(home, options)
        elif options.command == "activity":
            show_activity(home, options.run_id)
        else:
            show_settings(home)
    except LumiError as error:
        print(f"Lumi could not continue.\n{error}", file=sys.stderr)
        return 2
    return 0
