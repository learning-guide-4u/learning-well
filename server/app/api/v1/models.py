"""Routes for the language models, for choosing among them, and for what they cost."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.api.dependencies import ModelChoices, Models, Store
from app.api.v1.work import LINES
from app.core.providers import MILLION, PRICES_CHECKED, Model, Price
from app.core.records import Zone
from app.core.settings import AUTOMATIC
from app.repositories.usage import Group, ModelCall, Spent, Total
from app.schemas.models import (
    CallItem,
    CallTextResponse,
    CheckItem,
    ChoiceRequest,
    ChoiceResponse,
    CompareItem,
    CompareRequest,
    DayItem,
    GroupItem,
    ModelItem,
    ModelRequest,
    ModelsResponse,
    OfferedModel,
    ProviderItem,
    SpentItem,
    SpentResponse,
    TotalItem,
    UsageResponse,
)
from app.services.choices import Choices
from app.services.gateway import REASONS, Gateway, as_dollars

router = APIRouter(tags=["models"])


@router.get("/models")
async def list_models(gateway: Models, choices: ModelChoices, store: Store) -> ModelsResponse:
    """List the providers and their models with prices, and the order in which they are asked."""
    places = {model.id: number for number, model in enumerate(await gateway.order())}
    settings = store.current
    return ModelsResponse(
        providers=_providers(gateway, choices),
        models=[_model(gateway, model, places) for model in await gateway.models()],
        default_is_automatic=settings.default_model == AUTOMATIC,
        fallbacks_are_automatic=AUTOMATIC in settings.fallback_models,
        prices_checked=PRICES_CHECKED,
    )


@router.post("/models/refresh")
async def refresh_models(gateway: Models, choices: ModelChoices, store: Store) -> ModelsResponse:
    """Read the keys again, and ask each provider which models it has."""
    await choices.refresh()
    return await list_models(gateway, choices, store)


@router.put("/models")
async def save_model(
    body: ModelRequest, gateway: Models, choices: ModelChoices, store: Store
) -> ModelsResponse:
    """Add a model, or change its price, or switch it on or off. A new one is tried first."""
    price = Price(
        _millionths(body.input_usd),
        _millionths(body.output_usd),
        None if body.cached_usd is None else _millionths(body.cached_usd),
    )
    await choices.save(Model(body.id, price, body.context, is_on=body.is_on))
    return await list_models(gateway, choices, store)


@router.delete("/models/{model_id:path}")
async def forget_model(
    model_id: str, gateway: Models, choices: ModelChoices, store: Store
) -> ModelsResponse:
    """Remove a model that the user added, or bring one back to how it came with Lumi."""
    await choices.forget(model_id)
    return await list_models(gateway, choices, store)


@router.post("/models/choice")
async def choose_model(body: ChoiceRequest, choices: ModelChoices) -> ChoiceResponse:
    """Change the default model or the fallbacks, after a check that the new ones work."""
    outcome = await choices.choose(body.default, body.fallbacks, body.confirmed)
    return ChoiceResponse(
        changed=outcome.changed,
        model=outcome.model,
        checks=[CheckItem(name=c.name, is_ok=c.is_ok, detail=c.detail) for c in outcome.checks],
        warnings=outcome.warnings,
    )


@router.post("/models/compare")
async def compare_models(body: CompareRequest, choices: ModelChoices) -> StreamingResponse:
    """Ask two models the same question. Each answer is one line of JSON, sent when it is there."""

    async def lines() -> AsyncIterator[bytes]:
        yield b"\n"  # The answer begins now, so the time limit for requests does not apply.
        async for answer in choices.compare(body.question, body.models):
            item = CompareItem(
                model=answer.model,
                text=answer.text,
                problem=answer.problem,
                ms=answer.ms,
                tokens=sum(call.input_tokens + call.output_tokens for call in answer.calls),
                usd=as_dollars(sum(call.cost for call in answer.calls)),
            )
            yield item.model_dump_json().encode() + b"\n"

    return StreamingResponse(lines(), media_type=LINES)


@router.get("/usage")
async def read_usage(gateway: Models, store: Store, zone: Zone = "UTC") -> UsageResponse:
    """Add up the costs of today, this week, this month and all time."""
    usage = gateway.usage
    today = datetime.now(UTC).astimezone(ZoneInfo(zone)).date()
    month = today.replace(day=1)
    days = [today - timedelta(days=back) for back in range(6, -1, -1)]
    first_days = (today, today - timedelta(days=today.weekday()), month, None)
    sums = await asyncio.gather(
        *(usage.total(first, None, zone) for first in first_days),
        *(usage.total(day, day, zone) for day in days),
    )
    return UsageResponse(
        today=_total(sums[0]),
        week=_total(sums[1]),
        month=_total(sums[2]),
        all=_total(sums[3]),
        monthly_budget_usd=store.current.monthly_budget_usd,
        days=[
            DayItem(day=day.isoformat(), usd=as_dollars(total.cost), replies=total.replies)
            for day, total in zip(days, sums[4:], strict=True)
        ],
        by_model=[_group(group) for group in await usage.groups(month, zone, "model")],
        by_assistant=[_group(group) for group in await usage.groups(month, zone, "assistant")],
    )


@router.get("/usage/answers")
async def list_spent(
    gateway: Models,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SpentResponse:
    """List the answers, the newest first, each with all its tries and what they cost."""
    found, total = await gateway.usage.spent(offset, limit)
    return SpentResponse(items=[_spent(item) for item in found], total=total)


@router.get("/usage/replies/{reply_id}")
async def read_reply_cost(reply_id: UUID, gateway: Models) -> list[CallItem]:
    """List every try for one reply: the model, how long it took, what it cost, what failed."""
    calls = await gateway.usage.for_replies([reply_id])
    return [_call(call) for call in calls.get(reply_id, [])]


@router.get("/usage/calls/{call_id}/text")
async def read_call_text(call_id: UUID, gateway: Models) -> CallTextResponse:
    """Show exactly what was sent to a model and what came back."""
    return CallTextResponse.model_validate(await gateway.usage.text(call_id))


def _millionths(usd: Decimal) -> int:
    return int(usd * MILLION)


def _dollars(price: int) -> Decimal:
    return as_dollars(price * MILLION)


def _providers(gateway: Gateway, choices: Choices) -> list[ProviderItem]:
    items = []
    for provider in gateway.keys.providers():
        offer = choices.offers.get(provider.id)
        offers = None
        if offer and not offer.problem:
            offers = [
                OfferedModel(
                    id=f"{provider.id}/{name}",
                    input_usd=_dollars(price.input) if price else None,
                    output_usd=_dollars(price.output) if price else None,
                    context=context,
                )
                for name, price, context in offer.models
            ]
        items.append(
            ProviderItem(
                id=provider.id,
                name=provider.name,
                has_key=gateway.keys.key(provider) is not None,
                key_name=provider.key_names[0] if provider.key_names else "",
                offers=offers,
                problem=offer.problem if offer else "",
            )
        )
    return items


def _model(gateway: Gateway, model: Model, places: dict[str, int]) -> ModelItem:
    price = model.price
    provider = gateway.keys.provider(model.provider_id)
    above, long = price.long or (None, None)
    return ModelItem(
        id=model.id,
        name=model.name,
        provider=provider.name if provider else model.provider_id,
        input_usd=_dollars(price.input),
        output_usd=_dollars(price.output),
        cached_usd=None if price.cached is None else _dollars(price.cached),
        long_from=above,
        long_input_usd=_dollars(long.input) if long else None,
        long_output_usd=_dollars(long.output) if long else None,
        context=model.context,
        is_on=model.is_on,
        is_own=model.is_own,
        problem=gateway.problem(model),
        place=places.get(model.id),
    )


def _call(call: ModelCall) -> CallItem:
    failed = call.result not in ("ok", "stopped")
    return CallItem(
        id=call.id,
        model=call.model,
        purpose=call.purpose,
        result=call.result,
        detail=call.detail or (REASONS[call.result] if failed else ""),
        started_at=call.started_at,
        ms=call.ms,
        messages=call.messages,
        input_tokens=call.input_tokens,
        cached_tokens=call.cached_tokens,
        output_tokens=call.output_tokens,
        is_estimate=call.is_estimate,
        usd=as_dollars(call.cost),
    )


def _spent(item: Spent) -> SpentItem:
    calls = item.calls
    good = [call for call in calls if call.result == "ok"]
    shown = (good or calls)[-1]
    failed = {call.model for call in calls if call.result not in ("ok", "stopped")}
    return SpentItem(
        chat_id=item.chat_id,
        title=item.title,
        assistant=shown.assistant,
        started_at=calls[0].started_at,
        model=shown.model,
        is_fallback=bool(good and failed) and shown.model not in failed,
        usd=as_dollars(sum(call.cost for call in calls)),
        calls=[_call(call) for call in calls],
    )


def _total(total: Total) -> TotalItem:
    return TotalItem(
        usd=as_dollars(total.cost),
        replies=total.replies,
        calls=total.calls,
        failed_calls=total.failed_calls,
        failed_usd=as_dollars(total.failed_cost),
    )


def _group(group: Group) -> GroupItem:
    return GroupItem(
        name=group.name,
        instructions=group.instructions,
        usd=as_dollars(group.cost),
        calls=group.calls,
        failed_calls=group.failed_calls,
        input_tokens=group.input_tokens,
        output_tokens=group.output_tokens,
    )
