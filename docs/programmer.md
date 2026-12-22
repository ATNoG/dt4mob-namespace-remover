# Program's execution and main logic

The main program, as implemented currently, will behave as follows:

![Namespace Remover Control Flow Graph](figs/ctrl_flow_diagram.png)

*Figure 27 of the delivered Programmer's Manual (D2.A). Steps added since
are listed in [Later additions to the delivered manual](#later-additions-to-the-delivered-manual).*

When run as a script, the program first configures logging, parses the command
line (`parse_args()`) and validates the configuration (`settings.check()`).
Then `main()` orchestrates the run in the following steps:

1. **Authentication.** `Auth.login()` performs OIDC authentication using a
   password grant to obtain an access token and a refresh token from the
   infrastructure's Keycloak instance. If it fails, the run stops with exit
   status 1.
2. **Session.** `open_session()` creates a shared `aiohttp.ClientSession`,
   pointed at Ditto's API v2 endpoint with the access token set as a bearer
   `Authorization` header.
3. **Search.** `find_things()` retrieves Things from Eclipse Ditto's
   `search/things` endpoint, optionally filtered by namespace and/or a custom
   RQL query. Each response contains a list of `thingId` values and, if more
   results exist, a cursor string for pagination. **All pages** are fetched and
   the identifiers are accumulated in memory; nothing is deleted in this phase.
   If the search fails, the run stops with exit status 1 and nothing has been
   deleted. If no Thing is found, the run ends with exit status 0.
4. **Confirmation.** `confirm_deletion()` shows a summary (number of Things,
   filters and up to 10 identifiers) and asks for confirmation (`[y/N]`). With
   `-y`/`--yes` the question is skipped. If the confirmation is refused (or the
   input is not an interactive terminal and `-y` was not given), the run stops
   with exit status 1 and nothing is deleted. Ctrl+C at the prompt counts as a
   refusal (see [Confirmation Interface](#confirmation-interface)).
5. **Deletion.** `delete_all()` issues a DELETE request for every `thingId`
   against the Ditto API, in batches of `BATCH_SIZE` (50) Things. Before each
   batch the token is checked and renewed if necessary.
6. **Cleanup.** In every case after the session has been opened, a `finally`
   block closes the HTTP session and ends the OIDC session (logout).

The access token is checked before each search page and before each batch of
deletions: when less than `Auth.MARGIN` (30 seconds) remain before it expires,
a refresh token grant is performed transparently and the new token is set on
the shared session.

The sequence diagram of the main execution flow is as follows:

![Namespace Remover sequence diagram](figs/seq_diagram.png)

*Figure 28 of the delivered Programmer's Manual (D2.A). Steps added since
are listed in [Later additions to the delivered manual](#later-additions-to-the-delivered-manual).*

The program performs a single execution and exits. It is meant to be run
periodically, as a system cron job or a Kubernetes CronJob, and can also be run
by hand. In a script or scheduled run there is no interactive terminal, so
`-y`/`--yes` must be given, otherwise nothing is deleted (exit status 1). The
repository has no deployment artefacts (no Dockerfile, Helm chart or CronJob
manifest).

The exit status of the program is:

| Status | Meaning |
| ------ | ------- |
| `0` | The run finished and no `DELETE` failed (this includes "No things found"). |
| `1` | Missing configuration; authentication failed; token renewal failed (before a search page, in which case nothing was deleted, or before a batch of deletions, in which case the remaining Things were not deleted); the search failed; the deletion was not confirmed; the input is not interactive and `-y`/`--yes` was not given; or at least one `DELETE` failed. |
| `2` | Usage error (no `--namespaces` nor `--query`, or an invalid argument). Nothing is deleted. |
| `130` | Interrupted with Ctrl+C during the search or the deletion (outside the confirmation prompt): `ERROR: Interrupted by the user`, no traceback. |

---

# Code Structure

The program is logically structured as follows:

![Namespace Remover dependency graph and code structure](figs/dependency_diagram.png)

*Figure 29 of the delivered Programmer's Manual (D2.A). Steps added since
are listed in [Later additions to the delivered manual](#later-additions-to-the-delivered-manual).*

> **_NOTE_**: For ease of understanding this diagram: This uses a `ball and
> socket` notation, where a ball represents providing an interface, and a socket
> represents consuming said interface. It is used to show the dependencies
> between internal components of the system (and interaction with external
> systems).

The program entry point is `main.py`. Its `main()` function only orchestrates
the lifecycle, by calling the other modules:

- `args.py` — Command-line parser, `Arguments` dataclass and `parse_args()`
- `settings.py` — Configuration (shared `settings` instance, `SettingsError`)
- `oidc.py` — Authentication with Keycloak (`Auth` class)
- `ditto.py` — Authenticated HTTP session for the Eclipse Ditto API
- `search.py` — Search of Things in Eclipse Ditto
- `confirm.py` — Summary and confirmation prompt before deleting
- `delete.py` — Deletion of Things in Eclipse Ditto

The dependencies between modules are the following: `main.py` imports all the
others; `search.py` and `delete.py` import `Auth` from `oidc.py`; `ditto.py`
imports `Auth` from `oidc.py` and `settings` from `settings.py`; `oidc.py`
imports `settings` from `settings.py`; `args.py` and `confirm.py` only depend on
the standard library.

Unlike a larger project, there is no separate `models/` or `utils/` directory.
Data models are defined directly inside the module that uses them (e.g.
`Tokens` in `oidc.py`, `SearchResponse` in `search.py`).

---

# Data Models

The data models in this project are created using `pydantic`'s `BaseModel`. For
a matter of organization, each model is defined in the module that owns its
logic, rather than in a separate `models/` directory.

The following models are defined:

- **`Tokens`** (defined in `oidc.py`) — Represents the OIDC token pair returned
  by Keycloak. Fields:
  - `access: str` — The access token (JWT) used in API requests.
  - `refresh: str` — The refresh token used to obtain a new access token when
    the current one expires.
  - `expiry: datetime` — A computed UTC `datetime` indicating when the access
    token expires, derived from the `expires_in` claim returned by Keycloak.

- **`SearchResponse`** (defined in `search.py`) — Represents a paginated
  response from Ditto's `search/things` endpoint. Fields:
  - `things: list[str]` — A list of `thingId` strings returned by the search.
  - `cursor: str | None` — An optional cursor string for fetching the next page
    of results. When `None`, all results have been consumed.

- **`OidcSettings`** (defined in `settings.py`) — Groups the OIDC settings (see
  [Configuration](#configuration)).

The only other structure is the `Arguments` dataclass (defined in `args.py`),
described in [CLI Arguments](#cli-arguments).

---

# Configuration

Configuration is handled through `settings.py`, which uses
`pydantic-settings` to load settings from a `config.toml` file and/or
environment variables. The `Settings` class is a `BaseSettings` subclass; the
nested `OidcSettings` is a plain `BaseModel`:

```python
class SettingsError(Exception):
    """Raised when mandatory settings are missing."""


# The configuration file lives in the project root (next to main.py),
# regardless of the directory the program is launched from.
CONFIG_FILE = Path(__file__).resolve().parent / "config.toml"


class OidcSettings(BaseModel):
    realm: str = ""
    username: str = ""
    password: str = ""
    client_id: str = ""
    scope: str = "openid"


class Settings(BaseSettings):
    """Settings loaded from environment variables and from config.toml."""

    model_config = SettingsConfigDict(
        toml_file=CONFIG_FILE,
        env_nested_delimiter="__",
        nested_model_default_partial_update=True,
    )

    base_url: str = ""
    oidc: OidcSettings = Field(default_factory=OidcSettings)
```

A module-level singleton is created at import time:

```python
settings = Settings()
```

This singleton is imported throughout the codebase as
`from settings import settings`. All components access configuration through
this single instance, avoiding the need to pass configuration objects through
function parameters.

Since `OidcSettings` is a `BaseModel` and not a `BaseSettings`, the OIDC
variables are only read through the nested `OIDC__*` names below; loose
variables such as `USERNAME` or `PASSWORD` from the environment are not read.
The settings can be provided via environment variables using a double
underscore (`__`) separator for nested fields:

| Environment variable | Corresponding field |
| ------------------- | ------------------- |
| `BASE_URL` | `base_url` |
| `OIDC__REALM` | `oidc.realm` |
| `OIDC__USERNAME` | `oidc.username` |
| `OIDC__PASSWORD` | `oidc.password` |
| `OIDC__CLIENT_ID` | `oidc.client_id` |
| `OIDC__SCOPE` | `oidc.scope` |

The `settings_customise_sources` class method is overridden to use environment
variables and a TOML file source (in that order), allowing environment
variables to override values in `config.toml`:

```python
@classmethod
def settings_customise_sources(
    cls,
    settings_cls: type[BaseSettings],
    init_settings: PydanticBaseSettingsSource,
    env_settings: PydanticBaseSettingsSource,
    dotenv_settings: PydanticBaseSettingsSource,
    file_secret_settings: PydanticBaseSettingsSource,
) -> tuple[PydanticBaseSettingsSource, ...]:
    return (
        env_settings,
        TomlConfigSettingsSource(settings_cls),
    )
```

The `config.toml` file is resolved through `CONFIG_FILE`: it must be placed in
the project root directory (the directory where `main.py` is located), and is
found regardless of the directory the program is launched from. A template is
provided in `config.toml.example`.

All fields default to an empty string so that the `settings` singleton can
always be created, but `base_url`, `oidc.realm`, `oidc.username`,
`oidc.password` and `oidc.client_id` are mandatory (only `oidc.scope` has a
useful default, `openid`). The mandatory settings are verified at start-up:

```python
def missing(self) -> list[str]:
    """Names of the mandatory settings that were not provided."""
    required = {
        "base_url": self.base_url,
        "oidc.realm": self.oidc.realm,
        "oidc.username": self.oidc.username,
        "oidc.password": self.oidc.password,
        "oidc.client_id": self.oidc.client_id,
    }
    return [name for name, value in required.items() if not value]

def check(self) -> None:
    """Raise SettingsError if a mandatory setting was not provided."""
    missing = self.missing()
    if missing:
        raise SettingsError(
            "Missing configuration: "
            + ", ".join(missing)
            + ". Set them in config.toml (next to main.py) or via environment variables."
        )
```

`Settings.missing()` lists the names of the settings that were not provided and
`Settings.check()` raises `SettingsError` if any is missing. `main.py` calls
`settings.check()` before starting, prints the message and exits with status 1.

---

# CLI Arguments

Command-line argument parsing is handled in `args.py` using Python's standard
`argparse.ArgumentParser`:

```python
parser = ArgumentParser(
    prog="Bulk Things Eraser",
    description="...",
)

parser.add_argument("--namespaces", nargs="*", ...)
parser.add_argument("--query", type=str, ...)
parser.add_argument("-y", "--yes", action="store_true", ...)
```

`Bulk Things Eraser` is the name shown by `--help` and in usage error messages.
Three optional arguments are defined:

| Argument | Type | Description |
| -------- | ---- | ----------- |
| `--namespaces` | `nargs="*"` (zero or more strings) | One or more namespaces to filter by. Only Things whose `thingId` belongs to any of these namespaces are deleted. If no `--query` is provided, **all** Things in the given namespaces are deleted. |
| `--query` | `str` | A Ditto RQL filter string. Only Things matching the filter are deleted. When combined with `--namespaces`, the intersection of both criteria is used. If no `--namespaces` is provided, it acts on all the namespaces visible to the OIDC user. |
| `-y`, `--yes` | flag (`store_true`) | Skips the interactive confirmation and deletes the matching Things right away. Required when the program is not run from an interactive terminal. |

The parsed values are returned by `parse_args()` in an `Arguments` dataclass:

```python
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
```

Blank values (`--namespaces` with no values or only blanks, `--query ""`) count
as not provided. If neither a namespace nor a query remains, `parser.error()`
exits with a usage error (exit status 2) before any request is made and before the configuration is validated. The help texts of `--namespaces` and `--query` do
not say that at least one of them is mandatory.

`parse_args()` is used in `main.py`, whose entry block is:

```python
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
```

`asyncio.run()` cancels the running task when it receives SIGINT and then
raises `KeyboardInterrupt`; the `finally` block of `main()` still closes the HTTP
session and ends the OIDC session before the exception reaches this block.

Logs (`INFO`, `WARNING`, `ERROR`) are written to standard error in the format
`LEVEL: message`. The summary and the confirmation prompt, as well as the
`Deleting thing <thingId>` lines, are written to standard output with `print`.

---

# Interfaces

The concept of an `interface` in this program is not one of a standard
interface that defines mandatory functions to implement. It is simply the
definition of the contact with the outside world — a Python module containing
async functions that use `aiohttp` to communicate with a specific external
service. Modules that talk to the external services are `oidc.py`, `search.py`
and `delete.py`, while `ditto.py` only builds the HTTP session used by the last
two. Each of these interfaces is contained in a single
file; they share the `Auth` class, which `search.py`, `delete.py` and `ditto.py`
import from `oidc.py`.

For a matter of organisation, it is expected that new interface modules are
created as new files in the project root (following the existing pattern of
`oidc.py`, `search.py`, `delete.py`), with a name that allows for easy
recognition of the module's purpose.

Additionally, the module-level functions that return models follow the
guideline of being typed with Pydantic models and returning `None` on HTTP errors
(rather than raising exceptions): `get_tokens` and `refresh_token` in `oidc.py`
and `get_things` in `search.py` (`find_things` likewise returns `None` on
failure). These also handle `asyncio.TimeoutError` and connection errors. The
deletion and logout functions return a status instead: `delete_thing` a `bool`,
`delete_things` an `int`, `delete_all` an `int` or `None`, and `revoke_tokens`
always `None` (best effort).

## OIDC Interface

The OIDC interface, defined in `oidc.py`, is responsible for interacting with
the infrastructure's Keycloak instance to obtain, refresh and revoke OIDC
tokens.

Two functions obtain the tokens, `get_tokens()` and `refresh_token()`, and a
third public function, added later, ends the session:

- **`get_tokens()`** — Uses the password grant type
  (`grant_type=password`) to authenticate with the configured username,
  password, client ID, realm, and scope (the client is used without a secret).
  Makes a POST request to the `token` endpoint with URL-encoded form data.
  Parses the response to extract `access_token`, `refresh_token`, and
  `expires_in` (seconds). Returns a `Tokens` model with a computed `expiry`
  datetime, or `None` on error. Each call creates its own short-lived
  `aiohttp.ClientSession`.

- **`refresh_token(refresh_token)`** — Uses the refresh token grant
  (`grant_type=refresh_token`) to obtain a new access token before the current
  one expires. Follows the same pattern as `get_tokens()` but uses the provided
  refresh token instead of user credentials, and also sends the `scope`. If the
  response does not include a new refresh token, the previous one is kept.
  Returns a `Tokens` model or `None`.

- **`revoke_tokens(refresh_token)`** — Ends the OIDC session by sending a POST
  request with `client_id` and `refresh_token` to the `logout` endpoint, which
  invalidates the refresh token. It is best effort: a failure is only logged as
  a warning and the function always returns `None`.

The helper `_endpoint(name)` builds the URL of the three requests, and
`_request_tokens(data, fallback_refresh)` is the code shared by `get_tokens()`
and `refresh_token()`:

```python
def _endpoint(name: str) -> str:
    return (
        f"{settings.base_url}/auth/realms/{settings.oidc.realm}"
        f"/protocol/openid-connect/{name}"
    )
```

`_request_tokens` returns `None` (after logging the error) on connection errors,
HTTP errors, timeouts (`asyncio.TimeoutError`) and invalid responses (missing
`access_token` or `expires_in`, a response without a refresh token when there is
no previous one to keep, unexpected types).

On top of these functions, the **`Auth`** class keeps the tokens of a session up
to date:

- **`Auth.login()`** — Class method (`async`). Performs the password grant
  (`get_tokens()`) and returns an `Auth` instance, or `None` if
  authentication fails.
- **`Auth.headers`** — Property that returns the
  `Authorization: Bearer <access token>` header.
- **`Auth.ensure_fresh(session)`** — Refreshes the access token if it is about
  to expire, that is, if less than `Auth.MARGIN` (`timedelta(seconds=30)`)
  remain before `tokens.expiry`. The new token is set on the session with
  `session.headers.update(...)`. Returns `False` if the token could not be
  renewed.
- **`Auth.logout()`** — Ends the OIDC session (calls `revoke_tokens()`).

## Ditto Interface

The module `ditto.py` has one function, **`open_session(auth)`**, which creates
the shared `aiohttp.ClientSession` for the Ditto API, with `base_url` set to
`{base_url}/api/2/` and the bearer header taken from `auth.headers`:

```python
def open_session(auth: Auth) -> aiohttp.ClientSession:
    """HTTP session for the Eclipse Ditto API, authenticated with the access token."""
    return aiohttp.ClientSession(
        base_url=settings.base_url + "/api/2/", headers=auth.headers
    )
```

The caller is responsible for closing the session.

## Search Interface

The search interface, defined in `search.py`, is responsible for querying
Eclipse Ditto's Things-Search endpoint to find Things matching the given
criteria.

The search function is `get_things()`; `find_things()`, added later, goes
through all the pages with it:

- **`get_things(session, namespaces, query, cursor)`** — Sends a POST request
  to `search/things` on the pre-authenticated `session` (which already has the
  bearer token and base URL configured). The request body is URL-encoded form
  data containing:
  - `fields=thingId` — Only the `thingId` field is requested.
  - `namespaces=...` — A comma-separated list of namespaces (if provided).
  - `filter=...` — A Ditto RQL filter string (if provided).
  - `option=cursor(...)` — The pagination cursor (if provided).

  No page size is requested, so Ditto's default applies. Parses the JSON
  response to extract `items` (a list of thing objects) and `cursor` (a string
  or null). Returns a `SearchResponse` model, or `None` on HTTP, connection or
  timeout error (which is logged).

- **`find_things(session, auth, namespaces, query)`** — Lists every matching
  Thing without deleting anything. It loops over the pages: before each one it
  calls `auth.ensure_fresh(session)` (including before the first), calls
  `get_things()` and accumulates the identifiers; it stops when a page has no
  Things or no cursor. Returns the full list of `thingId`, or `None` if the
  token could not be renewed or a search failed.

## Confirmation Interface

The module `confirm.py` does not talk to any external service; it interacts
with the operator. It defines `PREVIEW_SIZE = 10` and one function:

- **`confirm_deletion(things, namespaces, query, assume_yes)`** — Returns
  `True` if the deletion can proceed. With `assume_yes` (`-y`/`--yes`) it only
  logs `N thing(s) found, deleting (-y/--yes given)` and returns `True`.
  Otherwise it prints the number of Things, the filters (`(all)` if there are no
  namespaces, `(none)` if there is no query) and up to `PREVIEW_SIZE`
  identifiers followed by `... and N more`. If the input is not an interactive
  terminal (`sys.stdin.isatty()` is false) it logs an error asking for
  `-y/--yes` and returns `False`. Otherwise it asks
  `This cannot be undone. Delete these things? [y/N]:`, and only `y` or `yes`
  (any capitalisation) returns `True`; any other answer, an empty answer or the
  end of input (`EOFError`) returns `False`. While the question is displayed
  the default SIGINT handler is restored (`signal.default_int_handler`; asyncio
  replaces it, which would make Ctrl+C wait for Enter), so Ctrl+C interrupts
  the prompt immediately: a blank line is printed and `False` is returned, as
  for a refusal. The previous handler is restored afterwards. `main()` then logs
  `Aborted, nothing was deleted` and returns 1; the `finally` block still ends
  the OIDC session.

## Delete Interface

The delete interface, defined in `delete.py`, is responsible for removing
Things from Eclipse Ditto by issuing DELETE requests.

The two deletion functions are `delete_thing()` and `delete_things()`;
`delete_all()`, added later, calls them in batches:

- **`delete_thing(session, thing)`** — Prints `Deleting thing <thingId>`
  (with flush, before the request, even if it later fails) and sends a DELETE
  request to `things/{thingId}` on the pre-authenticated `session`, with the
  `thingId` URL-encoded (`quote(thing, safe=":")`). Logs and swallows any
  `aiohttp.ClientError` (e.g. 404 or 403 responses, through
  `raise_for_status()`, or connection errors) and `asyncio.TimeoutError`
  rather than halting the program. Returns `True` on success and `False` if the
  Thing could not be deleted.

- **`delete_things(session, things)`** — Iterates over a list of `thingId`
  strings, calling `delete_thing` for each one sequentially, and returns how
  many failed. No parallelism is used.

- **`delete_all(session, auth, things)`** — Deletes the Things in batches of
  `BATCH_SIZE` (50), independent of the search pages. Before each batch it calls
  `auth.ensure_fresh(session)`; it then calls `delete_things()` and adds up the
  failures. Returns the number of Things that could not be deleted, or `None`
  if the token could not be renewed (the remaining Things were then not
  deleted):

```python
async def delete_all(
    session: ClientSession, auth: Auth, things: List[str]
) -> int | None:
    failed = 0
    for start in range(0, len(things), BATCH_SIZE):
        if not await auth.ensure_fresh(session):
            return None
        failed += await delete_things(session, things[start : start + BATCH_SIZE])
    return failed
```

---

# Orchestration

The orchestration logic lives in `main.py` (`main(namespaces, query,
assume_yes)`, which returns the exit status) and follows this pseudocode:

```
auth ← Auth.login()
if auth is None: return 1

session ← open_session(auth)     # ClientSession(base_url/api/2/, headers=Bearer)
try:
    things ← find_things(session, auth, namespaces, query)
    #   loop: ensure_fresh → get_things(cursor) → accumulate, until no cursor
    #   (no DELETE is issued here)
    if things is None: return 1
    if things is empty: return 0

    if not confirm_deletion(things, namespaces, query, assume_yes): return 1

    failed ← delete_all(session, auth, things)
    #   for each batch of BATCH_SIZE = 50: ensure_fresh → delete_things
    if failed is None: return 1
finally:
    close session
    auth.logout()

if failed > 0: return 1
return 0
```

Key details:

- The search and the deletion are two separate phases: `find_things()` fetches
  all the pages first and keeps the identifiers in memory, and only after the
  confirmation are the Things deleted. The list is a snapshot: Things created
  in the meantime are not deleted, and Things that disappeared are reported as
  failed deletions.
- Token expiry is checked with `Auth.ensure_fresh()` before each search page
  and before each batch of 50 deletions. The access token is considered fresh
  if `datetime.now(timezone.utc) + Auth.MARGIN < tokens.expiry` (`MARGIN` is 30
  seconds); otherwise it is renewed with the refresh token and the session
  headers are updated.
- If `Auth.login()` returns `None`, or if a token renewal fails
  (`ensure_fresh()` returns `False`), the run stops with exit status 1, as
  authentication is a hard requirement. A failed search also stops the run with
  exit status 1 (nothing deleted).
- A failed `DELETE` does not stop the run: it is logged and counted, and
  `main()` ends with exit status 1 and the message
  `N thing(s) could not be deleted`. If the run stops earlier because the token
  could not be renewed between two batches, `delete_all()` returns `None`,
  `main()` logs `Stopping, the remaining things were not deleted` and that
  summary is not given.
- The `try`/`finally` block guarantees that, once the session was opened, the
  HTTP session is closed (releasing the connection pool) and the OIDC session is
  ended with `auth.logout()`, on every exit path, including a refused
  confirmation, errors and an interruption with Ctrl+C. Before the session exists (authentication failure),
  there is nothing to close.
- Only `aiohttp` client errors and `asyncio.TimeoutError` are caught. Other
  exceptions (for example a response body that is not valid JSON) are not
  handled and produce a traceback.

---

# Dependencies and installation

The project requires Python 3.13 or higher (`requires-python = ">=3.13"` in
`pyproject.toml`). The runtime dependencies declared in `pyproject.toml` are
`aiohttp`, `pydantic-settings` (which brings in `pydantic`, imported directly
by the code) and `argparse`; the `dev` group adds `ruff` and `ty`. The code uses
the `argparse` module of the standard library, so the `argparse` package listed
in `pyproject.toml` is redundant.

The recommended way to install them is [uv](https://docs.astral.sh/uv/):

```bash
cd namespace_eraser
uv sync
cp config.toml.example config.toml
uv run main.py --namespaces example
```

`uv sync` creates `.venv` and installs the locked versions (`uv.lock`),
including the development group. The repository also provides a
[devenv](https://devenv.sh/) environment (`devenv.nix`, `devenv.yaml`) that
runs `uv sync` automatically. The project has no `requirements.txt` nor
`[build-system]`, so it is not installable with `pip install .`: the program is
run from the project directory with `uv run main.py` (or `python main.py` in an
environment where the dependencies are installed).

---

# Later additions to the delivered manual

Compared with the Namespace Remover chapter of the delivered Programmer's Manual
(D2.A, chapter 9), the current version adds:

- **Confirmation.** In a terminal, the commands of that manual now show a
  summary of what was found and ask for confirmation before deleting; answering
  `y` or `yes` continues.
- **`-y`/`--yes`.** Skips the question. It is required in scheduled execution
  (cron or CronJob) and in any run without a terminal: without it nothing is
  deleted and the exit status is 1.
- **Search first, then delete.** All result pages are searched before the first
  deletion, and the Things are then deleted in groups of 50.
- **Token renewal.** The token is checked before each search page and before
  each group of deletions, and renewed when less than 30 seconds remain.
- **End of session.** On every exit path after authentication, the HTTP session
  is closed and the OIDC session is ended.
- **Argument parsing.** `main.py` calls `parse_args()`, which returns an
  `Arguments` dataclass, instead of using `parser.parse_args()` directly.
- **Settings.** `OidcSettings` is a plain `BaseModel`, so loose variables such as
  `USERNAME` are not read, and `config.toml` is located through `CONFIG_FILE`,
  whatever the launch directory.
- **Modules.** `confirm.py` and `ditto.py` were added, as well as the `Auth`
  class in `oidc.py`.
