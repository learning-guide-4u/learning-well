"""Signs and checks sessions. A session is a signed token (JWT) that proves an earlier sign-in.

The API token is used only to sign in. After that, each request carries a session, which ends by
itself. Sessions are not stored. The signature shows that Lumi made them.

The "open" command signs in without typing the API token. It puts a code in a link, and the code
works once and only for a minute.
"""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from pydantic import SecretStr

from app.core.errors import LumiError

ALGORITHM = "HS256"
ISSUER = "lumi"
SESSION_LENGTH = timedelta(hours=24)
# Renewing a session cannot make it last longer than this after signing in.
LONGEST_SESSION = timedelta(days=7)
LINK_LENGTH = timedelta(minutes=1)


class SessionRejectedError(LumiError):
    """The token or session is missing, wrong or changed."""


class SessionExpiredError(LumiError):
    """The session was real, but its time is over."""


class LinkRejectedError(LumiError):
    """The code from a sign-in link is wrong, too old or already used."""


@dataclass(frozen=True)
class Session:
    token: SecretStr
    signed_in_at: datetime
    expires_at: datetime


class SessionSigner:
    def __init__(self, api_token: SecretStr) -> None:
        self._api_token = api_token.get_secret_value().encode()
        # The key comes from the API token, so sessions survive a restart, and a new API token ends
        # them all. The API token cannot be worked out from the key.
        self._key = self._make_key(b"lumi session key, version 1")
        # Links have their own key, so a link code never works as a session.
        self._link_key = self._make_key(b"lumi link key, version 1")
        self._used_links: dict[str, datetime] = {}

    def sign_in(self, api_token: str) -> Session:
        # compare_digest takes the same time for every wrong token, so timing gives no hints.
        if not hmac.compare_digest(api_token.encode(), self._api_token):
            raise SessionRejectedError("The access token is wrong.")
        return self._sign(_now())

    def check(self, token: str) -> Session:
        """Return the session if Lumi signed it and it has not ended."""
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],  # Never trust the algorithm that the token names.
                issuer=ISSUER,
                # "iat" is not compared with the clock, which the computer may set back a little.
                options={"require": ["exp", "iss", "auth_time"], "verify_iat": False},
            )
        except jwt.ExpiredSignatureError:
            raise SessionExpiredError("The session has ended. Sign in again.") from None
        except jwt.InvalidTokenError:
            # "from None" because the original error may repeat a part of the token.
            raise SessionRejectedError("The session is missing or wrong. Sign in first.") from None
        return Session(
            token=SecretStr(token),
            signed_in_at=datetime.fromtimestamp(claims["auth_time"], UTC),
            expires_at=datetime.fromtimestamp(claims["exp"], UTC),
        )

    def renew(self, session: Session) -> Session:
        return self._sign(session.signed_in_at)

    def create_link_code(self) -> str:
        claims = {"iss": ISSUER, "exp": _now() + LINK_LENGTH, "jti": str(uuid4())}
        return jwt.encode(claims, self._link_key, algorithm=ALGORITHM)

    def sign_in_with_link(self, code: str) -> Session:
        """Accept the code from a sign-in link once."""
        now = _now()
        self._used_links = {used: end for used, end in self._used_links.items() if end > now}
        try:
            claims = jwt.decode(
                code,
                self._link_key,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                options={"require": ["exp", "iss", "jti"]},
            )
        except jwt.InvalidTokenError:
            claims = None
        if claims is None or claims["jti"] in self._used_links:
            raise LinkRejectedError("This sign-in link was already used or is too old.")
        self._used_links[claims["jti"]] = datetime.fromtimestamp(claims["exp"], UTC)
        return self._sign(now)

    def _make_key(self, purpose: bytes) -> bytes:
        return hmac.digest(self._api_token, purpose, hashlib.sha256)

    def _sign(self, signed_in_at: datetime) -> Session:
        now = _now()
        expires_at = min(now + SESSION_LENGTH, signed_in_at + LONGEST_SESSION)
        claims = {
            "iss": ISSUER,
            "iat": now,
            "exp": expires_at,
            "auth_time": int(signed_in_at.timestamp()),
        }
        token = jwt.encode(claims, self._key, algorithm=ALGORITHM)
        return Session(SecretStr(token), signed_in_at, expires_at)


def _now() -> datetime:
    return datetime.now(UTC)
