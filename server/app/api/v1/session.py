"""Routes for signing in and staying signed in."""

from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.dependencies import CurrentSession, Signer
from app.core.sessions import Session
from app.schemas.session import LinkSignInRequest, SessionResponse, SignInRequest

# Signing in is the only part of the API that works without a session.
sign_in_router = APIRouter(tags=["session"])
router = APIRouter(tags=["session"])


def _describe(session: Session) -> SessionResponse:
    seconds = int((session.expires_at - datetime.now(UTC)).total_seconds())
    return SessionResponse(
        access_token=session.token.get_secret_value(), expires_in=max(seconds, 0)
    )


@sign_in_router.post("/session")
async def sign_in(body: SignInRequest, signer: Signer) -> SessionResponse:
    """Exchange the API token for a session."""
    return _describe(signer.sign_in(body.api_token.get_secret_value()))


@sign_in_router.post("/session/link")
async def sign_in_with_link(body: LinkSignInRequest, signer: Signer) -> SessionResponse:
    """Exchange the code from a sign-in link for a session. Each code works once."""
    return _describe(signer.sign_in_with_link(body.code.get_secret_value()))


@router.post("/session/renew")
async def renew_session(session: CurrentSession, signer: Signer) -> SessionResponse:
    """Exchange a session that has not ended for a newer one."""
    return _describe(signer.renew(session))
