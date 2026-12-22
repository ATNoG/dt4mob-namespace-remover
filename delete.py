import asyncio
import logging
from typing import List
from urllib.parse import quote

from aiohttp import ClientError, ClientSession

from oidc import Auth

logger = logging.getLogger(__name__)


async def delete_thing(session: ClientSession, thing: str) -> bool:
    """Delete a single Thing. Returns False (and logs) if it could not be deleted."""
    print(f"Deleting thing {thing}", flush=True)
    try:
        async with session.delete("things/" + quote(thing, safe=":")) as resp:
            resp.raise_for_status()
    except (ClientError, asyncio.TimeoutError) as e:
        logger.error(f"failed to delete thing {thing} with error: {e}")
        return False

    return True


async def delete_things(session: ClientSession, things: List[str]) -> int:
    """Delete the given Things sequentially. Returns how many failed."""
    failed = 0
    for thing in things:
        if not await delete_thing(session, thing):
            failed += 1
    return failed


# Number of Things deleted between two checks of the access token.
BATCH_SIZE = 50


async def delete_all(
    session: ClientSession, auth: Auth, things: List[str]
) -> int | None:
    """Delete the Things in batches, renewing the token before each batch.

    Returns how many Things could not be deleted, or None if the token could not
    be renewed (the remaining Things were then not deleted).
    """
    failed = 0
    for start in range(0, len(things), BATCH_SIZE):
        if not await auth.ensure_fresh(session):
            return None
        failed += await delete_things(session, things[start : start + BATCH_SIZE])
    return failed
