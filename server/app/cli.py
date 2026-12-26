"""Commands: setup, run, open, settings and activity."""

import argparse
import logging
import secrets
import socket
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import uvicorn

from app.core.data_folder import create_data_folder, open_data_folder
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
from app.core.redaction import Redactor, find_secrets
from app.core.sessions import SessionSigner
from app.core.settings import (
    LLM_KEY_VARIABLES,
    TOKEN_VARIABLE,
    Settings,
    SettingsStore,
    has_llm_key,
    load_api_token,
    load_environment,
    lumi_home,
)
from app.main import create_app

logger = logging.getLogger(__name__)

# Only programs on this computer can reach this address.
HOST = "127.0.0.1"


def setup(home: Path, data_folder: str | None) -> None:
    """Create the .env file, the API token and the data folder. Safe to run again."""
    home.mkdir(parents=True, exist_ok=True)
    env_file = home / ".env"
    if TOKEN_VARIABLE not in load_environment(home):
        existing = env_file.read_text(encoding="utf-8-sig") if env_file.exists() else ""
        if existing and not existing.endswith("\n"):
            existing += "\n"
        env_file.touch(mode=0o600)
        env_file.write_text(
            f"{existing}{TOKEN_VARIABLE}={secrets.token_urlsafe(32)}\n", encoding="utf-8"
        )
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


def run(home: Path, overrides: dict[str, str]) -> None:
    environment = load_environment(home)
    store = SettingsStore(home, environment, overrides)
    api_token = load_api_token(environment)
    settings = store.current
    open_data_folder(settings.data_folder)
    redactor = Redactor(find_secrets(environment))
    recorder.configure(settings.data_folder, redactor)
    with recorder.run("start-up", port=settings.api_port):
        require_free_port(settings.api_port)
        configure_logging(settings.data_folder, settings.log_level, redactor)
    store.listeners.append(lambda changed: set_log_level(changed.log_level))
    logger.info("Starting Lumi on http://%s:%d", HOST, settings.api_port)
    llm_key_present = has_llm_key(environment)
    if not llm_key_present:
        logger.warning(
            "The LLM key is missing, so chats will not work. Add %s to %s and restart Lumi.",
            " or ".join(LLM_KEY_VARIABLES),
            home / ".env",
        )
    # Requests are recorded by Lumi itself, so the web server does not log them.
    uvicorn.run(
        create_app(store, api_token, llm_key_present),
        host=HOST,
        port=settings.api_port,
        log_config=None,
        access_log=False,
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
    page_port = urlsplit(page).port or 80
    if not is_answering(settings.api_port):
        raise LumiError(
            f"Nothing answers on port {settings.api_port}. "
            "Start the server first: python -m app run"
        )
    if not is_answering(page_port):
        raise LumiError(
            f"Nothing answers at {page}. "
            "Start the client first: npm.cmd run dev, in the client folder"
        )
    code = SessionSigner(load_api_token(environment)).create_link_code()
    # The browser never sends the part after # to a server, so the code stays out of its logs.
    values = urlencode({"backend": f"{HOST}:{settings.api_port}", "code": code})
    link = f"{page}/connect#{values}"
    print("Opening Lumi in your browser.")
    if not webbrowser.open(link):
        print(f"The browser did not open. Open this link within a minute. It works once:\n{link}")


def is_answering(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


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
    commands.add_parser("settings", help="show each setting and where it comes from")
    activity_parser = commands.add_parser("activity", help="show what Lumi did")
    activity_parser.add_argument("run_id", nargs="?", help="show the steps of one run")
    options = parser.parse_args(arguments)

    home = lumi_home()
    try:
        if options.command == "setup":
            setup(home, options.data_folder)
        elif options.command == "run":
            run(home, dict(options.overrides))
        elif options.command == "open":
            open_app(home)
        elif options.command == "activity":
            show_activity(home, options.run_id)
        else:
            show_settings(home)
    except LumiError as error:
        print(f"Lumi could not continue.\n{error}", file=sys.stderr)
        return 2
    return 0
