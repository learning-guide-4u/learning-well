"""The assistants: what they may do, what they remember, and what happens when a model fails."""

import asyncio
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from time import sleep
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage

from app.core.providers import KeyRing
from app.core.settings import SettingsStore
from app.services.assistants import wording
from tests.conftest import LocalClient, approve, sign_in
from tests.fake_models import FakeModels, ProviderError, Step, use, used

OPUS, SONNET = "anthropic/claude-opus-5-6", "anthropic/claude-sonnet-5-6"
ZONE = "Asia/Kolkata"
DAY = date(2026, 3, 10)


@pytest.fixture
def fakes() -> FakeModels:
    return FakeModels()


@pytest.fixture
def client(app: FastAPI, store: SettingsStore, fakes: FakeModels) -> Iterator[TestClient]:
    connect(app, fakes)
    store.update({"model_wait_seconds": 0, "model_tries": 1})
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def connect(app: FastAPI, fakes: FakeModels) -> None:
    app.state.gateway.keys._environment = {"ANTHROPIC_API_KEY": "FAKE-key"}
    app.state.gateway.maker = fakes.make


def say(
    client: TestClient, text: str, assistant: str = "personal", chat: str | None = None
) -> dict[str, Any]:
    """Send a message and read its reply to the end. Return the reply, its chat and its lines."""
    body = {"save_id": str(uuid4()), "text": text, "assistant": assistant, "zone": ZONE}
    sent = client.post("/api/v1/chats/messages", json=body | ({"chat_id": chat} if chat else {}))
    assert sent.status_code == 200, sent.text
    reply = sent.json()["reply"]
    return read(client, reply["conversation_id"], reply["id"])


def read(client: TestClient, chat: str, reply_id: str) -> dict[str, Any]:
    answer = client.get(f"/api/v1/replies/{reply_id}")
    lines = [json.loads(line) for line in answer.text.splitlines()]
    page = client.get(f"/api/v1/chats/{chat}/messages").json()
    return {
        "chat": chat,
        "lines": lines,
        "cost": page["costs"].get(reply_id),
        **page["messages"][-1],
    }


def records(client: TestClient, kind: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/records", params={"kind": kind}).json()["items"]
    return [item["record"] for item in items]


def add_event(client: TestClient, title: str, hour: int, **more: Any) -> None:
    def moment(at: int) -> dict[str, str]:
        return {"at": f"{DAY}T{at:02}:00:00+05:30", "zone": ZONE}

    event = {"kind": "event", "title": title, "start": moment(hour), "end": moment(hour + 1)}
    body = {"save_id": str(uuid4()), "event": {**event, **more}}
    answer = client.post("/api/v1/calendar", json=body)
    assert answer.status_code < 300, answer.text


def results(messages: list[BaseMessage]) -> str:
    return "\n".join(message.text for message in messages if message.type == "tool")


def prompt(fakes: FakeModels, number: int = -1) -> str:
    return fakes.asked[number][1][0].text


def test_an_event_is_moved_and_shown_as_a_card(client: TestClient, fakes: FakeModels) -> None:
    add_event(client, "Alpha sync", 10)
    add_event(client, "Beacon review", 15)

    def finish(messages: list[BaseMessage]) -> list[Step]:
        assert "Beacon review" in results(messages)  # The model hears about the clash.
        return ["I moved it. ", "It clashes with Beacon review.", used(300, 20)]

    fakes.answers[OPUS] = [
        ["I look. ", use("read_calendar", first_day=str(DAY), last_day=str(DAY), words="alpha")],
        [use("change_event", event="e1", start=f"{DAY}T15:30")],
        finish,
    ]
    reply = say(client, "Move my Alpha sync to 15:30", "calendar")

    assert reply["state"] == "complete" and reply["assistant"] == "calendar"
    assert reply["text"] == "I look. \n\nI moved it. It clashes with Beacon review."
    [card] = reply["actions"]
    assert (card["done"], card["title"]) == ("Moved", "Alpha sync")
    assert card["detail"] == "Tue 10 Mar 10:00–11:00 → Tue 10 Mar 15:30–16:30"
    assert reply["lines"][-1]["actions"] == [card]
    moved = client.get(f"/api/v1/records/{card['record_id']}").json()["record"]
    assert moved["start"]["at"] == f"{DAY}T15:30:00+05:30"
    history = client.get(f"/api/v1/records/{card['record_id']}/versions").json()["versions"]
    assert {version["author"] for version in history} == {"user", "assistant"}


def test_one_time_of_a_series_is_cancelled(client: TestClient, fakes: FakeModels) -> None:
    add_event(client, "Stand-up", 9, repeat={"every": "day"})
    until = DAY + timedelta(days=2)
    fakes.answers[OPUS] = [
        [use("read_calendar", first_day=str(DAY), last_day=str(until))],
        [use("cancel_event", event="e2")],
        ["Done."],
    ]
    reply = say(client, "Cancel the stand-up on the 11th", "calendar")
    assert reply["actions"][0]["detail"].startswith("Wed 11 Mar")
    assert reply["actions"][0]["done"] == "Waits for you"  # Taking something away needs a yes.
    [found] = approve(client)
    event = client.get(f"/api/v1/records/{found['record_id']}").json()["record"]
    assert [(e["day"], e["skipped"]) for e in event["exceptions"]] == [("2026-03-11", True)]


def test_tasks_are_added_finished_and_deleted(client: TestClient, fakes: FakeModels) -> None:
    fakes.answers[OPUS] = [
        [use("add_task", title="Send the budget", due="2026-03-12", priority="high")],
        ["Added."],
        [use("list_tasks")],
        [use("change_task", task="t1", status="done")],
        ["Finished."],
        [use("list_tasks", status="done", words="budget")],
        [use("delete_task", task="t1")],
        ["Deleted."],
    ]
    first = say(client, "Add a task", "tasks")
    assert [(t["title"], t["due"], t["priority"]) for t in records(client, "task")] == [
        ("Send the budget", "2026-03-12", "high")
    ]
    done = say(client, "It is sent", "tasks", first["chat"])
    assert done["actions"][0]["done"] == "Finished"
    assert records(client, "task")[0]["status"] == "done"
    gone = say(client, "Delete it", "tasks", first["chat"])
    assert gone["actions"][0]["done"] == "Waits for you" and len(records(client, "task")) == 1
    assert approve(client)[0]["status"] == "done" and records(client, "task") == []


def test_each_assistant_has_only_its_tools(client: TestClient, fakes: FakeModels) -> None:
    tools = {}
    names = ("general", "personal", "calendar", "tasks", "documents", "research", "tables")
    for name in names:
        say(client, "Hello", name)
        tools[name] = set(fakes.asked[-1][2])
    reading = {"read_calendar", "list_tasks", "search", "remember", "forget"}
    calendar = {"add_reminder", "add_event", "change_event", "cancel_event"}
    tasks = {"add_reminder", "add_task", "change_task", "delete_task"}
    search = {"search_documents", "read_around"}
    tables = {"list_tables", "calculate"}
    learning = {"remember", "forget"}
    who = {"who_worked_together"}
    assert tools == {
        "general": reading | search,
        "personal": reading | calendar | tasks | {"add_note"} | search,
        "calendar": reading | calendar,
        "tasks": reading | tasks,
        "documents": search | who | tables | learning,
        "research": search | who | tables | reading,
        "tables": tables | {"search_documents"} | learning,
    }
    assert len({wording(name) for name in ("general", "personal", "calendar", "tasks")}) == 4


def test_a_wrong_step_is_told_to_the_model(client: TestClient, fakes: FakeModels) -> None:
    fakes.answers[OPUS] = [
        [use("change_task", task="t9", status="done")],
        [use("add_event", title="Lunch", start="tomorrow")],
        [use("add_task")],
        lambda messages: [results(messages)],
    ]
    reply = say(client, "Do it")
    assert "There is no task t9" in reply["text"]
    assert "Write the time as 2026-03-07T15:00" in reply["text"]
    assert "title" in reply["text"] and reply["actions"] == []


def test_wishes_are_kept_after_a_restart(
    client: TestClient, fakes: FakeModels, app: FastAPI
) -> None:
    fakes.answers[OPUS] = [
        [use("remember", text="Never schedule anything on Fridays")],
        [use("remember", text="Give short answers", only_for_this_assistant=True)],
        ["I will."],
    ]
    say(client, "Never plan anything on Fridays, and be brief", "calendar")
    fakes.answers = {}
    say(client, "Hello", "calendar")
    assert "- [m1] Never schedule anything on Fridays\n- [m2] Give short answers" in prompt(fakes)
    say(client, "Hello", "tasks")
    assert "on Fridays" in prompt(fakes) and "short answers" not in prompt(fakes)

    fakes.answers[OPUS] = [[use("forget", memory="m1")], ["Forgotten."]]
    say(client, "Fridays are fine again")
    assert approve(client)[0]["title"] == "Forget “Never schedule anything on Fridays”"
    say(client, "Hello")
    assert "Fridays" not in prompt(fakes)


def test_a_chat_can_keep_its_facts_to_itself(client: TestClient, fakes: FakeModels) -> None:
    chat = say(client, "Hello")["chat"]
    found = client.get(f"/api/v1/records/{chat}").json()["record"]
    assert found["learning_paused"] is False
    # Only the store can change a chat for now.
    import asyncio
    from uuid import UUID

    from app.core.database import Database
    from app.core.records import Role
    from app.repositories.records import RecordStore

    async def pause() -> None:
        database = Database(client.app.state.settings_store.current.data_folder)  # type: ignore[attr-defined]
        changes = {"learning_paused": True}
        await RecordStore(database).update(UUID(chat), 1, changes, Role.USER, str(uuid4()))
        await database.close()

    asyncio.run(pause())
    say(client, "My sister is called Ana", chat=chat)
    assert "remember" not in fakes.asked[-1][2]


def test_the_model_knows_the_time_and_what_was_done(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    store.update({"hide_personal": False})
    fakes.answers[OPUS] = [[use("add_task", title="Call Ana")], ["Added."], ["Yes."]]
    first = say(client, "Add a task to call Ana")
    say(client, "Did you?", chat=first["chat"])
    now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    assert f"{now:%Y-%m-%d}" in prompt(fakes) and ZONE in prompt(fakes)
    _, *said = fakes.asked[-1][1]
    assert [message.text for message in said] == [
        "Add a task to call Ana",
        "Added.\n\n(Done with tools: Added “Call Ana”)",
        "Did you?",
    ]


def test_a_long_chat_is_summed_up_once(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    store.update({"chat_memory_tokens": 2000})
    fakes.answers[OPUS] = [["word " * 600]]
    chat = say(client, "First: my report is called Beacon. " + "x" * 400)["chat"]
    for _ in range(2):
        say(client, "More", chat=chat)
    asked = len(fakes.asked)
    fakes.answers[OPUS] = [["The report is called Beacon."], ["It is Beacon."]]
    reply = say(client, "What is my report called?", chat=chat)

    assert reply["text"] == "It is Beacon." and reply["cost"]["tries"] == 2
    shorten, answer = (messages for _, messages, _ in fakes.asked[asked:])
    assert "Sum up" in shorten[0].text and "my report is called Beacon" in shorten[1].text
    assert "The report is called Beacon." in answer[0].text
    assert len(answer) == 4 and answer[-1].text == "What is my report called?"
    # The next message uses the same summary again.
    asked = len(fakes.asked)
    say(client, "Thanks", chat=chat)
    assert len(fakes.asked) == asked + 1 and "called Beacon." in prompt(fakes)


def test_a_fallback_answers_and_the_cost_shows_why(client: TestClient, fakes: FakeModels) -> None:
    fakes.answers = {
        OPUS: [["The meeting ", ProviderError(529)]],
        SONNET: [["It is at ten.", used(1000, 100)]],
    }
    reply = say(client, "When is it?")
    assert reply["text"] == "It is at ten." and reply["problem"] == ""
    # Whoever read the first words gets the new text as a whole.
    assert reply["lines"][-1]["round"] == 1
    shown = ""
    round_ = 0
    for line in reply["lines"]:
        shown = (shown if line["round"] == round_ else "") + line["text"]
        round_ = line["round"]
    assert shown == reply["text"]

    cost = reply["cost"]
    assert (cost["model"], cost["tries"], cost["failed_tries"]) == (SONNET, 2, 1)
    tries = client.get(f"/api/v1/usage/replies/{reply['id']}").json()
    assert [(t["model"], t["result"]) for t in tries] == [(OPUS, "provider_error"), (SONNET, "ok")]
    assert tries[0]["detail"] == "the provider has a problem" and tries[1]["usd"] == "0.003"
    listed = client.get("/api/v1/usage/answers").json()["items"][0]
    assert listed["is_fallback"] and listed["title"] == "When is it?"
    usage = client.get("/api/v1/usage", params={"zone": ZONE}).json()
    total = usage["today"]["usd"]
    assert total == cost["usd"] == listed["usd"] == usage["days"][-1]["usd"] == usage["all"]["usd"]
    assert usage["today"]["replies"] == 1 and usage["today"]["failed_calls"] == 1
    [group] = usage["by_assistant"]
    assert (group["name"], group["instructions"]) == ("personal", wording("personal"))
    text = client.get(f"/api/v1/usage/calls/{tries[1]['id']}/text").json()
    assert text["sent"][-1]["text"] == "When is it?" and "remember" in text["tools"]


def test_a_finished_or_stopped_reply_already_has_its_cost(
    client: TestClient, app: FastAPI, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    save = app.state.gateway.usage.save_call

    async def save_slowly(*values: Any) -> None:
        await asyncio.sleep(0.5)
        await save(*values)

    monkeypatch.setattr(app.state.gateway.usage, "save_call", save_slowly)
    assert say(client, "Hello?")["cost"]["tries"] == 1

    fakes.answers = {OPUS: [["A long answer. ", 30.0]]}
    body = {"save_id": str(uuid4()), "text": "Tell me more", "assistant": "general", "zone": ZONE}
    reply = client.post("/api/v1/chats/messages", json=body).json()["reply"]
    url = f"/api/v1/replies/{reply['id']}"
    with ThreadPoolExecutor() as threads:
        reading = threads.submit(client.get, url)
        while not fakes.asked[1:]:
            sleep(0.01)
        sleep(0.3)
        assert client.post(f"{url}/stop").json()["state"] == "stopped"
        reading.result()
    assert read(client, reply["conversation_id"], reply["id"])["cost"]["tries"] == 1


def test_when_all_models_fail_the_message_can_be_sent_again(
    client: TestClient, fakes: FakeModels
) -> None:
    fakes.answers = {name: [[OSError()]] for name in (OPUS, SONNET, "anthropic/claude-haiku-5-5")}
    reply = say(client, "Hello?")
    assert reply["state"] == "incomplete" and reply["text"] == ""
    assert reply["problem"].startswith("None of the models could answer. claude-opus-5-6: no conn")
    assert reply["lines"][-1]["problem"] == reply["problem"]

    fakes.answers = {}
    again = client.post(f"/api/v1/replies/{reply['id']}/continue", json={"from_start": True})
    assert again.is_success
    better = read(client, reply["chat"], reply["id"])
    assert (better["state"], better["text"], better["problem"]) == ("complete", "Hello.", "")
    assert better["cost"]["failed_tries"] == 3


def test_going_on_does_not_do_things_twice(
    client: TestClient, fakes: FakeModels, store: SettingsStore
) -> None:
    store.update({"hide_personal": False})
    step = use("add_task", title="Call Ana")
    fakes.answers = {
        OPUS: [[step], ["It is ", OSError()]],
        SONNET: [["It is add", OSError()]],
        "anthropic/claude-haiku-5-5": [["It is", used(10, 9, end="max_tokens")]],
    }
    reply = say(client, "Add a task to call Ana")
    assert reply["state"] == "incomplete" and "greatest length" in reply["problem"]

    fakes.answers = {name: [[step], [" added."]] for name in fakes.answers}
    client.post(f"/api/v1/replies/{reply['id']}/continue", json={})
    better = read(client, reply["chat"], reply["id"])
    assert better["text"] == "It is added." and better["state"] == "complete"
    # Even a model that ignores the note cannot add the same task again.
    assert len(records(client, "task")) == 1
    asked = fakes.asked[-1][1]
    note = next(message.text for message in asked if "cut off" in message.text)
    assert "do not do it again: Added “Call Ana”" in note and note.endswith("It is")


def test_a_model_that_goes_round_in_circles_is_stopped(
    client: TestClient, fakes: FakeModels
) -> None:
    fakes.answers[OPUS] = [[use("list_tasks")]]
    reply = say(client, "What is there to do?")
    assert reply["state"] == "incomplete" and "more steps" in reply["problem"]
    assert len(fakes.asked) <= 13


def test_a_provider_that_gives_tool_calls_no_id_still_works(
    client: TestClient, fakes: FakeModels
) -> None:
    asked = use("add_task", title="Call Sam")
    asked.tool_call_chunks[0]["id"] = None
    fakes.answers[OPUS] = [[asked], ["Added."]]
    reply = say(client, "Remind me to call Sam", "tasks")
    assert reply["text"].endswith("Added.") and reply["actions"][0]["title"] == "Call Sam"


def test_without_a_key_the_helper_answers(
    client: TestClient, app: FastAPI, fakes: FakeModels
) -> None:
    app.state.gateway.keys = KeyRing({})
    assert "no language model is connected" in say(client, "Hello")["text"]
    assert fakes.asked == [] and client.get("/api/v1/usage").json()["all"]["calls"] == 0


def test_costs_stay_and_words_go_when_a_chat_is_removed_for_good(
    client: TestClient, fakes: FakeModels, app: FastAPI
) -> None:
    reply = say(client, "A secret")
    [call] = client.get(f"/api/v1/usage/replies/{reply['id']}").json()
    client.delete(f"/api/v1/records/{reply['chat']}")
    assert client.get("/api/v1/usage/answers").json()["items"][0]["title"] == ""
    import asyncio

    from app.core.database import Database
    from app.repositories.records import RecordStore

    async def empty() -> None:
        database = Database(app.state.settings_store.current.data_folder)
        await RecordStore(database).empty_trash(datetime.now(UTC) + timedelta(days=1))
        await database.close()

    asyncio.run(empty())
    assert client.get(f"/api/v1/usage/calls/{call['id']}/text").status_code == 404
    assert client.get("/api/v1/usage").json()["all"]["usd"] == reply["cost"]["usd"]
