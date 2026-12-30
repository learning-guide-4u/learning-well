"""Commands: setup, run, open, get-model, settings, activity, load-samples, hooks, mcp,
undo-upgrade, verify-log and restore.
"""

import argparse
import asyncio
import json
import logging
import secrets
import socket
import subprocess
import sys
import webbrowser
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from types import FrameType
from typing import Any
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn

from app.core.data_folder import create_data_folder, open_data_folder
from app.core.database import Database, undo_upgrade, upgrade_database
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
from app.repositories.hooks import HookStore
from app.repositories.records import RecordStore
from app.repositories.safety import check_file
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


def run(home: Path, overrides: dict[str, str]) -> None:
    environment = load_environment(home)
    if finish_erasing(home):
        print("Your data was still being erased when Lumi stopped. Now it is gone.")
    store = SettingsStore(home, environment, overrides)
    api_token = load_api_token(environment)
    settings = store.current
    open_data_folder(settings.data_folder)
    redactor = Redactor(find_secrets(environment))
    recorder.configure(settings.data_folder, redactor)
    with recorder.run("start-up", port=settings.api_port):
        require_free_port(settings.api_port)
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
    app = create_app(store, api_token, keys)
    config = uvicorn.Config(
        app,
        host=HOST,
        port=settings.api_port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=2,
    )
    # Ctrl+C is the usual way to stop Lumi. The server passes it on after it has stopped properly.
    with suppress(KeyboardInterrupt):
        LumiServer(config).run()
    logger.info("Lumi has stopped")


class LumiServer(uvicorn.Server):
    """Ends the live feed and the open replies first, so that stopping Lumi is quick."""

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        self.config.app.state.end_streams()  # type: ignore[union-attr]
        super().handle_exit(sig, frame)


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
    backup = restore(home, store, file, confirmed)
    print("Everything from the export is back. Start Lumi: python -m app run")
    if backup:
        print(f"What was there before is in the backup {backup}")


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
