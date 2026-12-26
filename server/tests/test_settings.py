import json
from pathlib import Path
from typing import Any

import pytest

from app.core.settings import (
    SettingsError,
    SettingsStore,
    Source,
    load_api_token,
    load_environment,
)


def write(home: Path, content: Any) -> None:
    text = content if isinstance(content, str) else json.dumps(content)
    (home / "settings.json").write_text(text, encoding="utf-8")


def test_defaults_are_used_when_nothing_is_set(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path, {})

    assert store.current.api_port == 8000
    assert store.current.data_folder == tmp_path / "data"
    assert set(store.sources.values()) == {Source.DEFAULT}


def test_stronger_source_wins(tmp_path: Path) -> None:
    write(tmp_path, {"request_timeout_seconds": 10, "log_level": "error", "api_port": 8001})
    environment = {"LUMI_REQUEST_TIMEOUT_SECONDS": "20", "LUMI_LOG_LEVEL": "WARNING"}

    store = SettingsStore(tmp_path, environment, {"request_timeout_seconds": "40"})

    assert store.current.request_timeout_seconds == 40
    assert store.current.log_level == "warning"
    assert store.current.api_port == 8001
    assert store.sources["request_timeout_seconds"] is Source.COMMAND_LINE
    assert store.sources["log_level"] is Source.ENVIRONMENT
    assert store.sources["api_port"] is Source.FILE


def test_misspelt_file_setting_suggests_the_right_name(tmp_path: Path) -> None:
    write(tmp_path, {"log_levl": "info"})

    with pytest.raises(SettingsError, match="Did you mean log_level") as error:
        SettingsStore(tmp_path, {})

    assert "settings.json" in str(error.value)


def test_settings_of_a_later_version_are_all_named_without_their_values(tmp_path: Path) -> None:
    profile = {
        "tone": "neutral",
        "verbosity": "minimal",
        "persona": "terse-analyst",
        "notifications": {"reminders": "urgent_only", "digest": "off"},
        "quiet_hours": {"enabled": True, "start": "10:00", "end": "13:00"},
    }
    write(tmp_path, {"log_level": "debug", **profile})

    with pytest.raises(SettingsError) as error:
        SettingsStore(tmp_path, {})

    assert [problem.setting for problem in error.value.problems] == list(profile)
    assert "terse-analyst" not in str(error.value)


def test_misspelt_variable_suggests_the_right_name(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="Did you mean LUMI_API_TOKEN"):
        SettingsStore(tmp_path, {"LUMI_API_TOKN": "x"})


def test_all_problems_are_reported_without_the_values(tmp_path: Path) -> None:
    write(tmp_path, {"api_port": "sk-FAKE-1", "data_folder": "relative"})

    with pytest.raises(SettingsError) as error:
        SettingsStore(tmp_path, {"LUMI_LOG_LEVEL": "loud"})

    assert {problem.setting for problem in error.value.problems} == {
        "api_port",
        "data_folder",
        "log_level",
    }
    assert "sk-FAKE-1" not in str(error.value)


def test_secret_in_the_settings_file_is_refused(tmp_path: Path) -> None:
    write(tmp_path, {"api_token": "x" * 20})

    with pytest.raises(SettingsError, match="Secrets belong in the .env file"):
        SettingsStore(tmp_path, {})


@pytest.mark.parametrize("content", ["{", "[]"])
def test_unusable_settings_file_is_refused(tmp_path: Path, content: str) -> None:
    write(tmp_path, content)

    with pytest.raises(SettingsError, match="settings.json"):
        SettingsStore(tmp_path, {})


def test_file_edit_applies_while_running(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path, {})
    write(tmp_path, {"request_timeout_seconds": 5})

    seen: list[int] = []
    store.listeners.append(lambda settings: seen.append(settings.request_timeout_seconds))

    assert store.reload_if_changed()
    assert store.current.request_timeout_seconds == 5
    assert seen == [5]
    assert not store.reload_if_changed()


def test_restart_setting_waits_for_a_restart(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path, {})
    write(tmp_path, {"api_port": 9000})
    store.reload_if_changed()

    assert store.current.api_port == 8000
    assert store.waiting_for_restart == ["api_port"]
    assert SettingsStore(tmp_path, {}).current.api_port == 9000


def test_bad_edit_keeps_the_last_good_values(tmp_path: Path) -> None:
    write(tmp_path, {"request_timeout_seconds": 5})
    store = SettingsStore(tmp_path, {})

    write(tmp_path, {"request_timeout_seconds": 7, "log_level": "loud"})
    assert not store.reload_if_changed()
    assert store.current.request_timeout_seconds == 5
    assert store.problem is not None and "log_level" in store.problem

    write(tmp_path, {"request_timeout_seconds": 7})
    assert store.reload_if_changed()
    assert store.current.request_timeout_seconds == 7
    assert store.problem is None


def test_deleted_file_keeps_the_last_good_values(tmp_path: Path) -> None:
    write(tmp_path, {"request_timeout_seconds": 5})
    store = SettingsStore(tmp_path, {})
    store.file.unlink()

    assert not store.reload_if_changed()
    assert store.current.request_timeout_seconds == 5
    assert store.problem is not None


def test_update_is_saved_and_keeps_other_values(tmp_path: Path) -> None:
    write(tmp_path, {"log_level": "error"})
    store = SettingsStore(tmp_path, {})

    store.update({"request_timeout_seconds": 60})

    assert store.current.request_timeout_seconds == 60
    assert SettingsStore(tmp_path, {}).current.log_level == "error"
    assert SettingsStore(tmp_path, {}).current.request_timeout_seconds == 60


def test_wrong_update_changes_nothing(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path, {})

    with pytest.raises(SettingsError):
        store.update({"request_timeout_seconds": 0})

    assert store.current.request_timeout_seconds == 30
    assert not store.file.exists()


def test_update_refuses_a_setting_fixed_by_the_environment(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path, {"LUMI_LOG_LEVEL": "error"})

    with pytest.raises(SettingsError, match="fixed by the environment"):
        store.update({"log_level": "info"})


def test_real_environment_beats_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text(
        "LUMI_LOG_LEVEL=error\nLUMI_API_PORT=9000\n", encoding="utf-8-sig"
    )
    monkeypatch.setenv("LUMI_LOG_LEVEL", "debug")

    environment = load_environment(tmp_path)

    assert environment["LUMI_LOG_LEVEL"] == "debug"
    assert environment["LUMI_API_PORT"] == "9000"


def test_api_token_is_required_and_hidden() -> None:
    with pytest.raises(SettingsError, match="missing"):
        load_api_token({})
    with pytest.raises(SettingsError, match="too short"):
        load_api_token({"LUMI_API_TOKEN": "short"})

    token = load_api_token({"LUMI_API_TOKEN": "a-long-enough-token"})

    assert "a-long-enough-token" not in repr(token)
