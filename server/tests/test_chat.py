"""Replies that arrive bit by bit, are stopped, lose their reader, and go on."""

import json
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.records import Message
from app.services import chat as chat_service
from tests.conftest import LocalClient, sign_in

WORDS = ["The plan 🚀 ", "changed ", "on Saturday."]


class Source:
    """Writes the words one by one, and only as far as the test allows."""

    def __init__(self) -> None:
        self.allowed = 99
        self.fails = False
        self.asked: list[tuple[list[str], str]] = []

    async def write(self, messages: list[Message], so_far: str) -> AsyncIterator[str]:
        import asyncio

        self.asked.append(([message.text for message in messages], so_far))
        position = 0
        for number, word in enumerate(WORDS):
            while number >= self.allowed:
                if self.fails:
                    raise ConnectionError
                await asyncio.sleep(0.01)
                yield ""
            position += len(word)
            if position > len(so_far):
                yield word


@pytest.fixture
def source(app: FastAPI) -> Source:
    source = Source()
    app.state.chat.source = source
    return source


@pytest.fixture
def chat(app: FastAPI, source: Source) -> Iterator[TestClient]:
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def send(client: TestClient, text: str = "What changed?", **more: Any) -> dict[str, Any]:
    body = {"save_id": str(uuid4()), "text": text, **more}
    answer = client.post("/api/v1/chats/messages", json=body)
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def read(client: TestClient, reply_id: str, start: int = 0) -> list[dict[str, Any]]:
    answer = client.get(f"/api/v1/replies/{reply_id}", params={"start": start})
    return [json.loads(line) for line in answer.text.splitlines()]


def messages(client: TestClient, chat_id: str) -> dict[str, Any]:
    found: dict[str, Any] = client.get(f"/api/v1/chats/{chat_id}/messages").json()
    return found


def wait_for(client: TestClient, chat_id: str, state: str, text: str) -> None:
    for _ in range(300):
        found = messages(client, chat_id)
        last = found["messages"][-1]
        if found["writing"] is None and last["state"] == state and last["text"] == text:
            return
        time.sleep(0.02)
    raise AssertionError(found)


def test_a_reply_arrives_and_is_saved_as_complete(chat: TestClient) -> None:
    sent = send(chat, "What changed in Alpha?\nप्रोजेक्ट")
    lines = read(chat, sent["reply"]["id"])

    assert "".join(line["text"] for line in lines) == "".join(WORDS)
    assert lines[-1]["end"] == "complete" and lines[-1]["at"] == len("".join(WORDS))
    chat_id = sent["message"]["conversation_id"]
    wait_for(chat, chat_id, "complete", "".join(WORDS))
    listed = chat.get("/api/v1/chats").json()
    assert [(c["id"], c["title"]) for c in listed["chats"]] == [
        (chat_id, "What changed in Alpha? प्रोजेक्ट")
    ]


def test_a_message_that_is_sent_twice_is_saved_once(chat: TestClient, source: Source) -> None:
    body = {"save_id": str(uuid4()), "text": "Hello"}
    answers = [chat.post("/api/v1/chats/messages", json=body).json() for _ in range(3)]
    read(chat, answers[0]["reply"]["id"])
    answers.append(chat.post("/api/v1/chats/messages", json=body).json())
    assert len({answer["reply"]["id"] for answer in answers}) == 1
    assert len(messages(chat, answers[0]["message"]["conversation_id"])["messages"]) == 2
    assert len(source.asked) == 1


def test_stop_ends_the_reply_and_keeps_the_text(chat: TestClient, source: Source) -> None:
    source.allowed = 1
    sent = send(chat)
    reply_id, chat_id = sent["reply"]["id"], sent["message"]["conversation_id"]
    time.sleep(0.2)
    assert messages(chat, chat_id)["writing"] == reply_id
    assert messages(chat, chat_id)["messages"][-1]["state"] == "incomplete"

    stopped = chat.post(f"/api/v1/replies/{reply_id}/stop").json()

    assert (stopped["state"], stopped["text"]) == ("stopped", WORDS[0])
    assert read(chat, reply_id)[-1]["end"] == "stopped"

    source.allowed = 99
    chat.post(f"/api/v1/replies/{reply_id}/continue", json={})
    rest = read(chat, reply_id, start=len(WORDS[0]))
    assert "".join(line["text"] for line in rest) == "".join(WORDS[1:])
    assert source.asked[-1] == (["What changed?"], WORDS[0])
    wait_for(chat, chat_id, "complete", "".join(WORDS))


def test_nobody_reads_so_the_reply_ends(
    chat: TestClient, source: Source, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_service, "WAIT_FOR_READER_SECONDS", 0.1)
    source.allowed = 2
    sent = send(chat)
    wait_for(chat, sent["message"]["conversation_id"], "incomplete", "".join(WORDS[:2]))


def test_a_broken_source_leaves_an_incomplete_reply(chat: TestClient, source: Source) -> None:
    source.allowed, source.fails = 1, True
    sent = send(chat)
    assert read(chat, sent["reply"]["id"])[-1]["end"] == "incomplete"
    wait_for(chat, sent["message"]["conversation_id"], "incomplete", WORDS[0])

    source.fails, source.allowed = False, 99
    path = f"/api/v1/replies/{sent['reply']['id']}/continue"
    chat.post(path, json={"from_start": True})
    assert "".join(line["text"] for line in read(chat, sent["reply"]["id"])) == "".join(WORDS)
    assert source.asked[-1][1] == ""
    wait_for(chat, sent["message"]["conversation_id"], "complete", "".join(WORDS))
    assert chat.post(path, json={}).status_code == 400


def test_a_restart_of_lumi_leaves_an_incomplete_reply(app: FastAPI, source: Source) -> None:
    headers = sign_in(app)
    source.allowed = 1
    with LocalClient(app, headers=headers) as client:
        sent = send(client)
        time.sleep(0.2)
    with LocalClient(app, headers=headers) as client:
        wait_for(client, sent["message"]["conversation_id"], "incomplete", WORDS[0])


def test_one_reply_at_a_time_in_a_chat(chat: TestClient, source: Source) -> None:
    source.allowed = 1
    sent = send(chat)
    chat_id = sent["message"]["conversation_id"]
    body = {"save_id": str(uuid4()), "text": "And now?", "chat_id": chat_id}
    refused = chat.post("/api/v1/chats/messages", json=body)
    assert refused.status_code == 400 and "stop it first" in refused.json()["error"]["message"]
    source.allowed = 99
    read(chat, sent["reply"]["id"])
    wait_for(chat, chat_id, "complete", "".join(WORDS))
    second = send(chat, "And now?", chat_id=chat_id)
    read(chat, second["reply"]["id"])
    assert source.asked[-1][0] == ["What changed?", "".join(WORDS), "And now?"]
    path = f"/api/v1/replies/{sent['reply']['id']}/continue"
    assert chat.post(path, json={}).status_code == 400


def test_a_chat_that_goes_to_the_trash_stops_its_reply(chat: TestClient, source: Source) -> None:
    source.allowed = 1
    sent = send(chat)
    chat_id = sent["message"]["conversation_id"]
    assert chat.delete(f"/api/v1/records/{chat_id}").status_code == 204
    source.allowed = 99
    time.sleep(0.2)
    assert chat.get("/api/v1/chats").json()["total"] == 0
    assert chat.get(f"/api/v1/replies/{sent['reply']['id']}").status_code == 404


def test_older_messages_come_page_by_page(chat: TestClient) -> None:
    chat_id = None
    for number in range(3):
        sent = send(chat, f"Question {number}", chat_id=chat_id)
        chat_id = sent["message"]["conversation_id"]
        read(chat, sent["reply"]["id"])
        wait_for(chat, chat_id, "complete", "".join(WORDS))
    path = f"/api/v1/chats/{chat_id}/messages"
    newest = chat.get(path, params={"limit": 2}).json()
    assert newest["has_more"] and newest["messages"][0]["text"] == "Question 2"
    before = newest["messages"][0]["id"]
    older = chat.get(path, params={"limit": 50, "before": before}).json()
    assert [m["text"] for m in older["messages"]][::2] == ["Question 0", "Question 1"]
    assert not older["has_more"]


def test_the_local_helper_finds_the_notes_of_the_user(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_service.LocalHelper, "PAUSE_SECONDS", 0)
    with LocalClient(app, headers=sign_in(app)) as client:
        note = {"kind": "note", "title": "Alpha plan", "text": "Cutover  is on\nSaturday."}
        client.post("/api/v1/records", json={"save_id": str(uuid4()), "record": note})
        sent = send(client, "When is the cutover?")
        text = "".join(line["text"] for line in read(client, sent["reply"]["id"]))
        assert "no language model" in text and "Note: Alpha plan\nCutover is on Saturday." in text
        sent = send(client, "?")
        assert "found nothing" in "".join(x["text"] for x in read(client, sent["reply"]["id"]))
