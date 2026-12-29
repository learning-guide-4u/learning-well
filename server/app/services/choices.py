"""Changing which models are used. A model is tried before anything depends on it."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from time import monotonic
from uuid import uuid7

from langchain_core.messages import HumanMessage

from app.core.errors import LumiError
from app.core.providers import MILLION, Model, Price, Provider, dollars
from app.core.settings import AUTOMATIC, SettingsStore
from app.repositories.usage import ModelCall
from app.services.gateway import (
    NOTABLY_DEARER,
    REASONS,
    Call,
    Gateway,
    as_dollars,
    explain,
    list_offered,
)

LIST_SECONDS = 15.0


@dataclass(frozen=True)
class Check:
    name: str
    is_ok: bool
    detail: str = ""


@dataclass
class Outcome:
    model: str
    changed: bool = False
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Offer:
    """What a provider said when Lumi asked for its models."""

    models: tuple[tuple[str, Price | None, int | None], ...] = ()
    problem: str = ""


@dataclass(frozen=True)
class Answer:
    model: str
    text: str
    problem: str
    ms: int
    calls: list[ModelCall]


class Choices:
    def __init__(self, gateway: Gateway, settings: SettingsStore) -> None:
        self._gateway, self._settings = gateway, settings
        self.offers: dict[str, Offer] = {}

    async def choose(
        self, default: str | None, fallbacks: Sequence[str] | None, confirmed: bool
    ) -> Outcome:
        """Change the default model or the order of the others, if the new ones work."""
        current = await self._gateway.order()
        before = next((m for m in current if not self._gateway.problem(m)), None)
        used = {model.id for model in current}
        changes: dict[str, object] = {}
        outcome = Outcome(default or "")
        if default is not None:
            changes["default_model"] = default
            if default != AUTOMATIC:
                model = await self._gateway.find(default)
                outcome.checks = await self._check(default, model)
                if model and all(check.is_ok for check in outcome.checks):
                    outcome.warnings = _compare(before, model)
        if fallbacks is not None:
            changes["fallback_models"] = list(dict.fromkeys(fallbacks))
            new = [name for name in fallbacks if name not in used and name != AUTOMATIC]
            found = [await self._gateway.find(name) for name in new]
            tried = await asyncio.gather(*map(self._check, new, found, strict=True))
            for name, checks in zip(new, tried, strict=True):
                outcome.checks += checks
                if not all(check.is_ok for check in checks):
                    outcome.model = name
                    break
        is_ok = all(check.is_ok for check in outcome.checks)
        if is_ok and (confirmed or not outcome.warnings):
            self._settings.update(changes)
            outcome.changed = True
            outcome.warnings = []
        return outcome

    async def _check(self, name: str, model: Model | None) -> list[Check]:
        problem = self._gateway.problem(model)
        checks = [Check("It is in the list, switched on, and has a key", not problem, problem)]
        if model and not problem:
            price = f"${as_dollars(model.price.input * MILLION)} for a million tokens read"
            checks.append(Check("The price is known", True, price))
            wrong = await self._gateway.test(model)
            checks.append(Check("It answers a short question", not wrong, wrong))
        return checks

    async def save(self, model: Model) -> None:
        """Add a model, or change its price or state. One that is in use must stay usable."""
        provider = self._gateway.keys.provider(model.provider_id)
        if provider is None:
            raise LumiError("Lumi does not know this provider.")
        settings = self._settings.current
        if not model.is_on:
            if model.id == settings.default_model:
                raise LumiError("This is the default model. Choose another default first.")
            if model.id in settings.fallback_models:
                raise LumiError("This model is in the fallback order. Take it out there first.")
        elif await self._gateway.find(model.id) is None:
            if not self._gateway.keys.key(provider):
                raise LumiError(self._gateway.problem(model))
            if wrong := await self._gateway.test(model):
                raise LumiError(f"{provider.name} did not answer with this model: {wrong}.")
        await self._gateway.usage.save_model(model)

    async def forget(self, model_id: str) -> None:
        """Remove a model that the user added, or take back changes to one that Lumi knows."""
        settings = self._settings.current
        await self._gateway.usage.forget_model(model_id)
        if await self._gateway.find(model_id) is None:
            if model_id == settings.default_model:
                self._settings.update({"default_model": AUTOMATIC})
            if model_id in settings.fallback_models:
                left = [name for name in settings.fallback_models if name != model_id]
                self._settings.update({"fallback_models": left})

    async def refresh(self) -> None:
        """Read .env again and ask all providers with a key for their models."""
        self._gateway.keys.refresh()
        ready = self._gateway.keys.ready()
        offers = await asyncio.gather(*(self._ask_offer(provider) for provider in ready))
        self.offers = {provider.id: offer for provider, offer in zip(ready, offers, strict=True)}

    async def _ask_offer(self, provider: Provider) -> Offer:
        key = self._gateway.keys.key(provider)
        assert key
        try:
            async with asyncio.timeout(LIST_SECONDS):
                found = await list_offered(provider, key)
        except Exception as error:
            failure = explain(error, LIST_SECONDS)
            return Offer(problem=failure.detail or REASONS[failure.reason])
        models = sorted(
            (str(item["id"]).removeprefix("models/"), _offered_price(item), _context(item))
            for item in found
            if item.get("id")
        )
        return Offer(tuple(models))

    async def compare(self, question: str, models: Sequence[str]) -> AsyncIterator[Answer]:
        """Ask models the same, without a chat and without a fallback. The quickest comes first."""

        async def ask(name: str) -> Answer:
            reply_id, started = uuid7(), monotonic()
            text = problem = ""
            try:
                answer = await self._gateway.ask(
                    Call("compare", reply_id), [HumanMessage(question)], only=name
                )
                text = answer.text
            except LumiError as error:
                problem = str(error)
            ms = round((monotonic() - started) * 1000)
            await self._gateway.saved()
            calls = await self._gateway.usage.for_replies([reply_id])
            return Answer(name, text, problem, ms, calls.get(reply_id, []))

        tasks = [asyncio.create_task(ask(name)) for name in models]
        try:
            for finished in asyncio.as_completed(tasks):
                yield await finished
        finally:
            for task in tasks:  # If the reader has gone, the rest is not worth its money.
                task.cancel()


def _compare(before: Model | None, new: Model) -> list[str]:
    """Warn if a new default costs far more, or is far stronger than the work needs."""
    if before is None or before.id == new.id:
        return []
    warnings = []
    # A usual chat message sends about ten times as much as comes back.
    old_cost, new_cost = before.price.cost(10, 1), new.price.cost(10, 1)
    if new_cost > 0 and new_cost >= old_cost * NOTABLY_DEARER:
        warnings.append(
            f"{new.name} costs about {new_cost / old_cost:.0f} times as much as {before.name}."
            if old_cost
            else f"{new.name} costs money, while {before.name} is free."
        )
    if before.level and new.level and new.level > before.level:
        warnings.append(
            f"{new.name} is a stronger model than {before.name}. For short questions and small "
            "changes that is rarely needed, and it can take longer."
        )
    return warnings


def _offered_price(item: dict[str, object]) -> Price | None:
    """OpenRouter tells its prices, in dollars for one token."""
    pricing = item.get("pricing")
    try:
        if isinstance(pricing, dict):
            asked, answered = float(pricing["prompt"]), float(pricing["completion"])
            if asked >= 0 and answered >= 0:
                return dollars(asked * MILLION, answered * MILLION)
    except KeyError, TypeError, ValueError:
        pass
    return None


def _context(item: dict[str, object]) -> int | None:
    for name in ("max_input_tokens", "context_length", "context_window"):
        if isinstance(size := item.get(name), int) and size >= 1_000:
            return size
    return None
