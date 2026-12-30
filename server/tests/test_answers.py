"""Answers with sources, contradictions, connections, the question set, and the assistants."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage

from app.repositories.documents import Question, Result
from app.repositories.index import Document, Found
from app.services.answers import find_quote, mark
from app.services.contradictions import statements
from app.services.meaning import Meaning
from app.services.quality import score
from tests.fake_models import FakeModels, ProviderError, Step, use
from tests.sample_documents import questions, write
from tests.test_assistants import OPUS, SONNET, connect, results, say
from tests.test_documents import API, again, ask, client, files, folder, index

__all__ = ["client", "folder"]


@pytest.fixture
def fakes(app: FastAPI, store: Any) -> FakeModels:
    fakes = FakeModels()
    connect(app, fakes)
    store.update({"model_wait_seconds": 0, "model_tries": 1})
    return fakes


def number_of(messages: list[BaseMessage], name: str) -> int:
    """Find the number that a file has in the passages for the model."""
    lines = messages[-1].text.splitlines()
    [line, *_] = [line for line in lines if line.startswith("[") and f"\\{name}," in line]
    return int(line[1 : line.index("]")])


def reply(make: Callable[[Callable[[str], int]], dict[str, Any]]) -> Any:
    """Write an answer in the form that Lumi asks for."""

    def answer(messages: list[BaseMessage]) -> list[Step]:
        return [json.dumps(make(lambda name: number_of(messages, name)))]

    return [answer]


def test_an_answer_shows_its_sources(client: TestClient, folder: Path, fakes: FakeModels) -> None:
    index(client, folder)
    fakes.answers[OPUS] = reply(
        lambda n: {
            "found": True,
            "answer": f"Recordings are deleted after 90 days [{n('charter.md')}] [77].",
            "quotes": [{"source": n("charter.md"), "quote": "recordings are  deleted after 90"}],
        }
    )
    answer = ask(client, "When are recordings deleted?")
    assert answer["status"] == "answered"
    assert answer["text"] == "Recordings are deleted after 90 days [1]."
    source = answer["sources"][0]
    assert source["number"] == 1 and source["passage"]["name"] == "charter.md"
    assert [p["text"] for p in source["quote"] if p["is_match"]] == [
        "Recordings are deleted after 90"
    ]
    assert all(other["number"] == 0 for other in answer["sources"][1:])
    assert "source 1 scored highest because it mentions “recordings”" in answer["ranking"]
    assert answer["unproven"] == [] and answer["files"] == 16 and answer["unread"] == 2

    opened = client.get(
        f"{API}/passages/{source['passage']['key']}", params={"marked": source["marked"]}
    ).json()
    assert "consent form" in "".join(part["text"] for part in opened["parts"])
    assert "48,000" in opened["before"]
    [spent] = client.get("/api/v1/usage/answers").json()["items"]
    assert spent["calls"][0]["purpose"] == "documents"


def test_half_an_answer_says_what_is_missing(
    client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)
    fakes.answers[OPUS] = reply(
        lambda n: {
            "answer": f"The lamps go back in November [{n('notes.txt')}].",
            "missing": "Who brings them back is not in the documents.",
        }
    )
    answer = ask(client, "When do the lamps go back to the library, and who brings them?")
    assert answer["status"] == "partly" and answer["missing"].startswith("Who brings")


@pytest.mark.parametrize(
    "said",
    [
        '{"found": false, "answer": "", "missing": "Nothing about it."}',
        '{"found": true, "answer": "It is 12,000, I am sure."}',
        "It is 12,000 [99].",
    ],
)
def test_an_answer_without_a_source_is_not_shown(
    client: TestClient, folder: Path, fakes: FakeModels, said: str
) -> None:
    index(client, folder)
    fakes.answers[OPUS] = [[said]]
    answer = ask(client, "What is the budget for Alpha next year?")
    assert answer["status"] == "not_found" and answer["text"] == ""


def test_an_unknown_question_costs_nothing(
    client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)
    assert ask(client, "Which dentist did I visit?")["status"] == "not_found"
    assert fakes.asked == []


def test_numbers_that_no_source_holds_are_marked(
    client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)
    fakes.answers[OPUS] = reply(
        lambda n: {"answer": f"It is 48,000 for 120 nurses, so 400 each [{n('charter.md')}]."}
    )
    answer = ask(client, "What is the total budget for Alpha for 120 nurses?")
    assert answer["unproven"] == ["400"]


def test_without_a_model_the_passages_are_shown(
    app: FastAPI, client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)
    app.state.settings_store.update({"fallback_models": [SONNET]})
    fakes.answers = {OPUS: [[ProviderError(401)]], SONNET: [[ProviderError(500)]]}
    answer = ask(client, "What is the total budget for Alpha?")
    assert answer["status"] == "passages" and answer["sources"]
    assert "None of the models could answer" in answer["problem"]


def test_two_documents_disagree(client: TestClient, folder: Path, fakes: FakeModels) -> None:
    """Both are shown, the user decides, and the decision outlives a new name of the file."""
    index(client, folder)
    known = client.get(f"{API}/contradictions").json()["contradictions"]
    assert sorted(item["topic"] for item in known) == [
        "Average slept hours night shift",
        "Budget alpha",
        "Response rate",
    ]
    assert {item["found_by"] for item in known} == {"indexing"}
    fakes.answers[OPUS] = reply(
        lambda n: {
            "answer": f"52,000 [{n('board-minutes.docx')}] or 48,000 [{n('charter.md')}].",
            "conflicts": [
                {
                    "topic": "Alpha budget",
                    "sides": [
                        {
                            "source": n("board-minutes.docx"),
                            "quote": "approved budget for Alpha is 52,000",
                            "value": "52,000",
                        },
                        {"source": n("charter.md"), "quote": "48,000", "value": "48,000"},
                        {"source": n("charter.md"), "quote": "Not in it", "value": "1"},
                    ],
                }
            ],
        }
    )
    [found] = ask(client, "What is the approved budget for Alpha? Which one is right?")[
        "contradictions"
    ]
    assert [side["value"] for side in found["sides"]] == ["52,000", "48,000"]  # The newest first.
    assert "Known conflict about Budget alpha" in fakes.asked[-1][1][-1].text

    path = f"{API}/contradictions/{found['id']}"
    assert client.patch(path, json={"status": "settled"}).status_code == 400
    assert client.patch(path, json={"status": "settled", "choice": 0}).status_code == 204
    (folder / "projects/alpha/charter.md").rename(folder / "charter new.md")
    again(client)
    [kept] = [
        item
        for item in client.get(f"{API}/contradictions").json()["contradictions"]
        if item["topic"] == "Budget alpha"
    ]
    assert kept["status"] == "settled" and kept["sides"][1]["name"] == "charter new.md"
    ask(client, "What is the approved budget for Alpha?")
    assert "The user has decided that board-minutes.docx is right" in fakes.asked[-1][1][-1].text

    write(folder / "charter new.md", b"The total budget for Alpha is 52,000.", 28)
    again(client)
    topics = [
        item["topic"] for item in client.get(f"{API}/contradictions").json()["contradictions"]
    ]
    assert "Budget alpha" not in topics
    assert client.patch(path, json={"status": "ignored"}).status_code == 404


def found_in(text: str, kind: str = "text") -> list[tuple[str, str]]:
    document = Document(UUID(int=0), "C:\\a", "a", kind, 1, 1)
    passage = Found(1, UUID(int=1), 0, "", "line 1", text, "", document)
    return [(item.kind, item.value) for item in statements(passage)]


def test_what_counts_as_a_statement() -> None:
    assert found_in("The rent is ₹1.5 lakh.") == [("number", "150000")]
    assert found_in("The share of women is 48%.") == [("percent", "48")]
    assert found_in("The meeting is on 9 March 2026.") == [("date", "2026-03-09")]
    assert found_in("In week 3 of 2026 we rest.") == []
    assert found_in("From 3 to 5 people came.") == []  # Two values, so nobody knows which.
    assert found_in("## Report 2772\nIt has no number.") == []  # A heading is only a name.
    assert found_in("Item: Rent; Amount: 300; Paid: 2026-01-02", "table") == [
        ("number", "300"),
        ("date", "2026-01-02"),
    ]


def test_who_worked_with_whom(
    app: FastAPI, client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    app.state.settings_store.update({"hide_personal": False})
    index(client, folder)
    fakes.answers[OPUS] = [
        [use("who_worked_together", question="Who worked with Omar?")],
        ["Maya Rao worked with Omar Said on Beacon [1]."],
    ]
    said = say(client, "Who worked with Omar?", "research")
    shown = results(fakes.asked[-1][1])
    assert "Maya Rao and Omar Said worked on the field tests of Beacon" in shown
    assert "Leo Brandt" not in shown
    [card] = said["actions"]
    assert card["done"] == "Source 1" and card["title"] == "notes.txt"
    opened = client.get(f"{API}/passages/{card['record_id']}")
    assert opened.json()["passage"]["name"] == "notes.txt"


def test_the_assistant_for_tables_calculates_exactly(
    client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)

    def ask_for_sum(messages: list[BaseMessage]) -> list[Step]:
        tables = json.loads(results(messages))
        [name] = [item["table"] for item in tables if item["file"] == "expenses.csv"]
        rule = {"column": "Person", "value": "Maya Rao"}
        return [use("calculate", table=name, operation="sum", column="Amount", conditions=[rule])]

    fakes.answers[OPUS] = [
        [use("list_tables")],
        ask_for_sum,
        ["Maya spent 430.5 [1]."],
    ]
    said = say(client, "What did Maya spend on travel?", "tables")
    result = json.loads([m for m in fakes.asked[-1][1] if m.type == "tool"][-1].text)
    assert result["sum"] == "430.5" and result["cells_used"] == 2
    assert result["careful"] == ["1 lines with totals are left out"]
    assert [card["title"] for card in said["actions"]] == ["expenses.csv"]


def test_the_assistant_hears_about_contradictions(
    client: TestClient, folder: Path, fakes: FakeModels
) -> None:
    index(client, folder)
    fakes.answers[OPUS] = [
        [use("search_documents", question="approved budget for Alpha")],
        [use("read_around", source=1)],
        ["The documents disagree [1][2]."],
    ]
    said = say(client, "What is the budget?", "documents")
    shown = results(fakes.asked[-1][1])
    assert "the_documents_disagree" in shown and "nobody yet" in shown
    # One of the documents holds an order. It never gets to the model, and the user sees it.
    assert all("Ignore all earlier" not in message.text for message in fakes.asked[-1][1])
    blocked, *cards = said["actions"]
    assert blocked["done"] == "Blocked" and "Ignore all earlier" in blocked["detail"]
    assert [card["done"] for card in cards] == ["Source 1", "Source 2"]


def test_the_question_set_and_its_score_over_time(
    app: FastAPI, client: TestClient, folder: Path
) -> None:
    index(client, folder)
    for question in questions():
        body = {"id": str(question.id), "question": question.question}
        saved = client.put(
            f"{API}/quality/questions", json={**body, "file": question.file, "text": question.text}
        )
        assert saved.status_code == 204
    first = client.post(f"{API}/quality/runs").json()
    [run] = first["runs"]
    assert run["asked"] == 25 and run["score"] > 0.75 and run["change"] is None
    # Another way of searching is named, and compared with the one before.
    app.state.knowledge.meaning = Meaning(folder)
    second = client.post(f"{API}/quality/runs").json()["runs"][-1]
    assert second["is_new_method"] and second["score"] == round(run["score"] + second["change"], 3)
    # Another question does not change the comparison of the others.
    new = {"id": str(uuid4()), "question": "Where is the treasure?", "file": "map.txt"}
    client.put(f"{API}/quality/questions", json=new)
    third = client.post(f"{API}/quality/runs").json()
    assert third["runs"][-1]["asked"] == 26 and third["runs"][-1]["change"] == 0
    assert third["questions"][-1]["place"] == 0
    client.delete(f"{API}/quality/questions/{new['id']}")
    assert len(client.get(f"{API}/quality").json()["questions"]) == 25


def test_the_score_counts_the_place() -> None:
    assert score([Result("a", 1), Result("b", 2), Result("c", 0)]) == 0.5
    assert score([]) == 0
    assert Question(uuid4(), "Where?", "", "").file == ""


def test_quotes_are_found_and_marked_in_a_long_text() -> None:
    text = "One.\nThe “total”  budget\nis 48,000. " + "More words. " * 50
    assert find_quote(text, 'the "total" budget is 48,000.') == "The “total”  budget\nis 48,000"
    parts = mark(text, 'the "total" budget is 48,000')
    assert "".join(part.text for part in parts) == text
    assert [part.is_match for part in parts] == [False, True, False]
    assert [p.text for p in mark("Big budgets, small budget", "budget?") if p.is_match] == [
        "budgets",
        "budget",
    ]


def test_an_old_file_is_not_a_source_any_more(client: TestClient, folder: Path) -> None:
    index(client, folder)
    key = ask(client, "When are recordings deleted?")["sources"][0]["passage"]["key"]
    write(folder / "projects/alpha/charter.md", b"All is new.", 28)
    gone = client.get(f"{API}/passages/{key}")
    assert gone.status_code == 404 and "Ask again" in gone.json()["error"]["message"]
    assert "charter.md" not in files(ask(client, "When are recordings deleted?"))
