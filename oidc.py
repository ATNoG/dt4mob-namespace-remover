import asyncio
import logging
from datetime import datetime, timedelta, timezone

import aiohttp
from pydantic import BaseModel

from settings import settings

logger = logging.getLogger(__name__)


class Tokens(BaseModel):
    access: str
    refresh: str
    expiry: datetime


def _endpoint(name: str) -> str:
    return (
        f"{settings.base_url}/auth/realms/{settings.oidc.realm}"
        f"/protocol/openid-connect/{name}"
    )


async def _request_tokens(
    data: dict[str, str], fallback_refresh: str | None = None
) -> Tokens | None:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(_endpoint("token"), data=data) as response:
                response.raise_for_status()
                jason = await response.json()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        logger.error(f"failed to acquire tokens with error: {e}")
        return None

    try:
        refresh = jason.get("refresh_token") or fallback_refresh
        if not refresh:
            raise ValueError("no refresh_token in the response")
        return Tokens(
            access=jason["access_token"],
            refresh=refresh,
            expiry=datetime.now(timezone.utc)
            + timedelta(seconds=int(jason["expires_in"])),
        )
    except (KeyError, TypeError, ValueError) as e:
        logger.error(f"unexpected token response from the identity provider: {e!r}")
        return None


async def get_tokens() -> Tokens | None:
    data = {
        "grant_type": "password",
        "username": settings.oidc.username,
        "password": settings.oidc.password,
        "client_id": settings.oidc.client_id,
        "scope": settings.oidc.scope,
    }
    return await _request_tokens(data)


async def refresh_token(refresh_token: str) -> Tokens | None:
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": settings.oidc.client_id,
        "scope": settings.oidc.scope,
    }
    return await _request_tokens(data, fallback_refresh=refresh_token)


async def revoke_tokens(refresh_token: str) -> None:
    """End the OIDC session (best effort), invalidating the refresh token."""
    data = {"client_id": settings.oidc.client_id, "refresh_token": refresh_token}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(_endpoint("logout"), data=data) as response:
                response.raise_for_status()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        logger.warning(f"failed to end the OIDC session: {e}")


class Auth:
    """Keeps the OIDC tokens and the access token of a Ditto session up to date."""

    # Refresh the access token when it has less than this left before expiring.
    MARGIN = timedelta(seconds=30)

    def __init__(self, tokens: Tokens):
        self.tokens = tokens

    @classmethod
    async def login(cls) -> "Auth | None":
        """Authenticate with the configured credentials (password grant)."""
        tokens = await get_tokens()
        return cls(tokens) if tokens else None

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tokens.access}"}

    async def ensure_fresh(self, session: aiohttp.ClientSession) -> bool:
        """Refresh the access token if it is about to expire.

        The new token is set on the session. Returns False if it could not be renewed.
        """
        if datetime.now(timezone.utc) + self.MARGIN < self.tokens.expiry:
            return True

        logger.warning("The token is about to expire. Renewing the token")
        new_tokens = await refresh_token(self.tokens.refresh)
        if not new_tokens:
            logger.error("Could not renew the token")
            return False

        self.tokens = new_tokens
        session.headers.update(self.headers)
        return True

    async def logout(self) -> None:
        """End the OIDC session (best effort)."""
        await revoke_tokens(self.tokens.refresh)
