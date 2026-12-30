"""The one door to the language models. Every call goes through here.

It chooses the model, tries again after a short problem, goes on to another model if that does not
help, and writes down each try with its cost. LangChain hides how each provider wants to be asked.
"""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from time import monotonic
from typing import Any
from uuid import UUID, uuid7

# LangChain can report every call to an online service of its maker. Lumi never allows that.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"

from langchain_core.language_models import BaseChatModel  # noqa: E402
from langchain_core.messages import (  # noqa: E402
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    message_chunk_to_message,
)
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.runnables import Runnable  # noqa: E402
from langchain_core.utils.function_calling import convert_to_openai_tool  # noqa: E402

from app.core.errors import LumiError  # noqa: E402
from app.core.observability import recorder  # noqa: E402
from app.core.providers import ANY_MODEL, MODELS, KeyRing, Model, Provider  # noqa: E402
from app.core.settings import AUTOMATIC, Failure, SettingsStore  # noqa: E402
from app.repositories.usage import ModelCall, Purpose, UsageStore  # noqa: E402
from app.services.shield import Labels, Privacy, Restorer  # noqa: E402

CHECK_SECONDS = 15.0
LONGEST_WAIT_SECONDS = 30.0
"""If a provider asks for more patience than this, another model is asked at once."""
REST_SECONDS = 60.0
"""A model that failed is asked last for this long, so that not every answer waits for it."""
NOTABLY_DEARER = 2.0
LIKELY_OUTPUT = 500
"""So many tokens count for an answer that is still being written."""

# These can go away by themselves, so the same model gets another try.
SHORT_PROBLEMS = frozenset({"timeout", "network", "rate_limit", "provider_error", "bad_answer"})
REASONS: dict[str, str] = {
    "timeout": "no answer in time",
    "network": "no connection",
    "rate_limit": "too many requests",
    "provider_error": "the provider has a problem",
    "bad_answer": "the answer was damaged",
    "no_credit": "the account has no credit left",
    "bad_key": "the key was rejected",
    "model_missing": "the provider does not offer this model",
    "too_long": "the chat is too long for it",
    "rejected": "the provider rejected the request",
    "refused": "the model declined to answer",
}

logger = logging.getLogger(__name__)


def as_dollars(cost: int) -> Decimal:
    """The exact amount, with at least two places, such as 0.004215 or 0.10."""
    amount = Decimal(cost).scaleb(-12).normalize()
    places = max(2, -int(amount.as_tuple().exponent))
    return amount.quantize(Decimal(1).scaleb(-places))


type ModelMaker = Callable[[Provider, str, str], BaseChatModel]
type SpendingCheck = Callable[[str, str, str, int], Awaitable[Callable[[], None]]]
"""Gets the assistant, the purpose, the source and the likely cost. Returns how to end the call."""


class GatewayError(LumiError):
    """No model can be asked at all."""


@dataclass(frozen=True)
class Try:
    model: str
    reason: Failure
    detail: str
    ms: int


class AllFailedError(GatewayError):
    """Every try with every model failed."""

    def __init__(self, tries: list[Try], cost: int) -> None:
        self.tries = tries
        counts: dict[tuple[str, str], int] = {}
        for item in tries:
            name = (item.model.partition("/")[2], item.detail or REASONS[item.reason])
            counts[name] = counts.get(name, 0) + 1
        parts = [
            f"{model}: {why}{f' ({count} tries)' if count > 1 else ''}"
            for (model, why), count in counts.items()
        ]
        charged = f"The tries cost ${as_dollars(cost)}." if cost else "Nothing was charged."
        super().__init__(f"None of the models could answer. {'. '.join(parts)}. {charged}")


class ModelFailedError(LumiError):
    def __init__(self, reason: Failure, detail: str = "", wait: float | None = None) -> None:
        self.reason, self.detail, self.wait = reason, detail, wait
        super().__init__(detail or REASONS[reason])


@dataclass(frozen=True)
class Call:
    """Why a model is asked. It is written down with each try."""

    purpose: Purpose
    reply_id: UUID | None = None
    conversation_id: UUID | None = None
    assistant: str = ""
    instructions: str = ""
    made: list[ModelCall] = field(default_factory=list, compare=False)
    """Fills up with the tries, so that the caller can say what its answer cost."""


@dataclass(frozen=True)
class News:
    """What a caller hears while an answer is being written."""

    text: str = ""
    back: int = 0
    """Take back this many characters. The model failed in the middle, and another one starts."""
    note: str = ""


type Tell = Callable[[News], None]


def make_model(provider: Provider, key: str, name: str) -> BaseChatModel:
    """Build the LangChain class for a provider. Lumi itself does the retries and the waiting."""
    # These take a second or two to load, so that happens only when they are needed.
    if provider.language == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model_name=name,
            api_key=key,  # type: ignore[arg-type]
            base_url=provider.url,
            max_retries=0,
            timeout=None,
            stream_chunk_timeout=None,
            stop=None,
        )
    from app.services.compatible import CompatibleModel

    return CompatibleModel(
        provider_id=provider.id,
        model=name,
        api_key=key,  # type: ignore[arg-type]
        base_url=provider.url,
        max_retries=0,
        timeout=None,
        stream_usage=True,
        stream_chunk_timeout=None,
        # The other providers know only the older of OpenAI's two ways to ask.
        use_responses_api=None if provider.id == "openai" else False,
    )


async def list_offered(provider: Provider, key: str) -> list[dict[str, Any]]:
    """Ask a provider for the models that this key may use."""
    client: Any
    if provider.language == "anthropic":
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=key, base_url=provider.url, max_retries=0)
    else:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=key, base_url=provider.url, max_retries=0)
    async with client:
        return [model.model_dump() async for model in client.models.list()]


class Gateway:
    def __init__(
        self,
        settings: SettingsStore,
        keys: KeyRing,
        usage: UsageStore,
        maker: ModelMaker = make_model,
    ) -> None:
        self.keys, self.usage, self.maker = keys, usage, maker
        self._settings = settings
        self._made: dict[tuple[str, str, str], BaseChatModel] = {}
        self._resting: dict[str, float] = {}
        self._saving: set[asyncio.Task[None]] = set()
        # The part for safety sets these two.
        self.privacy: Privacy | None = None
        self.before_call: SpendingCheck | None = None
        keys.listeners.append(lambda _: self._resting.clear())

    # Which models there are

    async def models(self) -> list[Model]:
        """List the models that Lumi knows, with the user's own ones and changes."""
        own = {model.id: model for model in await self.usage.own_models()}
        known = []
        named = self.keys.named_models()
        names = {model.id for model in named}
        for model in [*named, *(model for model in MODELS if model.id not in names)]:
            mine = own.pop(model.id, None)
            if mine and mine.price == replace(model.price, long=None):
                mine = replace(mine, price=model.price)  # Only its state was changed.
            known.append(replace(mine, level=model.level) if mine else model)
        return [*known, *own.values()]

    async def find(self, model_id: str) -> Model | None:
        return next((model for model in await self.models() if model.id == model_id), None)

    def problem(self, model: Model | None) -> str:
        """Say why a model cannot be used now, or return nothing."""
        if model is None:
            return "Lumi does not know this model. Add it on the Models screen."
        provider = self.keys.provider(model.provider_id)
        if provider is None:
            return "The address of its provider is missing in the .env file."
        if not self.keys.key(provider):
            return f"The key is missing. Add a key of {provider.name} to the .env file."
        return "" if model.is_on else "It is switched off on the Models screen."

    async def order(self) -> list[Model]:
        """List the models in the order in which they are asked. The first is the default."""
        self.keys.refresh()
        models = await self.models()
        settings = self._settings.current
        usable = [model for model in models if not self.problem(model)]
        main = self.keys.main()  # The key in the line for any key comes first.
        usable.sort(key=lambda model: model.provider_id != main)
        ids: list[str] = []
        if settings.default_model != AUTOMATIC:
            ids.append(settings.default_model)
        elif usable:
            ids.append(usable[0].id)
        for name in settings.fallback_models:
            ids += [model.id for model in _spread(usable, ids)] if name == AUTOMATIC else [name]
        if not {model.id for model in usable} & {*ids}:
            # The user has put in the key of another provider since they chose.
            ids += [model.id for model in _spread(usable, [])]
        by_id = {model.id: model for model in models}
        return [by_id[name] for name in dict.fromkeys(ids) if name in by_id]

    async def key_problem(self) -> str:
        """Say what the user has to do before their key can be used, or return nothing."""
        self.keys.refresh()
        if problem := self.keys.problem():
            return problem
        ready = self.keys.ready()
        if not ready or await self.is_ready():
            return ""
        return (
            f"Lumi knows no model of {ready[0].name} yet. Add the line {ANY_MODEL}= with its name "
            "to the .env file, or add it on the Models screen."
        )

    async def is_ready(self) -> bool:
        return any(not self.problem(model) for model in await self.order())

    # Asking

    def model(self, call: Call) -> GatewayModel:
        """Return a LangChain model that asks through this gateway."""
        return GatewayModel(gateway=self, call=call)

    async def ask(
        self,
        call: Call,
        messages: Sequence[BaseMessage],
        tools: Sequence[Any] = (),
        tell: Tell = lambda _: None,
        only: str | None = None,
    ) -> AIMessage:
        """Get an answer. Private details are hidden before, and put back into the answer."""
        order = await self.order()
        if only:
            order = [model for model in await self.models() if model.id == only]
        usable = [model for model in order if not self.problem(model)]
        if not usable:
            why = self.problem(order[0]) if order else "No provider has a key."
            raise GatewayError(f"No language model can be used. {why}")
        now = monotonic()
        usable.sort(key=lambda model: self._resting.get(model.id, 0) > now)
        request_id = uuid7()
        scope = str(call.conversation_id or call.reply_id or request_id)
        labels: Labels | None = None
        if self.privacy and self._settings.current.hide_personal:
            messages, labels = await self.privacy.hide(scope, messages)
        size = sum(len(str(message.content)) for message in messages) // 4
        if self.before_call is None:
            return await self._ask(usable, call, request_id, messages, tools, tell, labels, size)
        likely = usable[0].price.cost(size, LIKELY_OUTPUT, 0)
        end_call = await self.before_call(call.assistant, call.purpose, scope, likely)
        try:
            return await self._ask(usable, call, request_id, messages, tools, tell, labels, size)
        finally:
            await self.saved()  # From now on, the real cost counts instead of the likely one.
            end_call()

    async def _ask(
        self,
        usable: Sequence[Model],
        call: Call,
        request_id: UUID,
        messages: Sequence[BaseMessage],
        tools: Sequence[Any],
        tell: Tell,
        labels: Labels | None,
        size: int,
    ) -> AIMessage:
        """Try again and use other models as the settings say."""
        settings, tries = self._settings.current, list[Try]()
        for position, model in enumerate(usable):
            for number in range(1, settings.model_tries + 1):
                started = monotonic()
                shown = 0
                restorer = Restorer(labels) if labels else None

                def pass_on(text: str, restorer: Restorer | None = restorer) -> None:
                    nonlocal shown
                    text = restorer.feed(text) if restorer else text
                    shown += len(text)
                    if text:
                        tell(News(text=text))

                try:
                    if size > model.context:
                        raise ModelFailedError("too_long")
                    limit = settings.model_timeout_seconds
                    answer = await self._try(
                        model, call, request_id, messages, tools, pass_on, limit
                    )
                    if restorer and (rest := restorer.end()):
                        tell(News(text=rest))
                    return Privacy.restore(answer, labels) if labels else answer
                except ModelFailedError as error:
                    failure = error
                if shown:
                    tell(News(back=shown))
                ms = round((monotonic() - started) * 1000)
                tries.append(Try(model.id, failure.reason, failure.detail, ms))
                wait = settings.model_wait_seconds * 2 ** (number - 1)
                if failure.wait is not None:
                    wait = max(wait, failure.wait)
                if (
                    failure.reason not in SHORT_PROBLEMS
                    or number == settings.model_tries
                    or wait > LONGEST_WAIT_SECONDS
                ):
                    break
                why = REASONS[failure.reason]
                tell(News(note=f"{model.name}: {why}. Lumi tries it again."))
                await asyncio.sleep(wait)
            self._resting[model.id] = monotonic() + REST_SECONDS
            if failure.reason not in settings.fallback_on:
                break
            if position + 1 < len(usable):
                why, other = REASONS[failure.reason], usable[position + 1].name
                tell(News(note=f"{model.name}: {why}. Lumi asks {other} instead."))
        await self.saved()
        cost = sum(made.cost for made in await self.usage.of_request(request_id))
        raise AllFailedError(tries, cost)

    async def test(self, model: Model) -> str:
        """Ask a model for one word. Return what is wrong, or nothing if it answers."""
        question = [HumanMessage("Reply with the single word: ready")]
        call = Call("check")
        try:
            await self._try(model, call, uuid7(), question, (), lambda _: None, CHECK_SECONDS)
        except ModelFailedError as error:
            return error.detail or REASONS[error.reason]
        self._resting.pop(model.id, None)
        return ""

    async def saved(self) -> None:
        """Wait until every call is written down."""
        if self._saving:
            await asyncio.wait([*self._saving])

    async def _try(
        self,
        model: Model,
        call: Call,
        request_id: UUID,
        messages: Sequence[BaseMessage],
        tools: Sequence[Any],
        tell: Callable[[str], None],
        limit: float,
    ) -> AIMessage:
        """Ask one model once, and write down what came of it."""
        made = ModelCall(
            request_id,
            model.id,
            call.purpose,
            reply_id=call.reply_id,
            assistant=call.assistant,
            instructions=call.instructions,
            messages=len(messages),
        )
        call.made.append(made)
        started = monotonic()
        whole: AIMessageChunk | None = None
        used: Any = None
        with recorder.step("ask model", model=model.id, purpose=call.purpose) as step:
            try:
                provider = self.keys.provider(model.provider_id)
                key = provider and self.keys.key(provider)
                assert provider and key
                asked: Runnable[Any, Any] = self._make(provider, key, model.name)
                if tools:
                    asked = asked.bind_tools(tools)  # type: ignore[attr-defined]
                pieces = asked.astream(_for_model(messages, model.id))
                while True:
                    try:
                        async with asyncio.timeout(limit):
                            piece = await anext(pieces)
                    except StopAsyncIteration:
                        break
                    whole = piece if whole is None else whole + piece
                    used = piece.usage_metadata or used
                    if piece.text:
                        tell(piece.text)
                answer = _check(whole)
            except asyncio.CancelledError:
                made.result = "stopped"
                raise
            except ModelFailedError as error:
                made.result, made.detail = error.reason, error.detail
                raise
            except Exception as error:
                failure = explain(error, limit)
                if failure.reason == "network" and provider and provider.id == "custom":
                    why = "no connection to its address. If it is your company's, is the VPN on?"
                    failure = ModelFailedError("network", why)
                made.result, made.detail = failure.reason, failure.detail
                raise failure from error
            finally:
                made.ms = round((monotonic() - started) * 1000)
                if whole and provider and provider.language == "openai":
                    # Some count again with each piece. Only their last count is the whole one.
                    whole.usage_metadata = used
                _count(made, model, messages, whole)
                step.add(result=made.result, input=made.input_tokens, output=made.output_tokens)
                step.add_cost(as_dollars(made.cost))
                content = {
                    "sent": [_plain(message) for message in messages],
                    "tools": [convert_to_openai_tool(tool)["function"]["name"] for tool in tools],
                    "received": _plain(whole) if whole else None,
                }
                # A task of its own, so that it is written down also if the user stops the reply.
                saving = asyncio.create_task(
                    self.usage.save_call(made, content, call.conversation_id)
                )
                self._saving.add(saving)
                saving.add_done_callback(self._after_saving)
        answer.additional_kwargs["lumi_model"] = model.id
        # Some providers leave these names out or use them twice, and then an agent loses its way.
        if answer.id in {message.id for message in messages}:
            answer.id = str(uuid7())
        for tool_call in answer.tool_calls:
            tool_call["id"] = tool_call["id"] or f"call_{uuid7().hex}"
        return answer

    def _after_saving(self, task: asyncio.Task[None]) -> None:
        self._saving.discard(task)
        if not task.cancelled() and (error := task.exception()):
            logger.error("The cost of a call could not be saved", exc_info=error)

    def _make(self, provider: Provider, key: str, name: str) -> BaseChatModel:
        known = (provider.url, key, name)
        if known not in self._made:
            self._made[known] = self.maker(provider, key, name)
        return self._made[known]


class GatewayModel(BaseChatModel):
    """Looks like any LangChain model, so agents can use it. Behind it is the whole gateway."""

    gateway: Any
    call: Any

    @property
    def _llm_type(self) -> str:
        return "lumi"

    def bind_tools(self, tools: Sequence[Any], **options: Any) -> Runnable[Any, AIMessage]:
        return self.bind(tools=[*tools])

    def _generate(self, *arguments: Any, **options: Any) -> ChatResult:
        raise NotImplementedError("Lumi asks models only in the background")

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        tools: Sequence[Any] = (),
        **options: Any,
    ) -> ChatResult:
        answer = await self.gateway.ask(self.call, messages, tools, _teller())
        return ChatResult(generations=[ChatGeneration(message=answer)])


def _teller() -> Tell:
    """Inside an agent, LangGraph passes news on to whoever follows the agent."""
    from langgraph.config import get_stream_writer

    try:
        return get_stream_writer()
    except RuntimeError:
        return lambda _: None


def _spread(usable: list[Model], taken: list[str]) -> list[Model]:
    """The automatic order: first one model of each other provider, then the rest."""
    providers = {name.partition("/")[0] for name in taken}
    first: list[Model] = []
    rest: list[Model] = []
    for model in usable:
        if model.id in taken:
            continue
        (rest if model.provider_id in providers else first).append(model)
        providers.add(model.provider_id)
    return [*first, *rest]


def _for_model(messages: Sequence[BaseMessage], model_id: str) -> list[BaseMessage]:
    """Leave out what only the model that wrote it can read, such as its private thoughts."""
    return [
        AIMessage(content=message.text, tool_calls=message.tool_calls)
        if isinstance(message, AIMessage)
        and message.additional_kwargs.get("lumi_model", model_id) != model_id
        else message
        for message in messages
    ]


def _check(whole: AIMessageChunk | None) -> AIMessage:
    """Turn the pieces into one message, unless something about it is odd."""
    if whole is None:
        raise ModelFailedError("bad_answer", "the answer was empty")
    about = whole.response_metadata
    end = str(about.get("stop_reason") or about.get("finish_reason") or "")
    if end in ("refusal", "content_filter"):
        raise ModelFailedError("refused")
    was_cut = end in ("max_tokens", "length", "model_context_window_exceeded")
    if whole.invalid_tool_calls or (was_cut and whole.tool_calls):
        raise ModelFailedError("bad_answer")
    if end == "schema_enforcement_failed" or not (whole.text.strip() or whole.tool_calls):
        raise ModelFailedError("bad_answer", "the answer was empty")
    answer = message_chunk_to_message(whole)
    assert isinstance(answer, AIMessage)
    answer.additional_kwargs["was_cut"] = was_cut
    return answer


def _count(
    made: ModelCall,
    model: Model,
    messages: Sequence[BaseMessage],
    whole: AIMessageChunk | None,
) -> None:
    """Fill in the tokens and the cost. If the provider did not count, Lumi estimates."""
    used: Mapping[str, Any] = (whole.usage_metadata if whole else None) or {}
    made.input_tokens = used.get("input_tokens", 0)
    # Some providers count the thoughts of a model only in the total, but charge for them too.
    made.output_tokens = max(
        used.get("output_tokens", 0), used.get("total_tokens", 0) - made.input_tokens
    )
    made.cached_tokens = (used.get("input_token_details") or {}).get("cache_read") or 0
    if whole and not made.input_tokens:
        made.input_tokens = sum(len(str(message.content)) for message in messages) // 4
        made.is_estimate = True
    # A reply that was cut off has no final count, but the provider charges for what it wrote.
    written = len(whole.text) // 4 if whole else 0
    if made.result != "ok" and made.output_tokens < written:
        made.output_tokens = written
        made.is_estimate = True
    elif made.result == "ok" and not made.output_tokens:
        made.output_tokens = written
        made.is_estimate = True
    made.cost = model.price.cost(made.input_tokens, made.output_tokens, made.cached_tokens)


def explain(error: BaseException, limit: float) -> ModelFailedError:
    """Find out what kind of failure it was. All providers use the same few status numbers."""
    names = {cls.__name__ for cls in type(error).__mro__}
    status = getattr(error, "status_code", None)
    body = getattr(error, "body", None)
    words = f"{error} {body}".lower()
    if isinstance(body, list) and body:  # Google puts its answer into a list.
        body = body[0]
    body = body.get("error", body) if isinstance(body, dict) else {}
    kinds = {str(body.get(name)) for name in ("type", "code")} if isinstance(body, dict) else set()
    if kinds & {"insufficient_quota", "billing_error", "insufficient_balance"} or status == 402:
        return ModelFailedError("no_credit")
    if "context_length_exceeded" in kinds or status == 413:
        return ModelFailedError("too_long")
    if status == 429 or "rate_limit_error" in kinds:
        return ModelFailedError("rate_limit", wait=_asked_wait(error))
    if "overloaded_error" in kinds or "api_error" in kinds:
        return ModelFailedError("provider_error")
    if isinstance(error, TimeoutError) or any("Timeout" in name for name in names):
        return ModelFailedError("timeout", f"no answer in {limit:g} seconds")
    if status in (408, 504):
        return ModelFailedError("timeout")
    # Google and xAI call a wrong key a bad request, and say only in words what is wrong.
    if status in (401, 403) or (status == 400 and "api key" in words):
        return ModelFailedError("bad_key")
    if status == 404:
        return ModelFailedError("model_missing")
    if isinstance(status, int) and status >= 500:
        return ModelFailedError("provider_error")
    if isinstance(status, int) and status >= 400:
        return ModelFailedError("rejected")
    if names & {"APIConnectionError", "TransportError"} or isinstance(error, OSError):
        return ModelFailedError("network")
    logger.warning("A model gave an answer that Lumi cannot read", exc_info=error)
    return ModelFailedError("bad_answer")


def _asked_wait(error: BaseException) -> float | None:
    headers = getattr(getattr(error, "response", None), "headers", {})
    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except ValueError:
        return None


def _plain(message: BaseMessage) -> dict[str, Any]:
    """What is kept of a message: its words, and what a model wanted to do."""
    is_answer = isinstance(message, AIMessage)
    kept: dict[str, Any] = {"from": "ai" if is_answer else message.type, "text": message.text}
    if isinstance(message, AIMessage) and message.tool_calls:
        kept["actions"] = [
            {"name": call["name"], "values": call["args"]} for call in message.tool_calls
        ]
    return kept
