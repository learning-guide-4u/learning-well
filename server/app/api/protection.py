"""Decides whether a request may come in at all, before any other code sees it.

Lumi listens on this computer only. These checks are for what can still reach it: a website that is
open in the browser, a script that sends far too much, and a tool that uses an old API version.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from time import monotonic

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Scope

from app.api.errors import ErrorCode, error_response
from app.core.errors import LumiError
from app.core.sessions import SessionSigner
from app.core.settings import SettingsStore

MOST_BODY_BYTES = 5_000_000
# An old version of the API works at least this long after a new one has come.
SHORTEST_NOTICE = timedelta(days=183)

_LOCAL_HOST = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?", re.IGNORECASE)
_VERSION = re.compile(r"/api/(v\d+)(?:/|$)")


@dataclass(frozen=True)
class ApiVersion:
    """One version of the API. docs/development.md explains when a new one is needed."""

    name: str
    replaced_by: str | None = None
    replaced_on: date | None = None
    ends_on: date | None = None

    def __post_init__(self) -> None:
        if self.replaced_on and self.ends_on and self.ends_on < self.replaced_on + SHORTEST_NOTICE:
            raise ValueError("An old version must work for at least six months")

    @property
    def headers(self) -> dict[str, str]:
        """What each answer of an old version says, in the standard headers for this."""
        if not (self.replaced_by and self.replaced_on and self.ends_on):
            return {}
        end = datetime.combine(self.ends_on, time(), UTC)
        return {
            "Deprecation": f"@{int(datetime.combine(self.replaced_on, time(), UTC).timestamp())}",
            "Sunset": end.strftime("%a, %d %b %Y %H:%M:%S GMT"),
            "Link": f'</api/{self.replaced_by}>; rel="successor-version"',
        }


VERSIONS = [ApiVersion("v1")]


@dataclass
class _Allowance:
    """Like a jar of coins. Each request takes one, and new ones drop in at a steady pace."""

    most: int
    per_second: float
    left: float = field(init=False)
    counted_at: float = field(init=False)

    def __post_init__(self) -> None:
        self.left, self.counted_at = self.most, monotonic()

    def take(self) -> bool:
        """Take one, or return False if there is none."""
        now = monotonic()
        self.left = min(self.most, self.left + (now - self.counted_at) * self.per_second)
        self.counted_at = now
        if self.left < 1:
            return False
        self.left -= 1
        return True

    @property
    def is_full(self) -> bool:
        return self.left + (monotonic() - self.counted_at) * self.per_second >= self.most


class Guard:
    def __init__(self, store: SettingsStore, signer: SessionSigner) -> None:
        self._origins = store.current.allowed_origins
        self._signer = signer
        self._allowances: dict[datetime, _Allowance] = {}
        # Everybody without a session shares one, so nobody can try many tokens.
        self._strangers = _Allowance(most=60, per_second=1)

    def refuse(self, scope: Scope, is_api: bool) -> JSONResponse | None:
        """Return the answer for a request that may not come in, or None if it may."""
        headers = Headers(scope=scope)
        refusal = self._refuse_address(headers)
        if refusal or not is_api:
            return refusal
        return (
            self._refuse_version(scope["path"])
            or self._refuse_size(headers)
            or self._refuse_pace(headers)
        )

    def _refuse_address(self, headers: Headers) -> JSONResponse | None:
        """Refuse a request that was not meant for Lumi, or that another website sends.

        A website can point its own name at 127.0.0.1. The browser then sends the name of that
        website as the host, which shows the trick.
        """
        hosts = headers.getlist("host")
        is_local = len(hosts) == 1 and _LOCAL_HOST.fullmatch(hosts[0])
        origin = headers.get("origin")
        if is_local and (origin in (None, f"http://{hosts[0]}") or origin in self._origins):
            return None
        message = "Lumi only answers programs on this computer, at 127.0.0.1 or localhost."
        return error_response(403, ErrorCode.WRONG_ADDRESS, message)

    def _refuse_version(self, path: str) -> JSONResponse | None:
        found = _VERSION.match(path)
        if not found:
            return None
        version = find_version(path)
        if version is None:
            names = ", ".join(version.name for version in VERSIONS)
            message = f"There is no version {found[1][:10]} of the API. Use {names}."
            return error_response(404, ErrorCode.NOT_FOUND, message)
        if version.ends_on and datetime.now(UTC).date() >= version.ends_on:
            message = f"Version {version.name} of the API has ended. Use {version.replaced_by}."
            return error_response(410, ErrorCode.VERSION_ENDED, message, headers=version.headers)
        return None

    def _refuse_size(self, headers: Headers) -> JSONResponse | None:
        if "transfer-encoding" in headers:
            message = "Send the length of the request in the Content-Length header."
            return error_response(411, ErrorCode.REFUSED, message)
        length = headers.get("content-length", "0")
        if length.isdecimal() and int(length[:20]) <= MOST_BODY_BYTES:
            return None
        most = MOST_BODY_BYTES // 1_000_000
        message = f"This is too large. Lumi accepts up to {most} MB at once. Nothing was saved."
        return error_response(413, ErrorCode.TOO_LARGE, message)

    def _refuse_pace(self, headers: Headers) -> JSONResponse | None:
        if self._allowance(headers).take():
            return None
        message = "Too many requests at once. This one was not carried out. Try again in a second."
        wait = {"Retry-After": "1"}
        return error_response(429, ErrorCode.TOO_MANY_REQUESTS, message, headers=wait)

    def _allowance(self, headers: Headers) -> _Allowance:
        """Each sign-in has its own, so a busy script does not slow down the browser."""
        try:
            token = headers.get("authorization", "").removeprefix("Bearer ")
            signed_in_at = self._signer.check(token).signed_in_at
        except LumiError:
            return self._strangers
        if signed_in_at not in self._allowances:
            # A full one is as good as a new one, so it does not have to be kept.
            self._allowances = {k: v for k, v in self._allowances.items() if not v.is_full}
            self._allowances[signed_in_at] = _Allowance(most=200, per_second=20)
        return self._allowances[signed_in_at]


def find_version(path: str) -> ApiVersion | None:
    found = _VERSION.match(path)
    return next((v for v in VERSIONS if found and v.name == found[1]), None)
