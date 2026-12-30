"""What Lumi remembers: learning, merging, conflicts, forgetting, and the answer to "why?"."""

import sqlite3
from collections.abc import Callable, Coroutine
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import DATABASE_NAME, upgrade_database
from app.core.records import Memory, Role, new_record
from app.core.settings import SettingsStore
from app.services.memories import Memories, differs, says_same, strength
from tests.conftest import undo_until
from tests.fake_models import use
from tests.test_answers import client as client  # Its folder with documents is needed here too.
from tests.test_answers import folder as folder
from tests.test_assistants import OPUS, say
from tests.test_documents import index
from tests.test_runs import API, Brain, meet
from tests.test_runs import brain as brain


@pytest.fixture(autouse=True)
def no_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lumi tidies up at its start and each minute. Here, only the tests say when."""

    async def wait(_: Memories) -> None:
        return

    monkeypatch.setattr(Memories, "watch", wait)


@pytest.fixture
def run(client: TestClient) -> Callable[..., Any]:
    """Call a part of Lumi inside its own loop."""

    def call(work: Callable[..., Coroutine[Any, Any, Any]], *values: Any) -> Any:
        assert client.portal
        return client.portal.call(work, *values)

    return call


def add(client: TestClient, text: str) -> str:
    answer = client.post(f"{API}/memories", json={"save_id": str(uuid4()), "text": text})
    assert answer.status_code == 200, answer.text
    return str(answer.json())


def listed(client: TestClient, *states: str, q: str = "") -> dict[str, Any]:
    params: dict[str, Any] = {"q": q, "state": states} if states else {"q": q}
    items = client.get(f"{API}/memories", params=params).json()["items"]
    return {item["memory"]["text"]: item for item in items}


def why(client: TestClient, memory_id: str) -> Any:
    return client.get(f"{API}/memories/{memory_id}").json()


def fact(text: str, quote: str, **values: Any) -> dict[str, Any]:
    return {"facts": [{"text": text, "quote": quote, "sure": 90, **values}]}


def chat(client: TestClient, app: FastAPI, brain: Brain, text: str) -> str:
    """Say something in a chat of its own. The assistant answers with one word."""
    app.state.gateway.maker.__self__.answers[OPUS] = [["Fine."]]
    chat_id = str(say(client, text)["chat"])
    app.state.gateway.maker.__self__.answers[OPUS] = [brain]
    return chat_id


def old_memory(text: str, days: int, **values: Any) -> Memory:
    said = datetime.now(UTC) - timedelta(days=days)
    found = new_record("memory", {"text": text, "origin": "chat", "said_at": said, **values})
    assert isinstance(found, Memory)
    return found


def test_lumi_learns_with_a_source(
    client: TestClient, app: FastAPI, brain: Brain, run: Any
) -> None:
    said = "Plan my week. Please don't put anything before 11 if you can help it."
    chat_id = chat(client, app, brain, said)
    brain.says["learn"] = fact("Prefers meetings after 11:00", "don't put anything before 11")
    memories: Memories = app.state.memories
    assert run(memories.learn, UUID(chat_id)) == 1
    [item] = listed(client).values()
    assert item["memory"]["origin"] == "chat" and item["strength"] == 90
    shown = why(client, item["memory"]["id"])
    assert shown["source"]["kind"] == "message" and shown["source"]["chat_id"] == chat_id
    assert shown["memory"]["proof"] == "don't put anything before 11"
    assert "Lumi noticed it in what you said" in shown["answer"]
    assert "sure (90 of 100)" in shown["answer"]
    assert run(memories.learn, UUID(chat_id)) == 0  # Nothing new was said since.
    assert brain.asked.count("learn") == 1

    client.delete(f"{API}/records/{chat_id}")
    assert "deleted since" in why(client, item["memory"]["id"])["answer"]


@pytest.mark.parametrize(
    "said",
    [
        fact("Likes tea", "I like tea"),  # Nobody said that.
        fact("Password is blue-horse", "my password: blue-horse"),
        {"facts": "none"},
        "no JSON at all",
    ],
)
def test_what_must_not_be_learned(
    client: TestClient, app: FastAPI, brain: Brain, run: Any, said: Any
) -> None:
    chat_id = chat(client, app, brain, "Remember, my password: blue-horse")
    brain.says["learn"] = said
    assert run(app.state.memories.learn, UUID(chat_id)) == 0
    assert listed(client) == {}


def test_the_user_can_switch_learning_off(
    client: TestClient, app: FastAPI, brain: Brain, run: Any
) -> None:
    chat_id = chat(client, app, brain, "I like tea")
    brain.says["learn"] = fact("Likes tea", "I like tea")
    answer = client.patch(f"{API}/chats/{chat_id}", json={"learning_paused": True})
    assert answer.status_code == 204, answer.text
    assert run(app.state.memories.learn, UUID(chat_id)) == 0 and "learn" not in brain.asked


def test_quiet_chats_are_found(client: TestClient, app: FastAPI, brain: Brain, run: Any) -> None:
    chat_id = chat(client, app, brain, "I like tea")
    store = app.state.memories.store
    now = datetime.now(UTC)
    assert run(store.quiet_chats, now - timedelta(minutes=5)) == []
    assert run(store.quiet_chats, now + timedelta(minutes=1)) == [UUID(chat_id)]
    brain.says["learn"] = {"facts": []}
    run(app.state.memories.learn, UUID(chat_id))
    assert run(store.quiet_chats, now + timedelta(minutes=1)) == []


def test_hearing_it_again_makes_it_surer(
    client: TestClient, app: FastAPI, brain: Brain, run: Any
) -> None:
    for number, sure in enumerate((60, 60)):
        chat_id = chat(client, app, brain, f"I like tea {number}")
        brain.says["learn"] = fact("Likes tea", "I like tea", sure=sure)
        run(app.state.memories.learn, UUID(chat_id))
    [item] = listed(client).values()
    assert item["strength"] == 65


def test_a_newer_fact_replaces_what_was_noticed(
    client: TestClient, app: FastAPI, brain: Brain, run: Any
) -> None:
    memories = app.state.memories
    brain.says["learn"] = fact("Lives in Pune", "I live in Pune")
    run(memories.learn, UUID(chat(client, app, brain, "I live in Pune")))
    brain.says["learn"] = fact("Lives in Zurich", "I moved to Zurich", replaces=1)
    run(memories.learn, UUID(chat(client, app, brain, "I moved to Zurich")))
    assert [*listed(client, "active")] == ["Lives in Zurich"]
    [gone] = listed(client, "dropped").values()
    assert gone["memory"]["reason"] == "It has changed: “Lives in Zurich”."
    client.post(f"{API}/memories/{gone['memory']['id']}/decide", json={"keep": "back"})
    assert len(listed(client, "active")) == 2


def test_what_the_user_told_is_never_replaced_silently(
    client: TestClient, app: FastAPI, brain: Brain, run: Any
) -> None:
    add(client, "Prefers short answers")
    brain.says["learn"] = fact("Likes detailed summaries", "I like detail", replaces=1)
    run(app.state.memories.learn, UUID(chat(client, app, brain, "I like detail")))
    items = listed(client, "conflict")
    assert items["Prefers short answers"]["against"] == ["Likes detailed summaries"]
    assert client.get(f"{API}/memories").json()["counts"]["conflict"] == 2

    chosen = items["Prefers short answers"]["memory"]["id"]
    client.post(f"{API}/memories/{chosen}/decide", json={"keep": "this"})
    assert [*listed(client, "active")] == ["Prefers short answers"]
    assert "You kept" in listed(client, "dropped")["Likes detailed summaries"]["memory"]["reason"]


def test_opposites_are_in_conflict_until_the_user_decides(client: TestClient) -> None:
    first = add(client, "Prefers meetings after 11:00")
    add(client, "Prefers meetings before 11:00")
    assert len(listed(client, "conflict")) == 2
    assert client.post(f"{API}/memories/clean").json() == {
        "merged": 0, "dropped": 0, "conflicts": 2,
    }  # fmt: skip
    client.post(f"{API}/memories/{first}/decide", json={"keep": "both"})
    assert len(listed(client, "active")) == 2
    client.post(f"{API}/memories/clean")  # It does not come up again.
    assert len(listed(client, "active")) == 2
    again = client.post(f"{API}/memories/{first}/decide", json={"keep": "this"})
    assert again.status_code == 400


def test_an_assistant_hears_about_the_doubt(client: TestClient, app: FastAPI, brain: Brain) -> None:
    add(client, "Prefers meetings after 11:00")
    other = add(client, "Prefers meetings before 11:00")
    fakes = app.state.gateway.maker.__self__
    fakes.answers[OPUS] = [["Fine."]]
    say(client, "Hello")
    prompt = fakes.asked[-1][1][0].text
    assert "Prefers meetings after 11:00 (in doubt: Conflicts with" in prompt
    assert why(client, other)["uses"][0]["assistant"] == "personal"
    client.delete(f"{API}/memories/{other}")
    [left] = listed(client).values()
    assert left["memory"]["state"] == "active"  # Its opponent is gone.


def test_a_document_can_speak_against_a_memory(
    client: TestClient, app: FastAPI, folder: Path, brain: Brain
) -> None:
    (folder / "plan.md").write_text("The hosting budget is 48,000 dollars.", encoding="utf-8")
    index(client, folder)
    memory_id = add(client, "The hosting budget is 12,000 dollars")
    shown = why(client, memory_id)
    assert shown["memory"]["state"] == "conflict" and "in plan.md" in shown["memory"]["reason"]
    client.post(f"{API}/memories/{memory_id}/decide", json={"keep": "this"})
    client.post(f"{API}/memories/clean")
    assert why(client, memory_id)["memory"]["state"] == "active"


def test_tidying_up(client: TestClient, app: FastAPI, brain: Brain, run: Any) -> None:
    records = app.state.records
    for memory in (
        old_memory("Is in Zurich this week", 20, until=date.today() - timedelta(days=9)),
        old_memory("Likes blue pens", 900, confidence=60),
        old_memory("Works in the IST zone", 3, confidence=60),
        old_memory("Works in IST zone", 2, confidence=80),
        old_memory("Time zone of work: India", 1, confidence=70),
    ):
        run(records.create, memory, Role.ASSISTANT, str(memory.id))
    brain.says["compare"] = {"same": [[3, 4], [4, 5], [9, 1]], "against": "none"}
    done = client.post(f"{API}/memories/clean").json()
    assert done["dropped"] == 2 and done["merged"] == 2
    [kept] = listed(client, "active").values()
    assert kept["memory"]["text"] == "Works in IST zone" and kept["merged"] == 2
    reasons = {text: item["memory"]["reason"] for text, item in listed(client, "dropped").items()}
    assert reasons["Is in Zurich this week"].startswith("It held only until")
    assert "did not hear it again" in reasons["Likes blue pens"]
    assert "2 other facts say the same" in why(client, kept["memory"]["id"])["answer"]


def test_a_model_cannot_merge_opposites(client: TestClient, brain: Brain) -> None:
    add(client, "Never wants calls on Friday")
    add(client, "Always free for calls on Friday")
    brain.says["compare"] = {"same": [[1, 2]]}
    assert client.post(f"{API}/memories/clean").json()["merged"] == 0
    assert len(listed(client, "conflict")) == 2


def test_forgotten_for_good(
    client: TestClient, app: FastAPI, brain: Brain, run: Any, store: SettingsStore
) -> None:
    chat_id = chat(client, app, brain, "My shoe size is fortytwo by the way")
    learned = fact("Shoe size is fortytwo", "My shoe size is fortytwo")
    brain.says["learn"] = learned
    run(app.state.memories.learn, UUID(chat_id))
    [item] = listed(client).values()
    assert client.delete(f"{API}/memories/{item['memory']['id']}").status_code == 204
    assert listed(client) == {}
    trash = client.get(f"{API}/trash").json()["items"]
    assert all(entry["record"]["kind"] != "memory" for entry in trash)
    # The message stays, but the fact is not taken from it again, also not in other words.
    learned["facts"].append({"text": "Wears size fortytwo", "quote": "My shoe size is fortytwo"})
    assert run(app.state.memories._learn_from, *run(_parts, app, chat_id)) == 0
    raw = (store.current.data_folder / DATABASE_NAME).read_bytes()
    assert b"Shoe size is fortytwo" not in raw


async def _parts(app: FastAPI, chat_id: str) -> tuple[Any, Any, Any]:
    records = app.state.records
    messages = await records.messages(UUID(chat_id), 10)
    return await records.get(UUID(chat_id)), messages, [m for m in messages if m.role == "user"]


def test_correcting_a_memory(client: TestClient) -> None:
    memory_id = add(client, "Works in Pune")
    body = {"save_id": str(uuid4()), "base_version": 1, "text": "Works in Zurich"}
    assert client.patch(f"{API}/memories/{memory_id}", json=body).status_code == 204
    assert why(client, memory_id)["versions"] == 2
    secret = {**body, "save_id": str(uuid4()), "base_version": 2, "text": "password: blue-horse"}
    assert client.patch(f"{API}/memories/{memory_id}", json=secret).status_code == 400
    assert [*listed(client, q="zurich")] == ["Works in Zurich"] and listed(client, q="pune") == {}


def test_remembering_twice_in_a_chat(client: TestClient, app: FastAPI, brain: Brain) -> None:
    fakes = app.state.gateway.maker.__self__
    fakes.answers[OPUS] = [
        [use("remember", text="Never schedule on Fridays")],
        ["Done."],
        [use("remember", text="never schedule on fridays")],
        ["Done."],
    ]
    say(client, "Never schedule on Fridays")
    say(client, "As I said, never on Fridays")
    [item] = listed(client).values()
    assert item["memory"]["proof"] == "As I said, never on Fridays" and item["strength"] == 100


def test_rules_for_words() -> None:
    assert says_same("Works in the IST zone", "works in IST zone")
    assert differs("Likes tea", "Does not like tea") and differs("Has 2 cats", "Has 3 cats")
    assert not says_same("Likes tea", "Likes coffee") and not differs("Likes tea", "Like tea")
    faded = old_memory("Likes tea", 200, confidence=70)
    assert strength(faded, datetime.now(UTC)) == 50


def test_short_opposites_are_noticed(client: TestClient) -> None:
    add(client, "Likes short answers")
    add(client, "Likes long answers")
    add(client, "Likes long walks")
    assert set(listed(client, "conflict")) == {"Likes short answers", "Likes long answers"}


def test_going_back_to_the_older_release(
    client: TestClient, app: FastAPI, brain: Brain, run: Any, store: SettingsStore
) -> None:
    meet(client)
    add(client, "Likes tea")
    gone = old_memory("Likes milk", 1, state="dropped")
    run(app.state.records.create, gone, Role.ASSISTANT, str(gone.id))
    folder = store.current.data_folder
    undo_until(folder, "0009")
    with closing(sqlite3.connect(folder / DATABASE_NAME)) as database:
        rows = database.execute(
            "SELECT content ->> 'text', content ->> 'format', content ->> 'origin', "
            "deleted_at IS NULL FROM records WHERE kind = 'memory' ORDER BY 1"
        ).fetchall()
        assert rows == [("Likes milk", 2, None, 0), ("Likes tea", 2, None, 1)]
        kept = "SELECT count(*) FROM records WHERE kind = 'task'"
        assert database.execute(kept).fetchone() == (2,)
        purposes = database.execute("SELECT DISTINCT purpose FROM model_calls").fetchall()
        assert purposes == [("documents",)]
    assert upgrade_database(folder)
    [tea] = listed(client).values()
    assert tea["memory"]["origin"] == "told"
