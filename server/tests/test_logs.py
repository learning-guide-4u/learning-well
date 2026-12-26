import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import LumiError
from app.core.logs import configure_logging, set_log_level
from app.core.observability import Recorder
from app.core.redaction import Redactor

logger = logging.getLogger("app.test")


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level, raise_exceptions = root.handlers[:], root.level, logging.raiseExceptions
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)
    logging.raiseExceptions = raise_exceptions
    for name in ("app", "uvicorn"):
        logging.getLogger(name).setLevel(logging.NOTSET)


def entries(folder: Path) -> list[dict[str, Any]]:
    lines = (folder / "logs" / "lumi.log").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_message_reaches_the_terminal_and_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(tmp_path, "info", Redactor())
    logger.info("Opened %s", "योजना 🚀")

    assert "INFO    Opened" in capsys.readouterr().err
    entry = entries(tmp_path)[0]
    assert entry["message"] == "Opened योजना 🚀"
    assert entry["level"] == "info"
    assert entry["source"] == "app.test"
    assert entry["time"].endswith("+00:00")


def test_file_entry_names_its_run(tmp_path: Path) -> None:
    configure_logging(tmp_path, "info", Redactor())
    with Recorder().run("work") as run:
        logger.info("inside")
    logger.info("outside")

    inside, outside = entries(tmp_path)
    assert inside["run_id"] == str(run.run_id)
    assert "run_id" not in outside


def test_level_can_change_while_running(tmp_path: Path) -> None:
    configure_logging(tmp_path, "error", Redactor())
    logger.info("first")
    set_log_level("debug")
    logger.debug("second")

    assert [entry["message"] for entry in entries(tmp_path)] == ["second"]


def test_other_libraries_only_log_warnings(tmp_path: Path) -> None:
    configure_logging(tmp_path, "debug", Redactor())
    logging.getLogger("some.library").info("details")
    logging.getLogger("some.library").warning("problem")

    assert [entry["message"] for entry in entries(tmp_path)] == ["problem"]


def test_secrets_are_hidden_everywhere(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(tmp_path, "info", Redactor(["my-secret-token"]))
    try:
        raise LumiError("Refused my-secret-token")
    except LumiError:
        logger.exception("Failed with %s", "my-secret-token")

    written = (tmp_path / "logs" / "lumi.log").read_text(encoding="utf-8")
    assert "my-secret-token" not in written + capsys.readouterr().err
    assert "LumiError: Refused [hidden]" in written


def test_error_from_a_library_does_not_repeat_user_text(tmp_path: Path) -> None:
    configure_logging(tmp_path, "info", Redactor())
    try:
        try:
            raise ValueError("Dear diary")
        except ValueError as error:
            raise RuntimeError("Dear diary again") from error
    except RuntimeError:
        logger.exception("Could not save the note")

    entry = entries(tmp_path)[0]
    assert "RuntimeError" in entry["error"] and "ValueError" in entry["error"]
    assert "test_logs.py" in entry["error"]


def test_message_cannot_fake_a_second_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(tmp_path, "info", Redactor())
    logger.info("name: %s", "a\n10:00:00 ERROR fake \x1b[31m")

    assert capsys.readouterr().err.count("\n") == 1
    assert len(entries(tmp_path)) == 1


def test_bad_or_long_messages_do_not_break_logging(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(tmp_path, "info", Redactor())
    logger.info("Count %d", "private words")
    logger.info("x" * 5_000)
    logger.info("\ud800")

    first, second, _ = entries(tmp_path)
    assert "private words" not in first["message"] + capsys.readouterr().err
    assert second["message"].endswith("(5000 characters)")
