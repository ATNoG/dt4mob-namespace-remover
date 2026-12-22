import logging
import signal
import sys

logger = logging.getLogger(__name__)

# Number of Things listed as an example in the confirmation prompt.
PREVIEW_SIZE = 10


def confirm_deletion(
    things: list[str], namespaces: list[str], query: str | None, assume_yes: bool
) -> bool:
    """Show what is about to be deleted and ask the user to confirm.

    With assume_yes (-y/--yes) the question is skipped.
    """
    if assume_yes:
        logger.info(f"{len(things)} thing(s) found, deleting (-y/--yes given)")
        return True

    print(f"{len(things)} thing(s) found and about to be PERMANENTLY deleted.")
    print(f"  namespaces: {', '.join(namespaces) if namespaces else '(all)'}")
    print(f"  query:      {query if query else '(none)'}")
    for thing in things[:PREVIEW_SIZE]:
        print(f"    - {thing}")
    if len(things) > PREVIEW_SIZE:
        print(f"    ... and {len(things) - PREVIEW_SIZE} more")

    if not sys.stdin.isatty():
        logger.error(
            "Confirmation is required but the input is not interactive. "
            "Use -y/--yes to delete without asking"
        )
        return False

    # asyncio replaces the SIGINT handler, which would make Ctrl+C wait for Enter:
    # restore the default one so that it interrupts the prompt right away.
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        answer = input("This cannot be undone. Delete these things? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    finally:
        signal.signal(signal.SIGINT, previous)
    return answer.strip().lower() in ("y", "yes")
