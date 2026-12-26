import asyncio
import json
import logging
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.errors import LumiError
from app.core.observability import (
    Recorder,
    current_run_id,
    latest_runs,
    read_run,
    total_cost,
)
from app.core.redaction import Redactor


@pytest.fixture
def recorder(tmp_path: Path) -> Recorder:
    recorder = Recorder()
    recorder.configure(tmp_path, Redactor(["my-secret-token"]))
    return recorder


def written(folder: Path) -> str:
    return "".join(
        file.read_text(encoding="utf-8") for file in (folder / "activity").rglob("*.jsonl")
    )


def test_everything_in_one_run_is_found_by_its_id(recorder: Recorder, tmp_path: Path) -> None:
    with recorder.run("import") as run:
        with recorder.step("read", bytes=12) as read:
            read.add(lines=3)
        with recorder.step("summarise") as summarise:
            summarise.add_cost(Decimal("0.10"))
            summarise.add_cost(Decimal("0.20"))
            assert current_run_id() == str(run.run_id)

    steps = read_run(tmp_path, str(run.run_id))

    assert [step.name for step in steps] == ["import", "read", "summarise"]
    assert {step.status for step in steps} == {"ok"}
    assert steps[1].parent_id == steps[0].id
    assert steps[1].details == {"bytes": 12, "lines": 3}
    assert all(step.duration_ms is not None and step.duration_ms >= 0 for step in steps)
    assert steps[0].started_at.tzinfo is not None
    assert total_cost(steps) == Decimal("0.30")
    assert current_run_id() is None


def test_each_run_has_its_own_file_in_a_folder_for_its_day(
    recorder: Recorder, tmp_path: Path
) -> None:
    ids = []
    for _ in range(3):
        with recorder.run("work") as run:
            ids.append(str(run.run_id))

    files = list((tmp_path / "activity").glob("????-??-??/*.jsonl"))
    assert {file.stem for file in files} == set(ids)
    assert latest_runs(tmp_path, 2) == [ids[2], ids[1]]


def test_run_inside_a_run_is_separate(recorder: Recorder, tmp_path: Path) -> None:
    with recorder.run("request") as request, recorder.run("job") as job:
        pass

    assert request.run_id != job.run_id
    assert len(read_run(tmp_path, str(request.run_id))) == 1


def test_failure_is_recorded_and_passed_on(recorder: Recorder, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Dear diary"), recorder.run("save") as run:
        raise ValueError("Dear diary")

    step = read_run(tmp_path, str(run.run_id))[0]
    assert (step.status, step.error) == ("error", "ValueError")
    assert "Dear diary" not in written(tmp_path)


def test_cancelled_work_is_not_called_an_error(recorder: Recorder, tmp_path: Path) -> None:
    with pytest.raises(asyncio.CancelledError), recorder.run("reply") as run:
        raise asyncio.CancelledError

    assert read_run(tmp_path, str(run.run_id))[0].status == "cancelled"


def test_secrets_are_hidden(recorder: Recorder, tmp_path: Path) -> None:
    with pytest.raises(LumiError), recorder.run("call", target="a@b.example") as run:
        raise LumiError("Refused my-secret-token")

    step = read_run(tmp_path, str(run.run_id))[0]
    assert step.error == "LumiError: Refused [hidden]"
    assert step.details == {"target": "[hidden]"}
    assert "my-secret-token" not in written(tmp_path)


def test_sudden_stop_shows_what_was_unfinished(recorder: Recorder, tmp_path: Path) -> None:
    with recorder.run("import") as run, recorder.step("read"):
        pass
    file = next((tmp_path / "activity").rglob("*.jsonl"))
    lines = file.read_text(encoding="utf-8").splitlines()
    file.write_text("\n".join([*lines[:2], lines[2][:20]]), encoding="utf-8")

    steps = read_run(tmp_path, str(run.run_id))

    assert [(step.name, step.status) for step in steps] == [
        ("import", "unfinished"),
        ("read", "unfinished"),
    ]


def test_recording_problem_does_not_stop_the_work(
    recorder: Recorder, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "activity").rmdir()
    (tmp_path / "activity").write_text("in the way", encoding="utf-8")

    with caplog.at_level(logging.WARNING), recorder.run("work"):
        done = True

    assert done
    assert "could not be recorded" in caplog.text


def test_parallel_steps_keep_the_right_parent(recorder: Recorder, tmp_path: Path) -> None:
    async def work(name: str) -> None:
        with recorder.step(name):
            await asyncio.sleep(0.01)
            with recorder.step(f"{name} inner"):
                await asyncio.sleep(0.01)

    async def main() -> str:
        with recorder.run("parallel") as run:
            await asyncio.gather(work("a"), work("b"))
        return str(run.run_id)

    steps = {step.name: step for step in read_run(tmp_path, asyncio.run(main()))}

    assert steps["a inner"].parent_id == steps["a"].id
    assert steps["b inner"].parent_id == steps["b"].id


@pytest.mark.parametrize("run_id", ["", "../../secret", "019b5a3c-7d21-7c44-9f10-3b2a1c0d9e8f"])
def test_unknown_run_is_explained(recorder: Recorder, tmp_path: Path, run_id: str) -> None:
    with pytest.raises(LumiError, match="no run with this id"):
        read_run(tmp_path, run_id)


def test_nothing_is_stored_before_a_folder_is_chosen() -> None:
    with Recorder().run("work") as run:
        run.add(size=1)


def test_entries_are_plain_json_lines(recorder: Recorder, tmp_path: Path) -> None:
    with recorder.run("work"):
        pass

    entries = [json.loads(line) for line in written(tmp_path).splitlines()]
    assert [entry["event"] for entry in entries] == ["started", "finished"]
