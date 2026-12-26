"""Builds the web application."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_offline import FastAPIOffline
from pydantic import SecretStr

from app.api.dependencies import require_session
from app.api.errors import ErrorResponse, add_error_handlers
from app.api.requests import RUN_ID_HEADER, RequestMiddleware
from app.api.v1 import session, system
from app.core.sessions import SessionSigner
from app.core.settings import SettingsStore
from app.services.settings import follow_settings_file


def create_app(store: SettingsStore, api_token: SecretStr, llm_key_present: bool) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        follower = asyncio.create_task(follow_settings_file(store))
        yield
        follower.cancel()

    # The normal FastAPI documentation page loads its files from the internet. This one does not.
    app = FastAPIOffline(title="Lumi", version="0.1.0", redoc_url=None, lifespan=lifespan)
    app.state.settings_store = store
    app.state.session_signer = SessionSigner(api_token)
    app.state.llm_key_present = llm_key_present

    add_error_handlers(app)
    app.add_middleware(RequestMiddleware, store=store)
    # Added last so that it runs first. The browser can then read error answers too.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(store.current.allowed_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=[RUN_ID_HEADER],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Report that the server is running. Needs no token."""
        return {"status": "ok"}

    v1 = APIRouter(
        prefix="/api/v1",
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    v1.include_router(session.sign_in_router)
    for router in (session.router, system.router):
        v1.include_router(router, dependencies=[Depends(require_session)])
    app.include_router(v1)
    return app
