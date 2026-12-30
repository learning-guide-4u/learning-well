"""The one entry point: who gets a message, what it says when nobody fits, and what it learns."""

import json
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage

from app.services.router import alike
from tests.fake_models import FakeModels, ProviderError, Step
from tests.test_assistants import OPUS, client, fakes, prompt, read, say

__all__ = ["client", "fakes"]
API = "/api/v1"


class Desk:
    """Answers as the router if it is asked as one, and otherwise as the assistant."""

    def __init__(self, *parts: tuple[str, str], missing: str = "") -> None:
        self.said: Any = {
            "parts": [{"assistant": name, "part": part, "why": "It fits."} for name, part in parts],
            "missing": missing,
        }
        self.routed: list[str] = []
        self.told: list[str] = []

    def __call__(self, messages: list[BaseMessage]) -> list[Step]:
        if "You decide which assistant" in messages[0].text:
            self.routed.append(f"{messages[0].text}\n{messages[1].text}")
            if isinstance(self.said, BaseException):
                return [self.said]
            return [json.dumps(self.said)]
        self.told.append(messages[-1].text)
        return [f"Answer {len(self.told)}."]


def test_a_message_finds_its_assistant(client: TestClient, fakes: FakeModels) -> None:
    desk = Desk(("calendar", "Move the sync"))
    fakes.answers[OPUS] = [desk]
    reply = say(client, "Move the sync to four", "auto")
    [route] = reply["routes"]
    assert (route["assistant"], route["why"], route["is_done"]) == ("calendar", "It fits.", True)
    assert reply["text"] == "Answer 1." and reply["assistant"] == "auto"
    assert any(line.get("routes") for line in reply["lines"])
    assert "Your part" not in desk.told[0]  # It got the whole message.

    # The next message can go on with the talk, so the router sees what was said.
    say(client, "And tell me when it ends", "auto", reply["chat"])
    assert "calendar: Answer 1." in desk.routed[1] and "Move the sync to four" in desk.routed[1]


def test_two_assistants_share_a_message(client: TestClient, fakes: FakeModels) -> None:
    desk = Desk(("documents", "What does the report say?"), ("tasks", "Add a task"))
    fakes.answers[OPUS] = [desk]
    reply = say(client, "What does the report say? And add a task", "auto")
    assert reply["text"] == "Answer 1.\n\nAnswer 2."
    first, second = reply["routes"]
    assert (first["start"], second["start"]) == (0, len("Answer 1.\n\n"))
    assert "Your part: What does the report say?" in desk.told[0]
    assert "Answer 1." in desk.told[1] and "Your part: Add a task" in desk.told[1]


def test_nobody_fits(client: TestClient, fakes: FakeModels) -> None:
    desk = Desk(missing="Booking a flight needs a travel tool.")
    fakes.answers[OPUS] = [desk]
    reply = say(client, "Book me a flight to Oslo", "auto")
    assert reply["text"] == "Booking a flight needs a travel tool."
    assert reply["routes"] == [] and desk.told == []  # No assistant had to invent something.
    [card] = reply["actions"]
    assert card["record_kind"] == "nobody"


def test_a_correction_is_learned(client: TestClient, fakes: FakeModels) -> None:
    desk = Desk(("tasks", "x"))
    fakes.answers[OPUS] = [desk]
    wrong = say(client, "What is open for the Alpha steering?", "auto")
    body = {"save_id": str(uuid4()), "assistant": "documents"}
    sent = client.post(f"{API}/replies/{wrong['id']}/correct", json=body)
    assert sent.status_code == 200, sent.text
    assert sent.json()["message"]["text"] == "What is open for the Alpha steering?"
    better = read(client, wrong["chat"], sent.json()["reply"]["id"])
    assert better["assistant"] == "documents"

    # Nearly the same words: the user has the last word, and no model is asked.
    asked = len(desk.routed)
    again = say(client, "What's open for the Alpha steering", "auto")
    assert again["routes"][0]["assistant"] == "documents" and len(desk.routed) == asked
    # Similar words: the model sees the correction as an example.
    say(client, "What is open for the Alpha budget?", "auto")
    assert "“What is open for the Alpha steering?” is for documents" in desk.routed[-1]

    [learned] = client.get(f"{API}/extensions").json()["corrections"]
    assert (learned["wrong"], learned["assistant"]) == ("tasks", "documents")
    assert client.delete(f"{API}/corrections/{learned['id']}").status_code == 204
    say(client, "What is open for the Alpha steering?", "auto")
    assert len(desk.routed) == asked + 2

    body = {"save_id": str(uuid4()), "assistant": "own:nobody"}
    assert client.post(f"{API}/replies/{wrong['id']}/correct", json=body).status_code >= 400


@pytest.mark.parametrize(
    "said", ["no json", {"parts": [{"assistant": "astronaut"}]}, ProviderError(500)]
)
def test_words_decide_without_a_model(client: TestClient, fakes: FakeModels, said: Any) -> None:
    desk = Desk()
    desk.said = said
    fakes.answers[OPUS] = [desk]
    ask = client.post(f"{API}/routes/test", json={"text": "Cancel the appointment"}).json()
    assert ask["routes"][0]["assistant"] == "calendar"
    ask = client.post(f"{API}/routes/test", json={"text": "Sort out everything"}).json()
    assert ask["routes"][0]["assistant"] == "personal"


def test_an_own_assistant_is_found_and_keeps_its_limits(
    client: TestClient, fakes: FakeModels
) -> None:
    own = {
        "kind": "assistant", "title": "Reading list", "purpose": "What I want to read",
        "instructions": "Name the author too.", "areas": ["notes"],
    }  # fmt: skip
    made = client.post(f"{API}/records", json={"save_id": str(uuid4()), "record": own})
    assert made.status_code == 201, made.text
    record = made.json()["record"]
    name = f"own:{record['id']}"
    desk = Desk((name, "x"))
    fakes.answers[OPUS] = [desk]
    reply = say(client, "What was next to read?", "auto")
    assert reply["routes"][0]["assistant"] == name
    assert "Reading list, made by the user. What I want to read" in desk.routed[0]
    assert "Name the author too." in prompt(fakes)
    tools = set(fakes.asked[-1][2])
    assert "search" in tools and not tools & {"add_note", "read_calendar", "list_tasks", "add_task"}

    # Switched off, nobody can choose it any more.
    body = {"save_id": str(uuid4()), "base_version": 1, "changes": {"is_on": False}}
    assert client.patch(f"{API}/records/{record['id']}", json=body).status_code == 200
    assert name not in client.get(f"{API}/extensions").json()["names"]
    say(client, "What was next to read?", "auto")
    assert name not in desk.routed[-1]


def test_how_alike_two_messages_are() -> None:
    assert alike("What is on my calendar?", "what's on the calendar") > 0.4
    assert alike("Move the sync", "Pay the rent") == 0
    assert alike("", "") == 0
