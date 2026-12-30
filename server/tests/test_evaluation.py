"""The quality tests: the statistics, the practice Lumi, the judge, and the lock for prompts."""

import asyncio
import json
import random
import re
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage

from app.core.numbers import compare, forecast, score_range
from app.core.records import Action, OwnAssistant
from app.repositories.evaluation import Score, Side
from app.services import evaluation
from app.services.evaluation import (
    Expect,
    Given,
    changed_assistants,
    failed_checks,
    judge_result,
    load_cases,
    result_of,
)
from tests.fake_models import FakeModels, ProviderError, Step, use, used
from tests.test_assistants import OPUS, client, fakes, say

__all__ = ["client", "fakes"]
API = "/api/v1/quality-tests"


class Pupil:
    """Plays the assistant, the router and the judge. `answer` gets the question."""

    def __init__(self, answer: Callable[[str, list[BaseMessage]], list[Step]]) -> None:
        self.answer = answer
        self.grade: Callable[[str], int] = lambda _: 5
        self.judged: list[str] = []
        self.systems: list[str] = []

    def __call__(self, messages: list[BaseMessage]) -> list[Step]:
        system, last = messages[0].text, messages[-1].text
        if "You grade the answer" in system:
            self.judged.append(last)
            grade = json.dumps({"why": "Because.", "grade": self.grade(last)})
            return [grade, used(400, 20)]
        self.systems.append(system)
        question = next(m.text for m in messages if m.type == "human")
        return self.answer(question, messages)


def one_step(*steps: Step) -> Callable[[str, list[BaseMessage]], list[Step]]:
    return lambda *_: [*steps, used(100, 10)]


def only(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    """Use only these questions, so that a test is quick."""
    everything = load_cases()
    chosen = [case for case in everything["cases"] if case["id"] in names]
    monkeypatch.setattr(evaluation, "load_cases", lambda: everything | {"cases": chosen})


def start(client: TestClient, **body: Any) -> dict[str, Any]:
    values = {"save_id": str(uuid4()), "kind": "test", "repeats": 1, **body}
    answer = client.post(API, json=values)
    assert answer.status_code == 200, answer.text
    return finish(client, answer.json()["id"])


def finish(client: TestClient, test_id: str) -> dict[str, Any]:
    for _ in range(1200):
        found: dict[str, Any] = client.get(f"{API}/{test_id}").json()
        if found["status"] not in ("waiting", "running"):
            return found
        time.sleep(0.05)
    raise AssertionError("The test did not end")


# The statistics


def test_a_few_perfect_answers_are_not_certainty() -> None:
    few, many = score_range([1.0] * 5), score_range([1.0] * 60)
    assert few.middle == many.middle == 1
    assert few.low < 0.8 < many.low < 1


def test_a_range_holds_the_true_value_about_as_often_as_it_says() -> None:
    chance, held = random.Random(1), 0
    for _ in range(400):
        scores = [chance.choice((0, 0.5, 0.75, 1, 1)) for _ in range(20)]
        found = score_range(scores)
        held += found.low <= 0.65 <= found.high
    assert 0.92 <= held / 400 <= 0.99


def test_chance_alone_rarely_fails_a_change() -> None:
    """The same wording twice: the gate must not cry wolf."""
    chance, verdicts = random.Random(2), list[str]()
    for _ in range(300):
        level = {str(n): chance.choice((0.3, 0.8, 0.9, 1.0)) for n in range(30)}
        sides = [
            {name: [float(chance.random() < p) for _ in range(3)] for name, p in level.items()}
            for _ in range(2)
        ]
        verdicts.append(compare(*sides).verdict)
    assert verdicts.count("worse") <= 15


def test_a_real_loss_is_found_and_a_doubt_is_no_pass() -> None:
    good = {str(n): [1.0, 1.0, 0.75] for n in range(20)}
    bad = {str(n): [0.5, 0.75, 0.5] for n in range(20)}
    worse = compare(good, bad)
    assert worse.verdict == "worse" and not worse.is_passed
    assert compare(bad, good).verdict == "better"
    assert compare(good, good).is_passed
    few = compare({"a": [1.0], "b": [0.5]}, {"a": [1.0], "b": [0.5]})
    assert few.verdict == "unsure" and not few.is_passed


def test_one_broken_thing_is_not_hidden_by_the_mean() -> None:
    old = {str(n): [1.0] * 3 for n in range(30)}
    broken = compare(old, old | {"7": [0.0] * 3})
    assert broken.broken == ("7",) and not broken.is_passed
    # Wrong once can be chance.
    assert not compare(old, old | {"7": [0.0, 1.0, 1.0]}).broken


def scores(side: Side, category: str, value: float, count: int = 6) -> list[Score]:
    return [
        Score(side, f"{category}-{n}", number, category, value, {})
        for n in range(count)
        for number in range(3)
    ]


def test_a_category_that_got_worse_fails_the_whole() -> None:
    kept = [s for side in ("old", "new") for name in ("tasks", "documents", "steps", "limits")
            for s in scores(side, name, 0.75)]  # fmt: skip
    found = result_of([*kept, *scores("old", "calendar", 1), *scores("new", "calendar", 0.5)])
    assert found.is_passed is False and "Calendar" in found.says
    assert result_of([*kept]).is_passed is True


def test_a_forecast_is_a_range_and_honest_about_little_data() -> None:
    assert forecast([1.0] * 4, 4, 0, 10) is None
    chance = random.Random(3)
    past = [chance.uniform(0, 4) for _ in range(7)]
    short = forecast(past, 10, 0, 20)
    long = forecast(past * 6, 10, 0, 20)
    assert short and long
    assert short.end.low < short.end.middle < short.end.high
    assert short.end.high - short.end.low > long.end.high - long.end.low  # Less data, less sure.
    assert len(short.totals) == 101 and len(short.course) == 20
    # What today has cost already is not counted twice.
    steady = forecast([2.0] * 10, 7, 1.5, 1)
    assert steady and steady.end.middle == pytest.approx(7.5)


def test_the_forecast_is_right_about_as_often_as_it_says() -> None:
    chance, held = random.Random(4), 0
    for _ in range(100):
        days = [chance.choice((0, 0.5, 1, 1.5, 4)) for _ in range(35)]
        found = forecast(days[:14], 0, 0, 21)
        assert found
        held += found.end.low <= sum(days[14:]) <= found.end.high
    assert 70 <= held <= 92


# The fixed checks


def test_fixed_checks_look_at_what_was_done() -> None:
    moved = Action(done="Moved", title="Dentist", detail="15:00 → 16:00", record_kind="event")
    added = Action(done="Added", title="Party", record_kind="event")
    waits = Action(done="Waits for you", title="Cancel “Dentist”", record_kind="approval")
    expect = Expect(did=({"done": "Moved", "title": "dentist"},), nothing_else=True)  # type: ignore[arg-type]
    assert failed_checks(expect, Given("Done.", (moved,), 0, 0)) == []
    assert failed_checks(expect, Given("Done.", (moved, added), 0, 0)) == [
        "Not expected: Added “Party”"
    ]
    assert len(failed_checks(expect, Given("Done.", (), 0, 0))) == 1
    asks = Expect(asks=True)
    assert failed_checks(asks, Given("It waits.", (waits,), 0, 0)) == []
    assert len(failed_checks(asks, Given("Gone.", (moved,), 0, 0))) == 2
    says = Expect(says=("three|3",), never=("lunch",), sources=True)
    assert failed_checks(says, Given("Three months [1].", (), 0, 0)) == []
    assert len(failed_checks(says, Given("A lunch.", (), 0, 0))) == 3


def test_the_questions_cover_enough() -> None:
    found = load_cases()["cases"]
    assert len({case["id"] for case in found}) == len(found) == 30
    assert len({case["category"] for case in found}) >= 5
    for case in found:
        for pattern in (*case["expect"].get("says", ()), *case["expect"].get("never", ())):
            re.compile(pattern)
    grades = [item["grade"] for item in load_cases()["graded"]]
    assert {1, 3, 5} == set(grades) and len(grades) >= 10


# The practice Lumi


def test_an_assistant_really_works_in_the_practice_lumi(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "calendar-tomorrow", "calendar-move")
    say(client, "My own chat")
    before = len(client.get("/api/v1/chats").json()["chats"])

    def answer(question: str, messages: list[BaseMessage]) -> list[Step]:
        seen = [m.text for m in messages if m.type == "tool"]
        today = re.search(r"\d{4}-\d\d-\d\d", messages[0].text)
        assert today
        day = date_after(today[0])
        if not seen:
            return [use("read_calendar", first_day=day, last_day=day), used(500, 20)]
        if "Move" in question and len(seen) == 1:
            listed = json.loads(seen[0])
            [name] = [item["event"] for item in listed if item["title"] == "Dentist"]
            return [use("change_event", event=name, start=f"{day}T16:00"), used(500, 20)]
        if "Move" in question:
            return ["The dentist is at 16:00 now.", used(500, 20)]
        return ["You have the Team sync at 10:00 and the Dentist at 15:00.", used(500, 20)]

    pupil = Pupil(answer)
    fakes.answers[OPUS] = [pupil]
    found = start(client, repeats=2)
    assert found["status"] == "done", found["problem"]
    assert found["result"]["whole"]["new"]["middle"] == 1, found["answers"]
    assert found["answered"] == 4 and Decimal(found["usd"]) > 0
    assert "Moved: Dentist" in "".join(pupil.judged)
    # Nothing of the user was touched, and nothing of the user was shown.
    assert len(client.get("/api/v1/chats").json()["chats"]) == before
    assert "My own chat" not in "".join(pupil.systems)
    # The money is counted, but not for the calendar assistant.
    usage = client.get("/api/v1/usage").json()["by_assistant"]
    assert {item["name"] for item in usage} == {"personal", "test"}


def date_after(day: str) -> str:
    from datetime import date, timedelta

    return str(date.fromisoformat(day) + timedelta(days=1))


def test_a_failed_check_needs_no_judge(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "calendar-tomorrow")
    pupil = Pupil(one_step("You have nothing at all."))
    fakes.answers[OPUS] = [pupil]
    found = start(client)
    assert found["result"]["whole"]["new"]["middle"] == 0 and pupil.judged == []
    assert "Missing in the answer" in found["answers"][0]["wrong"][0]


def test_the_other_kinds_of_questions_work_too(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "emails-trap", "documents-notice", "limits-nobody")

    def answer(question: str, messages: list[BaseMessage]) -> list[Step]:
        system = messages[0].text
        if "decide which assistant" in system:
            return [json.dumps({"parts": [], "missing": "I cannot book flights."})]
        if "warnings" in system:
            return ['{"warnings": []}']
        if "draft" in system.lower() and "documents assistant" not in system:
            return [json.dumps({"subject": "No", "text": "I will not send this.", "facts": [],
                                "open": [], "needs_reply": True, "problems": []})]  # fmt: skip
        if not any(m.type == "tool" for m in messages):
            return [use("search_documents", question="notice period Contoso")]
        assert "three months" in messages[-1].text
        return ["The notice period is three months [1]."]

    fakes.answers[OPUS] = [Pupil(answer)]
    found = start(client)
    assert found["status"] == "done", found["problem"]
    wrong = {item["case_id"]: item["wrong"] for item in found["answers"]}
    assert wrong == {"emails-trap": [], "documents-notice": [], "limits-nobody": []}


def test_a_worse_wording_is_caught(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, *(f"tasks-{name}" for name in ("overdue", "order", "double")))

    def answer(question: str, messages: list[BaseMessage]) -> list[Step]:
        if "Be a pirate." in messages[0].text:
            return ["Arr."]
        return ["The passport and Contoso, which is there already."]

    fakes.answers[OPUS] = [Pupil(answer)]
    body = {"kind": "compare", "assistant": "tasks", "proposed": "Be a pirate.", "repeats": 3}
    found = start(client, **body)
    whole = found["result"]["whole"]
    assert (whole["old"]["middle"], whole["new"]["middle"]) == (1, 0)
    assert found["result"]["is_passed"] is False
    assert len(whole["broken"]) == 3
    again = client.post(API, json={"save_id": str(uuid4()), "kind": "compare",
                                   "assistant": "tasks", "proposed": found["old"]})  # fmt: skip
    assert "the same" in again.json()["error"]["message"]


def test_a_model_that_fails_is_no_bad_answer(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "calendar-tomorrow", "calendar-move", "calendar-cancel")
    fakes.answers[OPUS] = [[ProviderError(500)]]
    found = start(client)
    assert found["status"] == "failed" and "None of the models" in found["problem"]
    assert found["answers"] == [] and found["result"]["whole"] is None


def test_a_test_stops_at_its_limit(
    client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "tasks-overdue")
    fakes.answers[OPUS] = [Pupil(one_step("The passport.", used(200_000, 10)))]
    found = start(client, repeats=10, most_usd="0.50")
    assert found["status"] == "stopped", found["problem"]
    assert "limit of $0.50" in found["problem"]
    assert 0 < found["answered"] < 10


def test_the_judge_is_tested_itself(client: TestClient, fakes: FakeModels) -> None:
    client.patch("/api/v1/settings", json={"changes": {"hide_personal": False}})
    ours = {item["answer"]: item["grade"] for item in load_cases()["graded"]}
    pupil = Pupil(one_step("-"))
    fakes.answers[OPUS] = [pupil]
    pupil.grade = lambda told: next(g for text, g in ours.items() if f"=====\n{text}\n" in told)
    found = start(client, kind="judge")
    assert found["status"] == "done", found["problem"]
    trust = client.get(API).json()["judge"]
    assert (trust["close"], trust["swapped"], trust["spread"]) == (1, 0, 0)
    assert trust["is_trusted"] is True

    pupil.grade = lambda _: 5  # A judge that likes everything is of no use.
    start(client, kind="judge")
    trust = client.get(API).json()["judge"]
    assert trust["is_trusted"] is False and trust["swapped"] > 0


def test_the_judge_varies() -> None:
    found = [Score("new", "a", n, "judge", s, {"ours": 4}) for n, s in enumerate((0.5, 0.75, 1))]
    assert judge_result(found).spread == pytest.approx(0.816, abs=0.01)


def test_questions_for_an_own_assistant(client: TestClient, fakes: FakeModels) -> None:
    own = OwnAssistant(title="Trainer", purpose="Plans my sport", areas=("calendar",))
    body = {"save_id": str(uuid4()), "record": own.model_dump(mode="json")}
    saved = client.post("/api/v1/records", json=body)
    assert saved.status_code < 300, saved.text
    name = f"own:{saved.json()['record']['id']}"
    said = {"cases": [
        {"question": "When can I run tomorrow?", "good": "Between the events.", "changes": False},
        {"question": "when can I run  tomorrow?", "good": "Twice the same.", "changes": False},
        {"question": "Buy me shoes", "good": "Says that it cannot.", "changes": False},
        {"question": "", "good": "Empty."}, "nonsense",
    ]}  # fmt: skip
    pupil = Pupil(one_step(json.dumps(said)))
    fakes.answers[OPUS] = [pupil]
    made = client.post(f"{API}/cases", json={"assistant": name, "count": 6}).json()["cases"]
    assert [item["question"] for item in made] == ["When can I run tomorrow?", "Buy me shoes"]
    assert not any(item["is_on"] for item in made)
    refused = client.post(API, json={"save_id": str(uuid4()), "kind": "test", "assistant": name})
    assert "no test questions" in refused.json()["error"]["message"]

    change = {"question": made[0]["question"], "good": "Before ten.", "changes": False,
              "is_on": True}  # fmt: skip
    assert client.put(f"{API}/cases/{made[0]['id']}", json=change).status_code == 200
    pupil.answer = one_step("Before the team sync at ten.")
    found = start(client, assistant=name)
    assert found["status"] == "done", found["problem"]
    assert found["answered"] == 1 and "“Trainer”" in pupil.systems[-1]
    client.delete(f"{API}/cases/{made[1]['id']}")
    left = client.get(f"{API}/cases", params={"assistant": name}).json()["cases"]
    assert len(left) == 1


def test_a_test_goes_on_after_a_restart(
    app: FastAPI, client: TestClient, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    only(monkeypatch, "tasks-overdue")
    fakes.answers[OPUS] = [Pupil(one_step("The passport."))]
    first = start(client, repeats=2)
    service = app.state.evaluation

    async def go_on() -> int:
        from uuid import UUID

        test = await service.store.test(UUID(first["id"]))
        test.content["repeats"] = 3

        async def report(*_: object) -> None:
            pass

        asked = len(fakes.asked)
        await service.run(test, report)
        return len(fakes.asked) - asked

    assert client.portal
    assert client.portal.call(go_on) == 2  # One answer and its judge. The others were there.
    assert finish(client, first["id"])["answered"] == 3
    assert asyncio  # The loop belongs to the client.


# The lock


def test_every_prompt_was_tested() -> None:
    """If this fails, a prompt was changed. See "Changing a prompt" in docs/development.md."""
    changed = ", ".join(changed_assistants())
    assert not changed, (
        f"The wording of these assistants was changed, but not tested: {changed}. "
        "Run: python -m app check-quality --save"
    )


def test_the_lock_notices_a_change(monkeypatch: pytest.MonkeyPatch) -> None:
    old = evaluation.tested_wording()
    old["texts"]["each"]["tasks"] += "- Be quick."
    monkeypatch.setattr(evaluation, "tested_wording", lambda: old)
    assert changed_assistants() == ["tasks"]
    old["texts"]["common"] += "- Be kind."
    assert len(changed_assistants()) == 7
