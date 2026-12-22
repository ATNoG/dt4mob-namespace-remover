import aiohttp

from oidc import Auth
from settings import settings


def open_session(auth: Auth) -> aiohttp.ClientSession:
    """HTTP session for the Eclipse Ditto API, authenticated with the access token."""
    return aiohttp.ClientSession(
        base_url=settings.base_url + "/api/2/", headers=auth.headers
    )
