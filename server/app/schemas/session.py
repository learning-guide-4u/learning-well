"""Request and response shapes for signing in."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class SignInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_token: SecretStr = Field(max_length=1000)
    """The value of LUMI_API_TOKEN in the .env file."""


class LinkSignInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr = Field(max_length=1000)
    """The code from the link that the open command makes."""


class SessionResponse(BaseModel):
    access_token: str
    """Send this with every other request, as "Authorization: Bearer <access_token>"."""
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    """Seconds until the session ends."""
