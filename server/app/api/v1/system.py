"""Routes for status and settings."""

from fastapi import APIRouter, Request

from app.api.dependencies import Store
from app.schemas.system import SettingsChange, SettingsResponse, StatusResponse
from app.services.gateway import Gateway
from app.services.settings import change_settings, list_settings

router = APIRouter(tags=["system"])

# These routes are async so that the time limit can stop them. A normal function runs in a thread,
# and a thread cannot be stopped.


@router.get("/status")
async def read_status(request: Request, store: Store) -> StatusResponse:
    """Check the token and report anything that needs the user's attention."""
    gateway: Gateway = request.app.state.gateway
    key_problem = await gateway.key_problem()
    return StatusResponse(
        version=request.app.version,
        llm_key_present=bool(gateway.keys.ready()),
        llm_key_problem=key_problem,
        settings_problem=store.problem,
        waiting_for_restart=store.waiting_for_restart,
    )


@router.get("/settings")
async def read_settings(store: Store) -> SettingsResponse:
    """List every setting with its value, source and when a change applies."""
    return SettingsResponse(settings=list_settings(store))


@router.patch("/settings")
async def update_settings(body: SettingsChange, store: Store) -> SettingsResponse:
    """Change one or more settings. If one is wrong, none are saved."""
    change_settings(store, body.changes)
    return SettingsResponse(settings=list_settings(store))
