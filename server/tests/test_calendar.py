"""The calendar over the API: clashes, and changes to one, the following or all times."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

CALENDAR = "/api/v1/calendar"
INDIA, ZURICH = "Asia/Kolkata", "Europe/Zurich"


def at(text: str, zone: str = INDIA) -> dict[str, str]:
    offset = "+05:30" if zone == INDIA else "+01:00"
    return {"at": f"{text.replace(' ', 'T')}:00{offset}", "zone": zone}


def create(
    client: TestClient, title: str, start: Any, end: Any, preview: bool = False, **more: Any
) -> dict[str, Any]:
    event = {"title": title, "start": start, "end": end, **more}
    body = {"save_id": str(uuid4()), "event": event, "preview": preview}
    response = client.post(CALENDAR, json=body)
    assert response.status_code == 200, response.text
    outcome: dict[str, Any] = response.json()
    return outcome


def weekly(client: TestClient, **repeat: Any) -> dict[str, Any]:
    """Every Wednesday from 4 March 2026, 15:00 to 16:00 in India."""
    rule = {"every": "week", "weekdays": ["wed"], **repeat}
    outcome = create(
        client, "Helio weekly", at("2026-03-04 15:00"), at("2026-03-04 16:00"), repeat=rule
    )
    event: dict[str, Any] = outcome["event"]
    return event


def send(
    client: TestClient,
    event: dict[str, Any],
    day: str,
    scope: str,
    action: str = "change",
    **more: Any,
) -> Any:
    preview = more.pop("preview", False)
    body = {
        "save_id": str(uuid4()),
        "base_version": event["version"],
        "day": day,
        "scope": scope,
        "action": action,
        "changes": more,
        "preview": preview,
    }
    return client.patch(f"{CALENDAR}/{event['id']}", json=body)


def change(client: TestClient, *arguments: Any, **more: Any) -> dict[str, Any]:
    response = send(client, *arguments, **more)
    assert response.status_code == 200, response.text
    outcome: dict[str, Any] = response.json()
    return outcome


def read(client: TestClient, first: str, last: str, zone: str = INDIA) -> dict[str, Any]:
    response = client.get(CALENDAR, params={"first": first, "last": last, "zone": zone})
    assert response.status_code == 200, response.text
    calendar: dict[str, Any] = response.json()
    return calendar


def shown(client: TestClient, first: str = "2026-03-01", last: str = "2026-04-05") -> list[str]:
    """What the user sees, such as "03-04 15:00 Helio weekly"."""
    return [
        f"{item['start']['at'][5:16].replace('T', ' ')} {item['title']}"
        for item in read(client, first, last)["items"]
    ]


def test_overlapping_events_clash_and_touching_ones_do_not(client: TestClient) -> None:
    create(client, "Sync", at("2026-03-03 10:00"), at("2026-03-03 10:30"))
    # 05:45 in Zurich is 10:15 in India, so clock times alone would hide this clash.
    create(client, "Review", at("2026-03-03 05:45", ZURICH), at("2026-03-03 06:15", ZURICH))
    create(client, "After", at("2026-03-03 10:45"), at("2026-03-03 11:00"))
    create(client, "Reminder", at("2026-03-03 10:10"), at("2026-03-03 10:10"))
    create(client, "Birthday", "2026-03-03", "2026-03-03")

    items = read(client, "2026-03-03", "2026-03-03")["items"]

    clashes = {item["title"]: [items[n]["title"] for n in item["clashes"]] for item in items}
    assert clashes == {
        "Birthday": [],
        "Sync": ["Review"],
        "Reminder": [],
        "Review": ["Sync"],
        "After": [],
    }


def test_the_user_hears_about_a_clash_before_saving_and_can_still_save(client: TestClient) -> None:
    create(client, "Beacon review", at("2026-03-11 15:30"), at("2026-03-11 16:30"))
    rule = {"every": "week"}
    new = ("Helio", at("2026-03-04 15:00"), at("2026-03-04 16:00"))

    [clash] = create(client, *new, preview=True, repeat=rule)["clashes"]

    assert (clash["day"], clash["title"]) == ("2026-03-11", "Beacon review")
    assert len(shown(client)) == 1  # The preview saved nothing.
    assert create(client, *new, repeat=rule)["clashes"] == [clash]


def test_a_repeated_save_makes_one_event(client: TestClient) -> None:
    event = {"title": "Once", "start": "2026-03-03", "end": "2026-03-03"}
    body = {"save_id": str(uuid4()), "event": event}
    answers = [client.post(CALENDAR, json=body).json() for _ in range(3)]
    assert answers[0] == answers[1] == answers[2]
    assert len(read(client, "2026-03-03", "2026-03-03")["items"]) == 1


def test_only_this_one_becomes_an_exception_and_can_be_undone(client: TestClient) -> None:
    event = weekly(client)

    moved = {"start": at("2026-03-11 16:00"), "end": at("2026-03-11 17:00")}
    event = change(client, event, "2026-03-11", "this", **moved)["event"]
    event = change(client, event, "2026-03-18", "this", "delete", reason="Travel")["event"]
    event = change(client, event, "2026-03-25", "this", title="Helio planning")["event"]

    assert shown(client, last="2026-04-01") == [
        "03-04 15:00 Helio weekly",
        "03-11 16:00 Helio weekly",
        "03-25 15:00 Helio planning",
        "04-01 15:00 Helio weekly",
    ]
    items = read(client, "2026-03-01", "2026-04-01")["items"]
    assert [item["exception"] for item in items] == [None, "moved", "changed", None]
    assert event["exceptions"][1]["reason"] == "Travel"

    for day in ("2026-03-11", "2026-03-18"):
        event = change(client, event, day, "this", "undo")["event"]
    # Changing something back by hand leaves no exception behind either.
    event = change(client, event, "2026-03-25", "this", title="Helio weekly")["event"]
    assert event["exceptions"] == []


def test_one_time_can_be_changed_twice(client: TestClient) -> None:
    event = weekly(client)
    moved = {"start": at("2026-03-12 09:00"), "end": at("2026-03-12 10:00")}
    event = change(client, event, "2026-03-11", "this", **moved)["event"]
    event = change(client, event, "2026-03-11", "this", location="Video call")["event"]

    [exception] = event["exceptions"]
    assert (exception["start"], exception["location"]) == (moved["start"], "Video call")
    assert exception["title"] is None  # So it follows a later change to the whole series.


def test_this_and_following_starts_a_new_series(client: TestClient) -> None:
    event = weekly(client, count=5)
    event = change(client, event, "2026-03-11", "this", title="Before")["event"]
    event = change(client, event, "2026-03-25", "this", "delete")["event"]

    later = {"start": at("2026-03-18 17:00"), "end": at("2026-03-18 18:00")}
    preview = change(client, event, "2026-03-18", "following", preview=True, **later)
    assert read(client, "2026-03-18", "2026-03-18")["items"][0]["start"] == at("2026-03-18 15:00")
    outcome = change(client, event, "2026-03-18", "following", **later)

    assert preview["new_event"]["repeat"] == outcome["new_event"]["repeat"]
    assert outcome["event"]["repeat"]["until"] == "2026-03-17"
    assert outcome["new_event"]["repeat"]["count"] == 3  # Two of the five were before.
    assert outcome["dropped"] == []
    assert shown(client, last="2026-04-30") == [
        "03-04 15:00 Helio weekly",
        "03-11 15:00 Before",
        "03-18 17:00 Helio weekly",
        "04-01 17:00 Helio weekly",
    ]


def test_a_retried_split_is_done_once(client: TestClient) -> None:
    event = weekly(client)
    body = {
        "save_id": str(uuid4()),
        "base_version": 1,
        "day": "2026-03-18",
        "scope": "following",
        "changes": {"title": "New name"},
    }
    address = f"{CALENDAR}/{event['id']}"
    first, second = (client.patch(address, json=body).json() for _ in range(2))

    assert (first["event"], first["new_event"]) == (second["event"], second["new_event"])
    assert len(read(client, "2026-03-18", "2026-03-18")["items"]) == 1


def test_all_moves_the_whole_series_with_its_exceptions(client: TestClient) -> None:
    event = weekly(client, until="2026-04-01")
    event = change(client, event, "2026-03-18", "this", "delete")["event"]

    # The user drags the meeting of the 11th from Wednesday 15:00 to Thursday 16:00.
    dragged = {"start": at("2026-03-12 16:00"), "end": at("2026-03-12 17:00")}
    outcome = change(client, event, "2026-03-11", "all", **dragged)

    assert (outcome["new_event"], outcome["dropped"]) == (None, [])
    assert outcome["event"]["repeat"]["weekdays"] == ["thu"]
    assert shown(client) == [
        "03-05 16:00 Helio weekly",
        "03-12 16:00 Helio weekly",
        "03-26 16:00 Helio weekly",
        "04-02 16:00 Helio weekly",
    ]


def test_an_exception_without_its_day_is_named_before_it_is_lost(client: TestClient) -> None:
    event = weekly(client)
    event = change(client, event, "2026-03-11", "this", title="Special")["event"]
    event = change(client, event, "2026-03-18", "this", "delete")["event"]
    fortnightly = {"every": "week", "interval": 2, "weekdays": ["wed"]}

    preview = change(client, event, "2026-03-04", "all", preview=True, repeat=fortnightly)
    assert [exception["day"] for exception in preview["dropped"]] == ["2026-03-11"]
    assert len(read(client, "2026-03-11", "2026-03-11")["items"]) == 1

    event = change(client, event, "2026-03-04", "all", repeat=fortnightly)["event"]
    assert [exception["day"] for exception in event["exceptions"]] == ["2026-03-18"]


@pytest.mark.parametrize(
    ("day", "rule", "expected"),
    [
        # The rule describes the day that the user looks at, so the series starts on such a day.
        ("2026-03-11", {"every": "week", "weekdays": ["mon", "fri"]}, "2026-03-06"),
        ("2026-03-11", {"every": "month"}, "2026-03-11"),
        ("2026-03-11", {"every": "month", "week_of_month": 2}, "2026-03-11"),
        ("2026-03-11", {"every": "day"}, "2026-03-04"),
        ("2026-03-11", None, "2026-03-11"),
    ],
)
def test_a_new_rule_for_all(client: TestClient, day: str, rule: Any, expected: str) -> None:
    event = change(client, weekly(client), day, "all", repeat=rule)["event"]

    assert event["start"]["at"][:10] == expected
    assert event["start"]["at"][11:16] == "15:00"


def test_moving_the_last_friday_keeps_a_rule_that_fits(client: TestClient) -> None:
    rule = {"every": "month", "week_of_month": -1}
    event = create(client, "Report", "2026-01-30", "2026-01-30", repeat=rule)["event"]
    # A day later is 31 January, the fifth and last Saturday.
    dragged = {"start": "2026-01-31", "end": "2026-01-31"}
    event = change(client, event, "2026-01-30", "all", **dragged)["event"]
    assert (event["start"], event["repeat"]["week_of_month"]) == ("2026-01-31", -1)
    dragged = {"start": "2026-01-13", "end": "2026-01-13"}
    event = change(client, event, "2026-01-31", "all", **dragged)["event"]
    assert (event["start"], event["repeat"]["week_of_month"]) == ("2026-01-13", 2)


def test_any_change_can_be_taken_back(client: TestClient) -> None:
    event = weekly(client)
    before = shown(client)

    for scope, action in [("this", "delete"), ("all", "change"), ("following", "change")]:
        moved = {"start": at("2026-03-19 09:00"), "end": at("2026-03-19 10:00")}
        changes = moved if action == "change" else {}
        outcome = change(client, event, "2026-03-18", scope, action, **changes)
        assert shown(client) != before
        saved = outcome["event"]
        response = client.post(
            f"/api/v1/records/{event['id']}/versions/{saved['version'] - 1}/restore",
            json={"save_id": str(uuid4()), "base_version": saved["version"]},
        )
        assert response.status_code == 200, response.text
        if outcome["new_event"]:
            client.delete(f"/api/v1/records/{outcome['new_event']['id']}")
        assert shown(client) == before
        event = response.json()["record"]


def test_deleting_the_following_or_all(client: TestClient) -> None:
    event = weekly(client)
    event = change(client, event, "2026-03-18", "following", "delete")["event"]
    assert shown(client) == ["03-04 15:00 Helio weekly", "03-11 15:00 Helio weekly"]

    for _ in range(2):  # A retry is fine.
        assert change(client, event, "2026-03-04", "following", "delete")["event"] is None
    assert shown(client) == []
    [item] = client.get("/api/v1/trash").json()["items"]
    assert item["record"]["title"] == "Helio weekly"
    client.post(f"/api/v1/records/{event['id']}/restore")
    assert len(shown(client)) == 2


def test_changes_from_an_old_copy_are_combined_or_refused(client: TestClient) -> None:
    old = weekly(client)
    moved = {"start": at("2026-03-11 16:00"), "end": at("2026-03-11 17:00")}
    change(client, old, "2026-03-11", "this", **moved)

    # Another week, from the same old copy: both exceptions are kept.
    event = change(client, old, "2026-03-18", "this", "delete")["event"]
    assert [exception["day"] for exception in event["exceptions"]] == ["2026-03-11", "2026-03-18"]

    # The same week: the user has to decide.
    response = send(client, old, "2026-03-11", "this", title="Mine")
    assert response.status_code == 409
    assert response.json()["error"]["conflict"]["fields"] == ["exceptions"]

    # Someone moved the whole series to Thursday, so there is no Wednesday any more.
    dragged = {"start": at("2026-03-05 15:00"), "end": at("2026-03-05 16:00")}
    change(client, event, "2026-03-04", "all", **dragged)
    for scope in ("this", "following"):
        assert send(client, old, "2026-03-25", scope, title="Mine").status_code == 409
    assert len(shown(client)) == 4


def test_a_split_keeps_what_someone_else_changed(client: TestClient) -> None:
    old = weekly(client)
    change(client, old, "2026-03-04", "all", location="Room 4B")

    outcome = change(client, old, "2026-03-18", "following", title="New name")

    new = outcome["new_event"]
    assert (new["title"], new["location"]) == ("New name", "Room 4B")
    assert (outcome["event"]["title"], outcome["event"]["location"]) == ("Helio weekly", "Room 4B")


def test_a_clash_after_a_change_is_named_but_not_with_itself(client: TestClient) -> None:
    create(client, "Beacon review", at("2026-05-04 15:30"), at("2026-05-04 16:30"))
    event = weekly(client)
    quarter_past = {"start": at("2026-03-11 15:15"), "end": at("2026-03-11 16:15")}
    for scope in ("this", "following", "all"):
        assert (
            change(client, event, "2026-03-11", scope, preview=True, **quarter_past)["clashes"]
            == []
        )

    far = {"start": at("2026-05-04 15:00"), "end": at("2026-05-04 16:00")}
    [clash] = change(client, event, "2026-03-11", "this", **far)["clashes"]
    assert (clash["day"], clash["title"]) == ("2026-03-11", "Beacon review")


def test_the_viewer_learns_when_a_clock_change_moves_a_meeting(client: TestClient) -> None:
    event = create(
        client,
        "Helio",
        at("2026-03-04 10:30", ZURICH),
        at("2026-03-04 11:30", ZURICH),
        repeat={"every": "week"},
    )["event"]
    address = f"{CALENDAR}/{event['id']}"

    shift = client.get(address, params={"day": "2026-03-04", "zone": INDIA}).json()["shift"]
    assert shift == {
        "day": "2026-04-01",
        "start": "2026-04-01T14:00:00+05:30",
        "zones": [ZURICH],
    }
    own = client.get(address, params={"day": "2026-03-04", "zone": ZURICH}).json()
    assert (own["shift"], own["event"]) == (None, event)


@pytest.mark.parametrize(
    ("day", "scope", "action", "changes", "status"),
    [
        ("2026-03-12", "this", "change", {"title": "Not a Wednesday"}, 400),
        ("2026-03-11", "this", "change", {"repeat": None}, 422),
        ("2026-03-11", "this", "change", {"end": at("2026-03-11 14:00")}, 400),
        ("2026-03-11", "all", "change", {"title": " "}, 422),
        ("2026-03-11", "all", "change", {"exceptions": []}, 422),
        ("2026-03-11", "all", "change", {"reason": "Travel"}, 422),
        ("2026-03-11", "all", "change", {"repeat": {"every": "hour"}}, 422),
        ("2026-03-11", "all", "undo", {}, 400),
    ],
)
def test_impossible_change_saves_nothing(
    client: TestClient, day: str, scope: str, action: str, changes: Any, status: int
) -> None:
    event = weekly(client)
    response = send(client, event, day, scope, action, **changes)

    assert response.status_code == status, response.text
    params = {"day": "2026-03-04", "zone": INDIA}
    assert client.get(f"{CALENDAR}/{event['id']}", params=params).json()["event"] == event


def test_wrong_requests_are_refused(client: TestClient) -> None:
    for first, last in (("2026-03-02", "2026-03-01"), ("2026-01-01", "2026-12-31")):
        params = {"first": first, "last": last, "zone": INDIA}
        assert client.get(CALENDAR, params=params).status_code == 422
    lost = [{"day": "2026-03-03", "skipped": True}]
    event = {"title": "Lost", "start": "2026-03-02", "end": "2026-03-02", "exceptions": lost}
    body = {"save_id": str(uuid4()), "event": event}
    assert client.post(CALENDAR, json=body).status_code == 422
    note = {"save_id": str(uuid4()), "record": {"kind": "note", "title": "Not an event"}}
    note_id = client.post("/api/v1/records", json=note).json()["record"]["id"]
    params = {"day": "2026-03-04", "zone": INDIA}
    assert client.get(f"{CALENDAR}/{note_id}", params=params).status_code == 404
    task = {"id": note_id, "version": 1}
    assert send(client, task, "2026-03-04", "all", title="x").status_code == 404


def test_a_long_event_that_began_earlier_is_found(client: TestClient) -> None:
    create(client, "Sabbatical", "2026-01-01", "2026-06-30")
    create(client, "Marathon call", at("2026-02-01 10:00"), at("2026-03-10 10:00"))
    create(client, "Over", at("2026-02-01 10:00"), at("2026-02-02 10:00"))
    titles = [item["title"] for item in read(client, "2026-03-03", "2026-03-03")["items"]]
    assert titles == ["Sabbatical", "Marathon call"]
