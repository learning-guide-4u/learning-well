"""Routes for approvals, rules, the log, alerts, privacy, export and erasing."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.dependencies import Files, Leave, Models, Protection, Records, Store
from app.api.errors import ApiError, ErrorCode
from app.core.rules import AREAS, OWN_NAMES, WHO, pattern_problem
from app.core.settings import Source
from app.repositories.records import NotFoundError
from app.repositories.safety import Operation, Status
from app.schemas.safety import (
    AccessItem,
    AlertItem,
    AlertsResponse,
    ChangeItem,
    CheckResponse,
    CountsResponse,
    DecideRequest,
    EraseRequest,
    EraseResponse,
    HiddenItem,
    LogItem,
    LogQuery,
    LogResponse,
    OperationItem,
    OperationsResponse,
    OverviewResponse,
    PlaceRequest,
    PlaceResponse,
    PreviewResponse,
    RevealResponse,
    RuleItem,
    RulesRequest,
    RulesResponse,
    SentItem,
    SentResponse,
    TestRequest,
    TestResponse,
)
from app.services.leaving import WORD

router = APIRouter(tags=["safety"])

RISKS: dict[str, Literal["low", "medium", "high"]] = {
    "read": "low", "write": "low", "spend": "medium", "delete": "medium", "use": "medium",
    "send": "high", "approve": "low",
}  # fmt: skip


@router.get("/safety")
async def read_overview(safety: Protection, store: Store) -> OverviewResponse:
    """Say whether something waits for the user, and whether the dry run is on."""
    return OverviewResponse(
        **await safety.overview(), dry_run=store.current.dry_run, names=safety.names()
    )


# Approvals


@router.get("/approvals")
async def list_approvals(
    safety: Protection,
    status: Annotated[list[Status], Query()] = [],  # noqa: B006
    id: Annotated[list[UUID], Query(max_length=200)] = [],  # noqa: B006
) -> OperationsResponse:
    """List what waits, what a dry run has shown, or what was done. Or name single ones."""
    if id:
        return OperationsResponse(items=as_items(await safety.store.many(id)))
    chosen = status or ["waiting"]
    return OperationsResponse(items=as_items(await safety.store.operations(chosen)))


@router.post("/approvals")
async def decide_approvals(body: DecideRequest, safety: Protection) -> OperationsResponse:
    """Say yes or no. With a yes, Lumi does it now, and exactly as it was shown."""
    decided = await (safety.approve if body.decision == "approve" else safety.deny)(body.ids)
    return OperationsResponse(items=as_items(decided))


@router.get("/approvals/{operation_id}/preview")
async def preview_approval(operation_id: UUID, safety: Protection) -> PreviewResponse:
    """Show what would change, without doing it."""
    operation = await safety.store.get(operation_id)
    if operation is None:
        raise NotFoundError("This question is no longer known.")
    changes, problem = await safety.preview(operation)
    return PreviewResponse(changes=[ChangeItem(**item) for item in changes], problem=problem)


@router.post("/approvals/{operation_id}/undo")
async def undo_operation(operation_id: UUID, safety: Protection) -> OperationsResponse:
    """Take back what an assistant did, unless it was changed again since."""
    await safety.undo(operation_id)
    return OperationsResponse(items=as_items(await safety.store.many([operation_id])))


def as_items(found: list[Operation]) -> list[OperationItem]:
    return [
        OperationItem.model_validate(
            {
                **vars(item),
                "deed": item.deed,
                "risk": RISKS.get(item.deed, "medium"),
                "can_undo": item.status == "done" and bool(item.made),
            }
        )
        for item in found
    ]


# Rules


@router.get("/rules")
async def read_rules(safety: Protection, store: Store, files: Files) -> RulesResponse:
    folders = [f"{item.path}\\*" for item, _ in await files.folders()]
    used = {rule.number for rule in store.current.rules} | await safety.store.rule_numbers()
    return RulesResponse(
        next_number=max(used, default=0) + 1,
        rules=[RuleItem.model_validate(rule) for rule in store.current.rules],
        who=WHO | OWN_NAMES,
        areas=AREAS,
        folders=folders,
        changed_at=await safety.store.last_change(),
        locked=store.sources["rules"] in (Source.ENVIRONMENT, Source.COMMAND_LINE),
    )


@router.put("/rules")
async def save_rules(
    body: RulesRequest, safety: Protection, store: Store, files: Files
) -> RulesResponse:
    """Replace all rules. If one is wrong, none is saved."""
    store.update({"rules": [rule.model_dump(mode="json") for rule in body.rules]})
    await safety.saved()
    return await read_rules(safety, store, files)


@router.post("/rules/check")
async def check_place(body: PlaceRequest) -> PlaceResponse:
    """Say what is wrong with a place while the user types it."""
    where = body.where.strip().replace("/", "\\") or "*"
    return PlaceResponse(
        problem=pattern_problem(where.lower() if where.lower() in AREAS else where)
    )


@router.post("/rules/test")
async def test_rules(body: TestRequest, store: Store, safety: Protection) -> TestResponse:
    """Ask the rules about a sample action. Nothing is done."""
    if body.who not in WHO | OWN_NAMES:
        raise ApiError(400, ErrorCode.REFUSED, "Lumi has no assistant with this name.")
    rules = store.current.rules if body.rules is None else body.rules
    place = body.place.strip().replace("/", "\\") or "*"
    verdict = safety.ask_rules(body.who, body.action, place, rules)
    return TestResponse(decision=verdict.decision, rule=verdict.rule, why=verdict.why)


# The log


@router.get("/audit")
async def list_log(query: Annotated[LogQuery, Query()], safety: Protection) -> LogResponse:
    """List what the assistants did and why, the newest first. `before` gives the next page."""
    lines, total = await safety.store.lines(
        query.q, query.who, query.decision, query.since, query.until, query.before, query.limit
    )
    return LogResponse(items=[LogItem.model_validate(line) for line in lines], total=total)


@router.post("/audit/verify")
async def verify_log(safety: Protection) -> CheckResponse:
    """Work out all seals again, and compare them."""
    return CheckResponse.model_validate(await safety.store.check(safety.head()))


@router.get("/audit/export")
async def export_log(leaving: Leave) -> Response:
    """Return the log as a file that somebody else can check with `verify-log`."""
    text = json.dumps(await leaving.log(), ensure_ascii=False, indent=1)
    return Response(text, media_type="application/json", headers=_as_file("lumi-audit-log.json"))


# Privacy


@router.get("/privacy/sent")
async def list_sent(
    gateway: Models,
    store: Store,
    safety: Protection,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> SentResponse:
    """List what left the computer, exactly as the models saw it."""
    found, total = await gateway.usage.sent(offset, limit)
    items = [
        SentItem(
            id=sent.call.id,
            at=sent.call.started_at,
            assistant=sent.call.assistant,
            model=sent.call.model,
            chat_id=sent.chat_id,
            text=sent.question[:2000],
            hidden=len(await safety.behind(sent)),
        )
        for sent in found
    ]
    verdict = safety.ask_rules("you", "reveal", "*")
    return SentResponse(
        items=items,
        total=total,
        is_on=store.current.hide_personal,
        may_show=verdict.decision,
        why=verdict.why,
    )


@router.post("/privacy/sent/{call_id}/reveal")
async def reveal(call_id: UUID, safety: Protection, confirm: bool = False) -> RevealResponse:
    """Show what is behind the labels, if a rule allows it."""
    text, details = await safety.reveal(call_id, confirm)
    return RevealResponse(
        text=text[:4000],
        details=[HiddenItem(label=d.label, kind=d.kind, value=d.value) for d in details],
    )


@router.get("/alerts")
async def list_alerts(safety: Protection) -> AlertsResponse:
    week = datetime.now().astimezone().date() - timedelta(days=7)
    return AlertsResponse(
        items=[AlertItem.model_validate(alert) for alert in await safety.store.alerts()],
        files=[
            AccessItem(day=date.fromisoformat(day), who=who, files=files, blocked=blocked)
            for day, who, files, blocked in await safety.store.access(week)
        ],
    )


@router.post("/alerts/{alert_id}/seen", status_code=204)
async def see_alert(alert_id: str, safety: Protection) -> None:
    await safety.store.seen(alert_id, datetime.now(UTC))
    await safety.tell()


# Leaving


@router.get("/export")
async def export_everything(leaving: Leave) -> FileResponse:
    """Return a zip file with everything. Lumi keeps no copy of it."""
    file = await leaving.export()
    name = f"lumi-export-{datetime.now().astimezone():%Y-%m-%d}.zip"
    return FileResponse(
        file, media_type="application/zip", filename=name, background=BackgroundTask(file.unlink)
    )


@router.get("/erase")
async def count_everything(leaving: Leave) -> CountsResponse:
    """Say what would go, and which word confirms it."""
    return CountsResponse(counts=await leaving.counts(), word=WORD)


@router.post("/erase")
async def erase_everything(body: EraseRequest, leaving: Leave) -> EraseResponse:
    """Erase everything for good, with all copies, and check that nothing is left."""
    if body.word != WORD:
        raise ApiError(400, ErrorCode.REFUSED, f"Type {WORD} to confirm. Nothing was erased.")
    # Half of it would be worse than nothing, so it goes on if the window is closed meanwhile.
    return EraseResponse.model_validate(await leaving.erase_safely())


@router.delete("/trash", status_code=204)
async def empty_trash(records: Records, safety: Protection) -> None:
    """Remove everything in the trash for good, with its history and from the backups."""
    count = await records.empty_trash(datetime.now(UTC) + timedelta(seconds=1))
    await safety.note("delete", f"Removed {count} items from the trash for good", "allowed")


@router.delete("/trash/{record_id}", status_code=204)
async def remove_for_good(record_id: UUID, records: Records, safety: Protection) -> None:
    """Remove one item in the trash for good."""
    later = datetime.now(UTC) + timedelta(seconds=1)
    if not await records.empty_trash(later, record_id):
        raise NotFoundError("This is not in the trash.")
    await safety.note("delete", "Removed 1 item from the trash for good", "allowed")


def _as_file(name: str) -> dict[str, Any]:
    return {"Content-Disposition": f'attachment; filename="{name}"'}
