"""One shape for every error, with messages that are safe to show."""

from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SerializeAsAny
from starlette.exceptions import HTTPException

from app.core.errors import LumiError
from app.core.observability import current_run_id
from app.core.records import Record, RecordError
from app.core.sessions import LinkRejectedError, SessionExpiredError, SessionRejectedError
from app.core.settings import SettingsError
from app.repositories.records import ChangedElsewhereError, NotFoundError


class ErrorCode(StrEnum):
    """Fixed names, so that a program can tell errors apart without reading the message."""

    TOKEN_REJECTED = "token_rejected"
    SESSION_EXPIRED = "session_expired"
    LINK_REJECTED = "link_rejected"
    NOT_FOUND = "not_found"
    CHANGED_ELSEWHERE = "changed_elsewhere"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    INVALID_INPUT = "invalid_input"
    REFUSED = "refused"
    TIMED_OUT = "timed_out"
    INTERNAL = "internal"


class FieldProblem(BaseModel):
    field: str
    message: str


class Conflict(BaseModel):
    """What the user needs to decide between two changes to the same record."""

    mine: SerializeAsAny[Record]
    theirs: SerializeAsAny[Record]
    fields: list[str]
    """The fields that both sides changed."""
    combined: SerializeAsAny[Record] | None
    """A suggestion. It is not saved."""
    lines_to_check: list[int]
    """The lines of the combined text that both sides changed, counted from 1."""


class ErrorBody(BaseModel):
    code: ErrorCode
    message: str
    fields: list[FieldProblem] = []
    run_id: str | None = None
    conflict: Conflict | None = None
    """Only with the code changed_elsewhere."""


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(LumiError):
    """An error with its own HTTP status."""

    def __init__(self, status: int, code: ErrorCode, message: str) -> None:
        self.status = status
        self.code = code
        super().__init__(message)


def error_response(
    status: int,
    code: ErrorCode,
    message: str,
    fields: list[FieldProblem] | None = None,
    run_id: str | None = None,
    conflict: Conflict | None = None,
) -> JSONResponse:
    body = ErrorBody(
        code=code,
        message=message,
        fields=fields or [],
        run_id=run_id or current_run_id(),
        conflict=conflict,
    )
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"error": body.model_dump(mode="json")}, status, headers)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status, error.code, str(error))

    @app.exception_handler(SessionRejectedError)
    async def session_rejected(_: Request, error: SessionRejectedError) -> JSONResponse:
        return error_response(401, ErrorCode.TOKEN_REJECTED, str(error))

    @app.exception_handler(SessionExpiredError)
    async def session_expired(_: Request, error: SessionExpiredError) -> JSONResponse:
        return error_response(401, ErrorCode.SESSION_EXPIRED, str(error))

    @app.exception_handler(LinkRejectedError)
    async def link_rejected(_: Request, error: LinkRejectedError) -> JSONResponse:
        return error_response(401, ErrorCode.LINK_REJECTED, str(error))

    @app.exception_handler(SettingsError)
    async def settings_error(_: Request, error: SettingsError) -> JSONResponse:
        fields = [
            FieldProblem(field=problem.setting, message=problem.reason or problem.message)
            for problem in error.problems
        ]
        return error_response(422, ErrorCode.INVALID_INPUT, "Nothing was saved.", fields)

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, error: NotFoundError) -> JSONResponse:
        return error_response(404, ErrorCode.NOT_FOUND, str(error))

    @app.exception_handler(RecordError)
    async def record_error(_: Request, error: RecordError) -> JSONResponse:
        if not error.fields:
            return error_response(400, ErrorCode.REFUSED, str(error))
        fields = [FieldProblem(field=name, message=text) for name, text in error.fields.items()]
        return error_response(422, ErrorCode.INVALID_INPUT, "Nothing was saved.", fields)

    @app.exception_handler(ChangedElsewhereError)
    async def changed_elsewhere(_: Request, error: ChangedElsewhereError) -> JSONResponse:
        combined, lines = error.suggest() or (None, [])
        conflict = Conflict(
            mine=error.mine,
            theirs=error.theirs,
            fields=error.fields,
            combined=combined,
            lines_to_check=lines,
        )
        code = ErrorCode.CHANGED_ELSEWHERE
        return error_response(409, code, str(error), conflict=conflict)

    @app.exception_handler(LumiError)
    async def lumi_error(_: Request, error: LumiError) -> JSONResponse:
        return error_response(400, ErrorCode.REFUSED, str(error))

    @app.exception_handler(RequestValidationError)
    async def input_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # The library's error also holds what the user sent, so only the reason is passed on.
        fields = [
            FieldProblem(
                field=".".join(map(str, item["loc"][1:])),
                message=item["msg"].removeprefix("Value error, "),
            )
            for item in error.errors()
        ]
        message = "The request is not in the right form."
        return error_response(422, ErrorCode.INVALID_INPUT, message, fields)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 404:
            return error_response(404, ErrorCode.NOT_FOUND, "There is nothing at this address.")
        if error.status_code == 405:
            message = "This address does not support that action."
            return error_response(405, ErrorCode.METHOD_NOT_ALLOWED, message)
        message = "The request could not be handled."
        return error_response(error.status_code, ErrorCode.REFUSED, message)
