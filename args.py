from argparse import ArgumentParser
from dataclasses import dataclass

parser = ArgumentParser(
    prog="Bulk Things Eraser",
    description="This is a simple script that allows for the deletion of multiple things at once from a Eclipse Ditto instance, given a custom query.",  # Help text shown before arguments
)

parser.add_argument(
    "--namespaces",
    nargs="*",
    help="List of namespaces to filter. The script will only delete Things that belong to any of these namespaces. If no query is used, will delete all items from given namespaces",
)

parser.add_argument(
    "--query",
    type=str,
    help="The query to use against Eclipse Ditto. Will delete all the results of this query that belong to the given namespaces. If no namespaces are provided, all of the results will be deleted.",
)

parser.add_argument(
    "-y",
    "--yes",
    action="store_true",
    help="Skip the interactive confirmation and delete the matching Things right away. Required when the program is not run from an interactive terminal.",
)


@dataclass
class Arguments:
    namespaces: list[str]
    query: str | None
    yes: bool


def parse_args(argv: list[str] | None = None) -> Arguments:
    """Parse the command line. Exits with a usage error if no filter is given."""
    args = parser.parse_args(argv)

    # Blank values are not filters: ignore them.
    namespaces = [ns.strip() for ns in args.namespaces or [] if ns.strip()]
    query = (args.query or "").strip() or None

    # Without any filter there is nothing to select: do not delete anything.
    if not namespaces and not query:
        parser.error("at least one of --namespaces or --query must be provided")

    return Arguments(namespaces=namespaces, query=query, yes=args.yes)
