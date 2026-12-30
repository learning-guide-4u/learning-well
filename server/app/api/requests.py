"""Handles what every API request needs: a check, a record, a time limit and a safe answer."""

import asyncio
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import ErrorCode, error_response
from app.api.protection import Guard, find_version
from app.core.observability import recorder
from app.core.settings import SettingsStore

API_PREFIX = "/api/"
SLOW_PATHS = ("/api/v1/export", "/api/v1/erase")
SLOW_SECONDS = 900
"""Copying or erasing everything takes as long as it takes."""
RUN_ID_HEADER = "X-Run-Id"
PRIVATE = ((b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"))
"""The browser must not keep a copy on the disk, where erasing would not find it, and must not guess
that an answer is a page or a script."""

logger = logging.getLogger(__name__)


def _describe_action(scope: Scope) -> str:
    """Name the function that answered, because the address itself can hold private text."""
    endpoint = scope.get("endpoint")
    if endpoint is None:
        return "unknown"
    return f"{endpoint.__module__.removeprefix('app.api.')}.{endpoint.__name__}"


class RequestMiddleware:
    """Record each API request as one run, and stop it if it takes too long to answer."""

    def __init__(self, app: ASGIApp, store: SettingsStore, guard: Guard) -> None:
        self._app = app
        self._guard = guard
        self._store = store

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        # Refused requests are not recorded. Thousands of them could otherwise fill the disk.
        is_api = scope["path"].startswith(API_PREFIX)
        refusal = self._guard.refuse(scope, is_api)
        if refusal or not is_api:
            await (refusal or self._app)(scope, receive, send)
            return

        seconds = self._store.current.request_timeout_seconds
        if scope["path"] in SLOW_PATHS:
            seconds = SLOW_SECONDS
        limit = asyncio.timeout(seconds)
        status: int | None = None
        run_id = ""
        version = find_version(scope["path"])
        notice = version.headers.items() if version else ()

        async def send_and_note(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                limit.reschedule(None)  # The limit is for the start of the answer only.
                message["headers"] = [
                    *(pair for pair in message.get("headers", []) if pair[0] != b"cache-control"),
                    *PRIVATE,
                    (RUN_ID_HEADER.lower().encode(), run_id.encode()),
                    *((name.lower().encode(), value.encode()) for name, value in notice),
                ]
            await send(message)

        try:
            with recorder.run("request", method=scope["method"]) as run:
                run_id = str(run.run_id)
                try:
                    async with limit:
                        await self._app(scope, receive, send_and_note)
                except Exception as error:
                    if limit.expired():
                        logger.warning("A request took longer than %d seconds", seconds)
                    else:
                        logger.error("A request failed", exc_info=error)
                    raise
                finally:
                    run.add(action=_describe_action(scope))
                    if status is not None:
                        run.add(http_status=status)
        except Exception:
            if status is not None:
                raise  # Part of the answer is already sent, so the connection must be cut.
            if limit.expired():
                message = f"This took longer than {seconds} seconds, so Lumi stopped waiting."
                answer = error_response(504, ErrorCode.TIMED_OUT, message, run_id=run_id)
            else:
                message = "Something went wrong in Lumi. The log has the details."
                answer = error_response(500, ErrorCode.INTERNAL, message, run_id=run_id)
            answer.headers[RUN_ID_HEADER] = run_id
            await answer(scope, receive, send)
