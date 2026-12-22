import asyncio
import logging
import sys

from args import parse_args
from confirm import confirm_deletion
from delete import delete_all
from ditto import open_session
from oidc import Auth
from search import find_things
from settings import SettingsError, settings

logger = logging.getLogger(__name__)


async def main(namespaces: list[str], query: str | None, assume_yes: bool) -> int:
    """Orchestrate the program: authenticate, search, confirm, delete.

    Returns the exit code of the program.
    """
    auth = await Auth.login()
    if not auth:
        logger.error("Could not authenticate, stopping")
        return 1

    session = open_session(auth)
    try:
        things = await find_things(session, auth, namespaces, query)
        if things is None:
            logger.error("Stopping, nothing was deleted")
            return 1

        if not things:
            logger.info("No things found, stopping")
            return 0

        if not confirm_deletion(things, namespaces, query, assume_yes):
            logger.info("Aborted, nothing was deleted")
            return 1

        failed = await delete_all(session, auth, things)
        if failed is None:
            logger.error("Stopping, the remaining things were not deleted")
            return 1
    finally:
        await session.close()
        await auth.logout()

    if failed:
        logger.error(f"{failed} thing(s) could not be deleted")
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()

    try:
        settings.check()
    except SettingsError as e:
        sys.exit(f"{e}")

    try:
        exit_code = asyncio.run(main(args.namespaces, args.query, args.yes))
    except KeyboardInterrupt:
        logger.error("Interrupted by the user")
        exit_code = 130
    sys.exit(exit_code)
