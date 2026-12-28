from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.records import Conversation, Role
from app.repositories.records import RecordStore

RECORDS = "/api/v1/records"


def create(client: TestClient, kind: str, **content: Any) -> dict[str, Any]:
    body = {"save_id": str(uuid4()), "record": {"kind": kind, **content}}
    response = client.post(RECORDS, json=body)
    assert response.status_code == 201, response.text
    record: dict[str, Any] = response.json()["record"]
    return record


def change(client: TestClient, record: dict[str, Any], **changes: Any) -> Any:
    body = {"save_id": str(uuid4()), "base_version": record["version"], "changes": changes}
    return client.patch(f"{RECORDS}/{record['id']}", json=body)


def titles(client: TestClient, **query: Any) -> list[str]:
    response = client.get(RECORDS, params=query)
    assert response.status_code == 200, response.text
    return [item["record"]["title"] for item in response.json()["items"]]


def test_a_task_can_be_created_changed_deleted_and_restored(client: TestClient) -> None:
    project = create(client, "project", title="Alpha")
    due = {"at": "2026-03-03T17:00:00+05:30", "zone": "Asia/Kolkata"}
    task = create(client, "task", title="Send budget", due=due, project_id=project["id"])
    address = f"{RECORDS}/{task['id']}"
    assert (task["version"], task["status"], task["due"]) == (1, "open", due)

    changed = change(client, task, status="done").json()["record"]
    assert (changed["version"], changed["status"]) == (2, "done")
    assert client.get(address).json()["record"] == changed
    assert client.get(f"{RECORDS}/{project['id']}/linked").json() == {"count": 1}

    assert client.delete(address).status_code == client.delete(address).status_code == 204
    assert client.get(address).json()["error"]["code"] == "not_found"
    [item] = client.get("/api/v1/trash").json()["items"]
    assert item["record"]["title"] == "Send budget"
    assert item["until"] > item["since"]

    assert client.post(f"{address}/restore").json()["record"] == changed
    assert client.get("/api/v1/trash").json()["items"] == []


def test_a_repeated_save_is_done_once(client: TestClient) -> None:
    body = {"save_id": str(uuid4()), "record": {"kind": "note", "title": "Once"}}
    answers = [client.post(RECORDS, json=body).json() for _ in range(3)]
    assert answers[0] == answers[1] == answers[2]
    assert titles(client, kind="note") == ["Once"]

    address = f"{RECORDS}/{answers[0]['record']['id']}"
    edit = {"save_id": str(uuid4()), "base_version": 1, "changes": {"text": "More"}}
    answers = [client.patch(address, json=edit).json() for _ in range(3)]
    assert answers[0] == answers[1] == answers[2]
    assert answers[0]["record"]["version"] == 2


def test_lists_are_filtered_sorted_and_paged(client: TestClient) -> None:
    for number in range(5):
        create(client, "task", title=f"Task {number}", due=f"2026-03-0{number + 1}")
    create(client, "note", title="Cutover plan", text="Saturday night", pinned=True)

    query = {"kind": "task", "sort": "due", "descending": False, "limit": 2}
    assert titles(client, **query) == ["Task 0", "Task 1"]
    assert titles(client, **query, offset=4) == ["Task 4"]
    assert titles(client, kind="task", due="2026-03-02", zone="Asia/Kolkata") == ["Task 1"]
    assert titles(client, kind=["task", "note"], pinned=True) == ["Cutover plan"]
    count = client.get(RECORDS, params={"kind": "task", "status": "open", "limit": 0}).json()
    assert count == {"items": [], "total": 5}

    [found] = client.get(RECORDS, params={"kind": "note", "q": "cut"}).json()["items"]
    assert found["title"] == [
        {"text": "Cutover", "is_match": True},
        {"text": " plan", "is_match": False},
    ]


def test_history_can_be_read_and_restored(client: TestClient) -> None:
    note = create(client, "note", title="Ideas", text="Useful")
    change(client, note, text="Rewritten")
    address = f"{RECORDS}/{note['id']}/versions"

    # The two saves are only moments apart, but each of them can be found.
    every = client.get(address, params={"every_save": True}).json()["versions"]
    assert [version["number"] for version in every] == [2, 1]
    old = client.get(f"{address}/1").json()["record"]
    assert old["text"] == "Useful"
    body = {"save_id": str(uuid4()), "base_version": 2}
    restored = client.post(f"{address}/1/restore", json=body).json()["record"]
    assert (restored["version"], restored["text"]) == (3, "Useful")
    newest = client.get(address).json()["versions"][0]
    assert (newest["number"], newest["remark"]) == (3, "Restored version 1")
    assert client.get(f"{address}/9").status_code == 404


def test_two_changes_to_one_field_are_decided_by_the_user(client: TestClient) -> None:
    text = "Window: 20:00\nFreeze: 21:30\nRollback: later\n"
    note = create(client, "note", title="Plan", text=text)
    theirs = text.replace("20:00", "22:00").replace("later", "reopen")
    mine = text.replace("later", "go back")
    assert change(client, note, text=theirs, pinned=True).status_code == 200

    response = change(client, note, text=mine, title="Cutover plan")

    assert response.status_code == 409
    error = response.json()["error"]
    conflict = error["conflict"]
    assert (error["code"], conflict["fields"]) == ("changed_elsewhere", ["text"])
    assert (conflict["mine"]["text"], conflict["theirs"]["text"]) == (mine, theirs)
    combined = conflict["combined"]
    assert combined["text"] == (
        "Window: 22:00\nFreeze: 21:30\nRollback: go back\nRollback: reopen\n"
    )
    assert conflict["lines_to_check"] == [3, 4]
    # What only one side changed is in the suggestion too.
    assert (combined["title"], combined["pinned"]) == ("Cutover plan", True)
    assert client.get(f"{RECORDS}/{note['id']}").json()["record"]["text"] == theirs

    # After the decision, the save starts from their version.
    assert change(client, conflict["theirs"], text=mine).json()["record"]["version"] == 3


def test_a_suggestion_that_would_be_too_long_is_left_out(client: TestClient) -> None:
    task = create(client, "task", title="Long")
    change(client, task, notes="a" * 1500)
    conflict = change(client, task, notes="b" * 1500).json()["error"]["conflict"]
    assert (conflict["combined"], conflict["lines_to_check"]) == (None, [])


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"title": "  "}, "title", "Enter some text"),
        ({"due": "Private words"}, "due", None),
        ({"unknown": 1}, "unknown", None),
    ],
)
def test_wrong_change_names_the_field(
    client: TestClient, changes: dict[str, Any], field: str, message: str | None
) -> None:
    task = create(client, "task", title="Right")
    response = change(client, task, **changes)

    assert response.status_code == 422
    problems = response.json()["error"]["fields"]
    assert [problem["field"] for problem in problems] == [field]
    assert message is None or problems[0]["message"] == message
    assert "Private words" not in response.text
    assert client.get(f"{RECORDS}/{task['id']}").json()["record"] == task


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("GET", RECORDS, None, 422),  # No kind
        ("GET", f"{RECORDS}?kind=event", None, 422),
        ("GET", f"{RECORDS}?kind=task&zone=Mars", None, 422),
        ("GET", f"{RECORDS}?kind=task&due=0001-01-01", None, 422),
        ("GET", f"{RECORDS}?kind=task&limit=100000", None, 422),
        ("GET", f"{RECORDS}/not-an-id", None, 422),
        ("GET", f"{RECORDS}/{uuid4()}/versions/{10**30}", None, 422),
        ("GET", f"{RECORDS}/{uuid4()}", None, 404),
        ("DELETE", f"{RECORDS}/{uuid4()}", None, 404),
        ("POST", RECORDS, {"save_id": str(uuid4()), "record": {"kind": "event"}}, 422),
        ("POST", RECORDS, {"save_id": "again", "record": {"kind": "note"}}, 422),
    ],
)
def test_wrong_requests_are_explained(
    client: TestClient, method: str, path: str, body: Any, status: int
) -> None:
    response = client.request(method, path, json=body)
    assert response.status_code == status
    assert response.json()["error"]["message"]


def test_a_conversation_can_be_restored_but_not_edited_here(client: TestClient) -> None:
    app: Any = client.app
    records: RecordStore = app.state.records
    chat = Conversation(title="Money")
    assert client.portal is not None
    client.portal.call(records.create, chat, Role.USER, "chat")

    saved = {"id": str(chat.id), "version": 1}
    assert change(client, saved, title="Changed").json()["error"]["code"] == "refused"
    assert client.delete(f"{RECORDS}/{chat.id}").status_code == 204
    assert client.post(f"{RECORDS}/{chat.id}/restore").status_code == 200


def test_items_that_expire_soon_are_listed(client: TestClient) -> None:
    client.patch("/api/v1/settings", json={"changes": {"old_item_days": 30}})
    create(client, "task", title="Open")
    create(client, "task", title="Finished", status="done")

    trash = client.get("/api/v1/trash").json()
    assert [item["record"]["title"] for item in trash["expiring"]] == ["Finished"]
    assert (trash["items"], trash["trash_days"]) == ([], 30)
