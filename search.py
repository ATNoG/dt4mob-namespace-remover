import asyncio
import logging
from typing import List

from aiohttp import ClientError, ClientSession
from pydantic import BaseModel

from oidc import Auth

logger = logging.getLogger(__name__)


class SearchResponse(BaseModel):
    things: List[str]
    cursor: str | None


async def get_things(
    session: ClientSession,
    namespaces: List[str] | None = None,
    query: str | None = None,
    cursor: str | None = None,
) -> SearchResponse | None:
    data: dict[str, str] = {}
    data["fields"] = "thingId"
    if namespaces:
        data["namespaces"] = ",".join(namespaces)
    if query:
        data["filter"] = query
    if cursor:
        data["option"] = f"cursor({cursor})"

    try:
        async with session.post("search/things", data=data) as resp:
            resp.raise_for_status()
            jason = await resp.json()
    except (ClientError, asyncio.TimeoutError) as e:
        logger.error(f"failed to search things with error: {e}")
        return None

    things = [thing.get("thingId") for thing in jason.get("items", [])]
    return SearchResponse(things=things, cursor=jason.get("cursor", None))


async def find_things(
    session: ClientSession,
    auth: Auth,
    namespaces: List[str],
    query: str | None,
) -> List[str] | None:
    """List every matching Thing (all pages) without deleting anything.

    Returns None if the token could not be renewed or the search failed.
    """
    found: List[str] = []
    cursor: str | None = None
    while True:
        if not await auth.ensure_fresh(session):
            return None

        search_response = await get_things(
            session, namespaces=namespaces, query=query, cursor=cursor
        )
        if search_response is None:
            logger.error("The search failed")
            return None

        found.extend(search_response.things)
        if not search_response.things or not search_response.cursor:
            return found
        cursor = search_response.cursor
