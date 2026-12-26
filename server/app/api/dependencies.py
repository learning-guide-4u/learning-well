"""What the routes share: the access check and the settings store."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.sessions import Session, SessionSigner
from app.core.settings import SettingsStore

_bearer = HTTPBearer(auto_error=False, description="The access_token from POST /api/v1/session")


def get_signer(request: Request) -> SessionSigner:
    signer: SessionSigner = request.app.state.session_signer
    return signer


Signer = Annotated[SessionSigner, Depends(get_signer)]


def require_session(
    signer: Signer, sent: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Session:
    """Refuse the request unless it carries a session that Lumi signed and that has not ended."""
    return signer.check(sent.credentials if sent else "")


CurrentSession = Annotated[Session, Depends(require_session)]


def get_settings_store(request: Request) -> SettingsStore:
    store: SettingsStore = request.app.state.settings_store
    return store


Store = Annotated[SettingsStore, Depends(get_settings_store)]
