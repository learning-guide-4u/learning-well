"""The gateway: retries, fallbacks, costs, checks, and keys that stay secret."""

import asyncio
import json
import os
from collections.abc import Callable, Coroutine, Iterator, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from app.core.database import DATABASE_NAME, Database, upgrade_database
from app.core.logs import FileFormatter
from app.core.observability import FOLDER_NAME, recorder
from app.core.providers import KEY_NAMES, KeyRing, Model, Price, Provider, dollars
from app.core.redaction import Redactor
from app.core.settings import SettingsStore
from app.repositories.records import NotFoundError
from app.repositories.usage import ModelCall, UsageStore
from app.schemas.models import TotalItem
from app.services.gateway import (
    AllFailedError,
    Call,
    Gateway,
    GatewayError,
    News,
    as_dollars,
    explain,
    make_model,
)
from tests.conftest import LocalClient, sign_in
from tests.fake_models import FakeModels, ProviderError, fake_provider, use, used

KEY = "sk-ant-FAKE-key-for-tests-only"
OPENAI = "sk-FAKE-openai-key-for-tests"
OPUS, SONNET = "anthropic/claude-opus-5-6", "anthropic/claude-sonnet-5-6"
HAIKU, SOL = "anthropic/claude-haiku-5-5", "openai/gpt-6.2-sol"
ASK = [HumanMessage("What is new?")]


@tool
def add_task(title: str) -> str:
    """Add a task."""
    return title


@pytest.fixture
def fakes() -> FakeModels:
    return FakeModels()


@pytest.fixture
def settings(tmp_path: Path) -> SettingsStore:
    (tmp_path / "data").mkdir()
    store = SettingsStore(tmp_path, {})
    store.update({"model_wait_seconds": 0})
    return store


def run[T](
    settings: SettingsStore,
    fakes: FakeModels,
    work: Callable[[Gateway], Coroutine[Any, Any, T]],
    environment: Mapping[str, str] | None = None,
) -> T:
    """Do some work with a gateway that has two keys and only stand-ins for models."""
    keys = {"ANTHROPIC_API_KEY": KEY, "OPENAI_API_KEY": OPENAI}

    async def begin() -> T:
        folder = settings.current.data_folder
        upgrade_database(folder)
        database = Database(folder)
        ring = KeyRing(keys if environment is None else environment)
        try:
            return await work(Gateway(settings, ring, UsageStore(database), fakes.make))
        finally:
            await database.close()

    return asyncio.run(begin())


async def ask(gateway: Gateway, **more: Any) -> tuple[str, list[ModelCall]]:
    reply_id = uuid7()
    answer = await gateway.ask(Call("reply", reply_id), ASK, **more)
    await gateway.saved()
    return answer.text, (await gateway.usage.for_replies([reply_id]))[reply_id]


# Trying again, and other models


def test_a_short_problem_is_tried_again_with_the_same_model(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    fakes.answers[OPUS] = [[ProviderError(529)], ["Better ", "now.", used(1000, 50)]]
    text, calls = run(settings, fakes, ask)

    assert text == "Better now."
    assert fakes.names == [OPUS, OPUS]
    assert [(call.result, call.cost) for call in calls] == [
        ("provider_error", 0),
        ("ok", 1000 * 4_000_000 + 50 * 20_000_000),
    ]


def test_another_provider_takes_over_when_the_tries_are_used_up(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    fakes.answers[OPUS] = [[ProviderError(500)]]
    news: list[News] = []
    text, calls = run(settings, fakes, lambda gateway: ask(gateway, tell=news.append))

    assert text == "Hello."
    # Of the other models, one of another provider comes first.
    assert fakes.names == [OPUS, OPUS, SOL]
    assert len({call.request_id for call in calls}) == 1
    notes = [item.note for item in news if item.note]
    assert "tries it again" in notes[0] and "asks gpt-6.2-sol instead" in notes[1]


@pytest.mark.parametrize("status", [401, 402, 404, 400, 413])
def test_a_problem_that_stays_is_not_tried_again(
    settings: SettingsStore, fakes: FakeModels, status: int
) -> None:
    fakes.answers[OPUS] = [[ProviderError(status)]]
    run(settings, fakes, ask)
    assert fakes.names == [OPUS, SOL]


def test_a_silent_model_is_given_up(settings: SettingsStore, fakes: FakeModels) -> None:
    settings.update({"model_tries": 1})
    settings._current = settings.current.model_copy(update={"model_timeout_seconds": 0.05})
    fakes.answers[OPUS] = [["One mo", 5.0, "ment"]]
    _, calls = run(settings, fakes, ask)
    assert [call.result for call in calls] == ["timeout", "ok"]
    assert "0.05 seconds" in calls[0].detail


def test_words_of_a_model_that_fails_halfway_are_taken_back(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    settings.update({"model_tries": 1})
    fakes.answers[OPUS] = [["The meeting ", "is on", ConnectionResetError()]]
    news: list[News] = []
    text, calls = run(settings, fakes, lambda gateway: ask(gateway, tell=news.append))

    shown = ""
    for item in news:
        shown = shown[: len(shown) - item.back] + item.text
    assert shown == text == "Hello."
    # The provider charges for these words but did not say how many, so it is an estimate.
    assert calls[0].is_estimate and calls[0].cost > 0


def test_the_settings_decide_about_tries_order_and_failures(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    settings.update({"model_tries": 3, "default_model": HAIKU, "fallback_models": [SONNET, OPUS]})
    fakes.answers = {HAIKU: [[ProviderError(500)]], SONNET: [[ProviderError(401)]]}
    run(settings, fakes, ask)
    assert fakes.names == [HAIKU, HAIKU, HAIKU, SONNET, OPUS]

    fakes.asked.clear()
    settings.update({"fallback_on": ["timeout"]})
    with pytest.raises(AllFailedError):
        run(settings, fakes, ask)
    assert set(fakes.names) == {HAIKU}


def test_the_wait_doubles_and_follows_the_provider(
    settings: SettingsStore, fakes: FakeModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []

    async def note(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", note)
    settings.update({"model_wait_seconds": 1, "model_tries": 4})
    limited = ProviderError(429, wait="7")
    fakes.answers[OPUS] = [[ProviderError(500)], [ProviderError(500)], [limited], ["Yes."]]
    run(settings, fakes, ask)
    assert waits == [1, 2, 7]

    # If the provider asks for too much patience, another model is quicker.
    waits.clear()
    fakes.asked.clear()
    fakes.answers[OPUS] = [[ProviderError(429, wait="600")]]
    run(settings, fakes, ask)
    assert waits == [] and fakes.names == [OPUS, SOL]


def test_a_model_that_failed_is_asked_last_for_a_while(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    fakes.answers[OPUS] = [[ProviderError(500)]]

    async def twice(gateway: Gateway) -> None:
        await ask(gateway)
        await ask(gateway)

    run(settings, fakes, twice)
    assert fakes.names == [OPUS, OPUS, SOL, SOL]


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        ([], "bad_answer"),
        (["  ", used(10, 1)], "bad_answer"),
        ([ValueError("not JSON")], "bad_answer"),
        ([used(10, 5, end="refusal")], "refused"),
        ([use("add_task", title="Half"), used(10, 5, end="max_tokens")], "bad_answer"),
    ],
)
def test_an_odd_answer_counts_as_a_failure(
    settings: SettingsStore, fakes: FakeModels, answer: list[Any], result: str
) -> None:
    fakes.answers[OPUS] = [answer]
    _, calls = run(settings, fakes, ask)
    assert calls[0].result == result and calls[-1].model == SOL


def test_when_everything_fails_the_error_says_what_was_tried(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    settings.update({"default_model": OPUS, "fallback_models": [SONNET, SOL]})
    fakes.answers = {
        OPUS: [[TimeoutError()]],
        SONNET: [[ProviderError(429)]],
        SOL: [[OSError()]],
    }
    with pytest.raises(AllFailedError) as caught:
        run(settings, fakes, ask)

    said = str(caught.value)
    assert said.startswith("None of the models could answer. claude-opus-5-6: no answer in 60 sec")
    assert "(2 tries). claude-sonnet-5-6: too many requests (2 tries). gpt-6.2-sol: no" in said
    assert said.endswith("Nothing was charged.") and "SECRET" not in said
    assert [item.reason for item in caught.value.tries] == [
        *["timeout"] * 2,
        *["rate_limit"] * 2,
        *["network"] * 2,
    ]


def test_without_a_key_the_error_names_the_file(settings: SettingsStore, fakes: FakeModels) -> None:
    with pytest.raises(GatewayError, match="No provider has a key"):
        run(settings, fakes, ask, {})
    settings.update({"default_model": OPUS})
    with pytest.raises(GatewayError, match="Add a key of Anthropic to the .env file"):
        run(settings, fakes, ask, {})


def test_the_next_model_does_not_get_private_parts_of_another_one(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    thought = {"type": "thinking", "thinking": "", "signature": "only for Opus"}
    before = AIMessage(
        [thought, {"type": "text", "text": "I look."}], additional_kwargs={"lumi_model": OPUS}
    )

    async def work(gateway: Gateway) -> None:
        for name in (OPUS, SOL):
            await gateway.ask(Call("reply"), [*ASK, before], only=name)
        await gateway.saved()

    run(settings, fakes, work)
    assert "only for Opus" in str(fakes.asked[0][1])
    assert "only for Opus" not in str(fakes.asked[1][1]) and "I look." in str(fakes.asked[1][1])


# What it costs


def test_costs_are_exact(settings: SettingsStore, fakes: FakeModels) -> None:
    assert as_dollars(dollars(4, 20, 0.2).cost(1000, 100, 400)) == Decimal("0.00448")
    assert as_dollars(0) == Decimal("0.00") and str(as_dollars(10**11)) == "0.10"
    tiered = Price(100_000, 500_000, 10_000, (100_000, dollars(0.5, 2.5)))
    assert as_dollars(tiered.cost(100_000, 0)) == Decimal("0.01")
    assert as_dollars(tiered.cost(100_001, 0)) == Decimal("0.0500005")

    # 0.1 + 0.2 is not 0.3 in normal computer numbers. Whole numbers do not have this problem.
    settings.update({"default_model": HAIKU})
    fakes.answers[HAIKU] = [["Yes.", used(7, 3)]]

    async def work(gateway: Gateway) -> tuple[int, int]:
        for _ in range(30):
            await ask(gateway)
        await gateway.usage.save_model(Model(HAIKU, dollars(9, 9), 1000))
        total = await gateway.usage.total(None, None, "UTC")
        groups = await gateway.usage.groups(date(2026, 1, 1), "UTC", "model")
        return total.cost, sum(group.cost for group in groups)

    # A new price does not change what was paid before.
    expected = 30 * (7 * 100_000 + 3 * 500_000)
    assert run(settings, fakes, work) == (expected, expected)


def test_a_stopped_answer_is_written_down_too(settings: SettingsStore, fakes: FakeModels) -> None:
    fakes.answers[OPUS] = [["A long answer that the user stops. ", 30.0]]

    async def work(gateway: Gateway) -> list[ModelCall]:
        reply_id = uuid7()
        heard = asyncio.Event()
        asking = asyncio.create_task(
            gateway.ask(Call("reply", reply_id), ASK, tell=lambda _: heard.set())
        )
        await heard.wait()
        asking.cancel()
        await asyncio.wait([asking])
        await gateway.saved()
        return (await gateway.usage.for_replies([reply_id]))[reply_id]

    [call] = run(settings, fakes, work)
    assert call.result == "stopped" and call.is_estimate and call.output_tokens == 8


def test_old_texts_go_and_the_costs_stay(settings: SettingsStore, fakes: FakeModels) -> None:
    async def work(gateway: Gateway) -> None:
        _, [call] = await ask(gateway)
        text = await gateway.usage.text(call.id)
        assert text["sent"] == [{"from": "human", "text": "What is new?"}]
        assert text["received"]["text"] == "Hello."
        later = datetime.now(UTC) + timedelta(days=1)
        assert await gateway.usage.remove_old_texts(later) == 1
        with pytest.raises(NotFoundError):
            await gateway.usage.text(call.id)
        assert (await gateway.usage.total(None, None, "UTC")).cost == call.cost > 0

    run(settings, fakes, work)


# Keys


def test_a_new_key_is_noticed_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in KEY_NAMES:
        monkeypatch.delenv(name, raising=False)
    keys = KeyRing({}, tmp_path)
    heard: list[Mapping[str, str]] = []
    keys.listeners.append(heard.append)
    assert not keys.refresh() and keys.ready() == []
    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\nMISTRAL_API_KEY=\n", encoding="utf-8")
    assert keys.refresh() and not keys.refresh()
    assert [provider.id for provider in keys.ready()] == ["google"]
    assert heard[0]["GEMINI_API_KEY"] == "abc" and "abc" not in repr(keys)


@pytest.mark.parametrize(
    ("key", "more", "provider"),
    [
        ("sk-ant-api03-FAKE", "", "anthropic"),
        ("sk-proj-FAKE", "", "openai"),
        # In parts, so that no tool takes this invented key for a real one.
        ("sk-abc" + "T3BlbkFJ" + "abc", "", "openai"),
        ("AIzaFAKE", "", "google"),
        ("  AQ.FAKE ", "", "google"),
        ("gsk_FAKE", "", "groq"),
        ("xai-FAKE", "", "xai"),
        ("sk-or-v1-FAKE", "", "openrouter"),
        ("tgp_v1_FAKE", "", "together"),
        ("0123456789abcdef", "Mistral", "mistral"),
        ("sk-0123456789abcdef", "deepseek", "deepseek"),
        # Several companies use these forms, so Lumi asks instead of guessing.
        ("sk-0123456789abcdef", "", None),
        ("0123456789abcdef", "", None),
        ("0123456789abcdef", "nobody", None),
    ],
)
def test_one_line_takes_the_key_of_any_provider(key: str, more: str, provider: str | None) -> None:
    keys = KeyRing({"LLM_API_KEY": key, "LLM_PROVIDER": more})
    ready = {found.id: keys.key(found) for found in keys.ready()}
    assert ready == ({provider: key.strip()} if provider else {})
    assert bool(keys.problem()) == (provider is None) and key.strip() not in keys.problem()


def test_another_key_in_the_same_line_is_used_at_once(
    settings: SettingsStore, fakes: FakeModels
) -> None:
    async def work(gateway: Gateway) -> list[str]:
        used_models = []
        for key in ("AIzaFAKE", KEY, "sk-proj-FAKE", "tgp_v1_FAKE"):
            gateway.keys._environment = {"LLM_API_KEY": key, "GROQ_API_KEY": "gsk_FAKE"}
            used_models.append((await gateway.order())[0].id)
        gateway.keys._environment = {"LLM_API_KEY": "tgp_v1_FAKE"}
        assert "no model of Together AI" in await gateway.key_problem()
        # Also if the user has chosen models of the provider before.
        settings.update({"default_model": OPUS, "fallback_models": [SONNET]})
        gateway.keys._environment = {"LLM_API_KEY": "AIzaFAKE"}
        assert await gateway.is_ready() and await gateway.key_problem() == ""
        return used_models

    first = run(settings, fakes, work)
    assert [name.partition("/")[0] for name in first] == ["google", "anthropic", "openai", "groq"]


@pytest.mark.parametrize(
    ("url", "is_fine"),
    [
        ("https://llm.example.com/v1", True),
        ("http://127.0.0.1:11434/v1", True),
        ("http://llm.example.com/v1", False),
        ("llm.example.com", False),
    ],
)
def test_an_own_provider_needs_a_safe_address(url: str, is_fine: bool) -> None:
    keys = KeyRing({"CUSTOM_LLM_URL": url, "CUSTOM_LLM_API_KEY": "k", "CUSTOM_LLM_NAME": "Office"})
    assert [(p.id, p.name) for p in keys.ready()] == ([("custom", "Office")] if is_fine else [])


def test_a_key_with_an_address_of_its_own(settings: SettingsStore, fakes: FakeModels) -> None:
    lines = {
        "LLM_API_KEY": "sk-ant-FAKE",  # Also with this form, it must only go to the address.
        "LLM_BASE_URL": "https://llm.example.com/v1/",
        "LLM_MODEL": "@anthropic/claude-opus-5-6, @anthropic/new-model",
    }
    keys = KeyRing(lines)
    [provider] = keys.ready()
    assert (provider.id, provider.url) == ("custom", "https://llm.example.com/v1")
    assert keys.key(provider) == "sk-ant-FAKE" and keys.problem() == ""

    async def work(gateway: Gateway) -> None:
        first, second = (await gateway.order())[:2]
        assert first.id == "custom/@anthropic/claude-opus-5-6" and first.price.input == 4_000_000
        assert second.name == "@anthropic/new-model" and second.price.input == 0
        assert await gateway.is_ready() and await gateway.key_problem() == ""
        # What the user corrects on the Models screen counts more.
        await gateway.usage.save_model(replace(second, price=dollars(1, 2)))
        assert (await gateway.order())[1].price == dollars(1, 2)

    run(settings, fakes, work, lines)
    wrong = KeyRing(lines | {"LLM_BASE_URL": "http://llm.example.com/v1"})
    assert wrong.ready() == [] and "https://" in wrong.problem()


def test_an_address_that_cannot_be_reached(settings: SettingsStore, fakes: FakeModels) -> None:
    lines = {"LLM_API_KEY": "FAKE", "LLM_BASE_URL": "http://127.0.0.1:9/v1", "LLM_MODEL": "a"}

    async def work(gateway: Gateway) -> str:
        gateway.maker = make_model
        return await gateway.test((await gateway.order())[0])

    assert "VPN" in run(settings, fakes, work, lines)


def test_langchain_reports_to_nobody() -> None:
    from langsmith.utils import tracing_is_enabled

    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert tracing_is_enabled() is False


# The real LangChain classes, with a small provider on this computer


def events(*items: dict[str, Any], named: bool = False) -> str:
    lines = [
        (f"event: {item['type']}\n" if named else "") + f"data: {json.dumps(item)}\n\n"
        for item in items
    ]
    return "".join(lines) + ("" if named else "data: [DONE]\n\n")


CLAUDE_SAYS = events(
    {
        "type": "message_start",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 90, "cache_read_input_tokens": 10, "output_tokens": 1},
        },
    },
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hi "}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "🚀"}},
    {"type": "content_block_stop", "index": 0},
    {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
        "usage": {"input_tokens": 90, "cache_read_input_tokens": 10, "output_tokens": 7},
    },
    {"type": "message_stop"},
    named=True,
)
CHUNK = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "m"}
OTHERS_SAY = events(
    {**CHUNK, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hi "}}]},
    {**CHUNK, "choices": [{"index": 0, "delta": {"content": "🚀"}, "finish_reason": "stop"}]},
    {
        **CHUNK,
        "choices": [],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 7,
            "total_tokens": 107,
            "prompt_tokens_details": {"cached_tokens": 10},
        },
    },
)


@pytest.mark.parametrize("language", ["anthropic", "openai"])
def test_both_languages_are_spoken(settings: SettingsStore, language: Any) -> None:
    seen: list[tuple[str, Mapping[str, str], dict[str, Any]]] = []
    status = [500, 200]

    def handle(path: str, headers: Mapping[str, str], body: dict[str, Any]) -> tuple[int, str, str]:
        seen.append((path, headers, body))
        if (code := status.pop(0)) != 200:
            return code, "application/json", json.dumps({"error": {"type": "api_error"}})
        return 200, "text/event-stream", CLAUDE_SAYS if language == "anthropic" else OTHERS_SAY

    with fake_provider(handle) as url:

        async def work(gateway: Gateway) -> tuple[str, list[ModelCall]]:
            place = Provider("anthropic", "Here", url, ("ANTHROPIC_API_KEY",), language)
            gateway.maker = lambda _, key, name: make_model(place, key, name)
            return await ask(gateway, only=OPUS, tools=[add_task])

        text, calls = run(settings, FakeModels(), work)

    assert text == "Hi 🚀"
    assert [call.result for call in calls] == ["provider_error", "ok"]
    done = calls[1]
    assert (done.input_tokens, done.cached_tokens, done.output_tokens) == (100, 10, 7)
    assert not done.is_estimate
    # Each try is one request, so the libraries do not try again on their own.
    assert len(seen) == 2
    path, headers, body = seen[1]
    assert body["model"] == "claude-opus-5-6" and body["stream"] and len(body["tools"]) == 1
    assert "temperature" not in body
    if language == "anthropic":
        assert path.startswith("/v1/messages") and body["max_tokens"]
    else:
        assert path == "/chat/completions"
    assert headers["authorization"] == f"Bearer {KEY}"


def test_private_notes_of_a_model_come_back_to_it(settings: SettingsStore) -> None:
    """Google and DeepSeek refuse the result of a tool if their notes are missing."""
    stamp = {"google": {"thought_signature": "stamp-1"}}
    first = {"id": "t1", "function": {"name": "add_task", "arguments": "{}"}}
    second = {"id": "t2", "function": {"name": "add_task", "arguments": "{}"}}
    usage = {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 135}
    detail = {"type": "reasoning.text", "index": 0}

    def piece(**delta: Any) -> dict[str, Any]:
        return {**CHUNK, "choices": [{"index": 0, "delta": delta}], "usage": usage}

    says = events(
        piece(role="assistant", reasoning_content="Let me "),
        piece(reasoning_content="think.", reasoning_details=[{**detail, "text": "a"}]),
        piece(reasoning_details=[{**detail, "text": "b"}]),
        piece(tool_calls=[{**first, "extra_content": stamp}, second]),
        {**CHUNK, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage},
    )
    seen: list[dict[str, Any]] = []

    def handle(path: str, headers: Mapping[str, str], body: dict[str, Any]) -> tuple[int, str, str]:
        seen.append(body)
        return 200, "text/event-stream", says

    def notes(answer: AIMessage, name: str) -> dict[str, Any]:
        """What is sent to a model of this provider after it, or another one, used two tools."""
        with fake_provider(handle) as url:
            place = Provider(name, "Here", url, ("KEY",))
            history = [HumanMessage("Hi"), answer, ToolMessage("Done", tool_call_id="t1")]
            list(make_model(place, "key", "m").stream(history))
        sent: dict[str, Any] = seen[-1]["messages"][1]
        return sent

    with fake_provider(handle) as url:

        async def work(gateway: Gateway) -> tuple[AIMessage, list[ModelCall]]:
            place = Provider("other", "Here", url, ("KEY",))
            gateway.maker = lambda _, key, name: make_model(place, key, name)
            reply_id = uuid7()
            answer = await gateway.ask(
                Call("reply", reply_id), [HumanMessage("Hi")], [add_task], only=SOL
            )
            await gateway.saved()
            return answer, (await gateway.usage.for_replies([reply_id]))[reply_id]

        answer, [call] = run(settings, FakeModels(), work)

    assert [tool["id"] for tool in answer.tool_calls] == ["t1", "t2"]
    # Counted once, although each piece had the count. The thoughts are only in the total.
    assert (call.input_tokens, call.output_tokens) == (100, 35)

    sent = notes(answer, "google")
    assert sent["tool_calls"][0]["extra_content"] == stamp
    assert "extra_content" not in sent["tool_calls"][1]
    assert [item["text"] for item in sent["reasoning_details"]] == ["a", "b"]
    assert notes(answer, "deepseek")["reasoning_content"] == "Let me think."

    other = AIMessage("", tool_calls=answer.tool_calls)  # As after a fallback to another model.
    assert "skip" in json.dumps(notes(other, "google")["tool_calls"][0])
    assert notes(other, "deepseek")["reasoning_content"] == ""
    assert "extra_content" not in json.dumps(notes(other, "mistral"))


@pytest.mark.parametrize(
    "body",
    [
        [{"error": {"code": 400, "message": "Please pass a valid API key"}}],
        {"code": "invalid-argument", "error": "Incorrect API key provided."},
    ],
)
def test_a_wrong_key_that_is_called_a_bad_request(body: Any) -> None:
    """The real answers of Google and xAI."""

    def handle(*_: Any) -> tuple[int, str, str]:
        return 400, "application/json", json.dumps(body)

    with fake_provider(handle) as url, pytest.raises(Exception) as caught:
        list(make_model(Provider("google", "Here", url, ("KEY",)), "key", "m").stream(ASK))
    assert explain(caught.value, 15).reason == "bad_key"


# The API


@pytest.fixture
def models(app: FastAPI, store: SettingsStore, fakes: FakeModels) -> Iterator[TestClient]:
    gateway: Gateway = app.state.gateway
    gateway.keys._environment = {"ANTHROPIC_API_KEY": KEY, "OPENAI_API_KEY": OPENAI}
    gateway.maker = fakes.make
    store.update({"model_wait_seconds": 0})
    recorder._redactor.add([KEY, OPENAI])
    with LocalClient(app, headers=sign_in(app)) as client:
        yield client


def choose(client: TestClient, **body: Any) -> dict[str, Any]:
    answer = client.post("/api/v1/models/choice", json=body)
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def by_id(client: TestClient) -> dict[str, dict[str, Any]]:
    return {model["id"]: model for model in client.get("/api/v1/models").json()["models"]}


def test_models_are_listed_with_prices_and_places(models: TestClient) -> None:
    listed = models.get("/api/v1/models").json()
    providers = {item["id"]: item for item in listed["providers"]}
    assert providers["anthropic"]["has_key"] and not providers["google"]["has_key"]
    found = by_id(models)
    assert (found[OPUS]["input_usd"], found[OPUS]["output_usd"]) == ("4.00", "20.00")
    assert found[HAIKU]["long_from"] == 100_000 and found[HAIKU]["long_input_usd"] == "0.50"
    assert (found[OPUS]["place"], found[SOL]["place"]) == (0, 1)
    assert "key of Google" in found["google/gemini-4-carbon"]["problem"]
    assert listed["default_is_automatic"] and listed["fallbacks_are_automatic"]


def test_a_new_default_must_work(models: TestClient, fakes: FakeModels) -> None:
    fakes.answers[SONNET] = [[ProviderError(404)]]
    refused = choose(models, default=SONNET)
    assert not refused["changed"] and refused["checks"][-1]["is_ok"] is False
    assert "does not offer" in refused["checks"][-1]["detail"]
    for name, reason in (
        ("google/gemini-4-carbon", "key is missing"),
        ("openai/unknown", "does not know"),
    ):
        refused = choose(models, default=name, confirmed=True)
        assert not refused["changed"] and reason in refused["checks"][0]["detail"]
    assert by_id(models)[OPUS]["place"] == 0

    fakes.answers[SONNET] = [["ready"]]
    assert choose(models, default=SONNET)["changed"]
    assert by_id(models)[SONNET]["place"] == 0


def test_a_dearer_or_stronger_default_needs_a_yes(models: TestClient) -> None:
    assert choose(models, default=HAIKU)["changed"]
    asked = choose(models, default=OPUS)
    assert not asked["changed"] and by_id(models)[HAIKU]["place"] == 0
    assert "about 40 times as much" in asked["warnings"][0] and "stronger" in asked["warnings"][1]
    assert choose(models, default=OPUS, confirmed=True)["changed"]
    assert by_id(models)[OPUS]["place"] == 0


def test_new_fallbacks_are_tried_too(models: TestClient, fakes: FakeModels) -> None:
    fakes.answers["openai/gpt-6-luna"] = [[ProviderError(401)]]
    choose(models, fallbacks=[SONNET])
    refused = choose(models, fallbacks=[SONNET, "openai/gpt-6-luna"])
    assert not refused["changed"] and refused["model"] == "openai/gpt-6-luna"
    assert [name for name, item in by_id(models).items() if item["place"]] == [SONNET]
    assert choose(models, fallbacks=[])["changed"]


def test_the_check_cannot_be_avoided_through_the_settings(models: TestClient) -> None:
    changes = {"default_model": "openai/unknown"}
    refused = models.patch("/api/v1/settings", json={"changes": changes})
    assert refused.status_code == 422 and "Models screen" in refused.text


def test_a_model_in_use_cannot_be_switched_off(models: TestClient) -> None:
    choose(models, default=SONNET, fallbacks=[HAIKU])
    price = {"input_usd": "2", "output_usd": "10"}
    for name, reason in ((SONNET, "default model"), (HAIKU, "fallback order")):
        body = {"id": name, **price, "is_on": False}
        answer = models.put("/api/v1/models", json=body)
        assert answer.status_code == 400 and reason in answer.json()["error"]["message"]
    assert models.put("/api/v1/models", json={"id": OPUS, **price, "is_on": False}).is_success
    refused = choose(models, default=OPUS, confirmed=True)
    assert "switched off" in refused["checks"][0]["detail"]


def test_models_can_be_added_changed_and_removed(models: TestClient, fakes: FakeModels) -> None:
    new = {"id": "openai/gpt-new", "input_usd": "1.25", "output_usd": "9.999999"}
    fakes.answers["openai/gpt-new"] = [[ProviderError(404)], ["ready"]]
    refused = models.put("/api/v1/models", json=new)
    assert refused.status_code == 400 and "does not offer" in refused.text
    assert models.put("/api/v1/models", json=new).is_success
    assert by_id(models)["openai/gpt-new"]["output_usd"] == "9.999999"
    assert models.put("/api/v1/models", json={**new, "input_usd": "-1"}).status_code == 422
    assert models.put("/api/v1/models", json={**new, "id": "nobody/x"}).status_code == 400

    assert choose(models, default="openai/gpt-new", confirmed=True)["changed"]
    assert models.delete("/api/v1/models/openai/gpt-new").is_success
    assert "openai/gpt-new" not in by_id(models) and by_id(models)[OPUS]["place"] == 0


def test_two_models_are_compared(models: TestClient, fakes: FakeModels) -> None:
    fakes.answers[HAIKU] = [[ProviderError(402)]]
    body = {"question": "Which one?", "models": [OPUS, HAIKU]}
    lines = models.post("/api/v1/models/compare", json=body).text.split("\n")
    answers = {item["model"]: item for line in lines if line for item in [json.loads(line)]}
    assert answers[OPUS]["text"] == "Hello." and answers[OPUS]["usd"] == "0.0006"
    assert "no credit left" in answers[HAIKU]["problem"]
    usage = models.get("/api/v1/usage").json()
    assert usage["all"]["usd"] == "0.0006" and usage["all"]["failed_calls"] == 1


def test_a_provider_says_what_it_offers(
    models: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def offered(provider: Provider, key: str) -> list[dict[str, Any]]:
        if provider.id == "openai":
            raise ProviderError(401)
        price = {"prompt": "0.000001", "completion": "0.000002"}
        return [{"id": "models/new", "pricing": price, "context_length": 5000}]

    monkeypatch.setattr("app.services.choices.list_offered", offered)
    listed = models.post("/api/v1/models/refresh").json()
    providers = {item["id"]: item for item in listed["providers"]}
    [offer] = providers["anthropic"]["offers"]
    assert offer == {
        "id": "anthropic/new",
        "input_usd": "1.00",
        "output_usd": "2.00",
        "context": 5000,
    }
    assert providers["openai"]["problem"] == "the key was rejected"


def test_keys_never_appear_anywhere(
    models: TestClient, fakes: FakeModels, store: SettingsStore, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    fakes.answers = {name: [[ProviderError(401)]] for name in (OPUS, SONNET, HAIKU)}
    fakes.answers[SOL] = [[ValueError(f"wrong key {OPENAI}")]]
    answers = [
        models.get("/api/v1/models").text,
        json.dumps(choose(models, default=SONNET)),
        models.post("/api/v1/models/compare", json={"question": "Hi", "models": [OPUS, SOL]}).text,
        models.get("/api/v1/usage").text,
        models.get("/api/v1/usage/answers").text,
        models.get("/api/v1/status").text,
        models.get("/api/v1/settings").text,
        models.get("/openapi.json").text,
    ]
    assert KEY in fakes.keys and OPENAI in fakes.keys  # They did reach the models.
    folder = store.current.data_folder
    files = [file.read_bytes() for file in folder.rglob("*") if file.is_file()]
    assert any(FOLDER_NAME in str(file) for file in folder.rglob("*"))
    assert (folder / DATABASE_NAME).is_file()
    formatter = FileFormatter(Redactor([KEY, OPENAI]))
    log = "\n".join(formatter.format(record) for record in caplog.records)
    for secret in (KEY, OPENAI, "SECRET-in-a-message"):
        assert all(secret not in answer for answer in answers)
        assert all(secret.encode() not in content for content in files)
        assert secret not in log


def test_a_tiny_amount_is_written_out() -> None:
    amount = as_dollars(75_000)
    item = TotalItem(usd=amount, replies=1, calls=1, failed_calls=0, failed_usd=Decimal(0))
    assert json.loads(item.model_dump_json())["usd"] == "0.000000075"
