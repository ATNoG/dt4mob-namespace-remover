[Para ler este README em Português, CLIQUE AQUI](README.pt.md)

# Namespace Remover

**Namespace Remover** is a command-line utility of the **DT4MOB** platform that
bulk-deletes Things from an [Eclipse Ditto](https://www.eclipse.org/ditto/)
instance. It authenticates against the identity provider with the OIDC
`password` grant, searches for the Things that match a set of namespaces and/or
an [RQL](https://www.eclipse.org/ditto/basic-rql.html) filter (following the
search cursor until no results remain), shows a summary and asks for
confirmation, and then deletes them one by one.

The project folder and Python package are named `namespace_eraser` /
`namespace-eraser`, and the command-line parser identifies itself as
**Bulk Things Eraser** (this is the name shown by `--help`). All of these names
refer to the same tool, which is called Namespace Remover in the DT4MOB
deliverables.

> **Warning: destructive and irreversible.** Before deleting, the tool lists
> everything that matches and asks for confirmation, but **with `-y`/`--yes`
> there is no confirmation at all** and deletions are sent to Ditto right after
> the search. There is no dry-run mode and no undo.
> **`--namespaces` without `--query` deletes ALL Things of those namespaces, and
> `--query` without `--namespaces` acts on every namespace the configured OIDC
> user is allowed to see.** At least one of the two arguments is required: with
> neither, the tool deletes nothing and exits with a usage error. The summary
> shows the number of Things and the filters, which helps to spot an empty or
> too broad filter, but always run the same filter against Ditto's search API
> first to check what it matches, and make a backup if the data matters.

## What it does and when to use it

The DT4MOB platform normally keeps Ditto clean through the
[garbage-collector](https://github.com/ATNoG/dt4mob-platform/tree/main/services/dt4mob-garbage-collector),
which periodically deletes Things whose `attributes/expiry_ts` is in the past.
Things that never had an `expiry_ts` attribute are never matched by it. This is
the case of static entities such as road signs and safety barriers, or of
outdated data created before the attribute was introduced.

Namespace Remover covers that gap:

| | Garbage Collector | Namespace Remover |
| :--- | :--- | :--- |
| Trigger | Periodic (Kubernetes CronJob) | Single run: periodic (system cron or Kubernetes CronJob, with `-y`) or started by hand |
| Selection criterion | `expiry_ts` in the past | Namespaces and/or any RQL filter given on the command line |
| Things without `expiry_ts` | Never deleted | Can be deleted |
| Deletion mechanism | Ditto Protocol delete commands over WebSocket | HTTP `DELETE` on the Ditto REST API |

Typical uses: cleaning up a whole namespace after a test or migration, or
removing a group of obsolete static entities selected by attribute.

## How it works

1. **Authenticate** - performs an OIDC `password` grant against
   `<base_url>/auth/realms/<realm>/protocol/openid-connect/token` (Keycloak
   path) and obtains an access token and a refresh token. If this fails, the
   run stops with exit status 1. A response without a `refresh_token` also
   counts as a failure (it is logged as an unexpected response).
2. **Refresh** - before each search page, including the first, the tool
   compares the current time with the access-token expiry and, if less than 30
   seconds remain (`Auth.MARGIN` in `oidc.py`), obtains a new access token with
   the refresh token. If the refresh response carries no new refresh token, the
   previous one is kept. If renewal fails, the run stops with exit status 1
   (nothing has been deleted at this point).
3. **Search** - sends `POST <base_url>/api/2/search/things` with a
   form-encoded body: `fields=thingId`, plus `namespaces=<a,b,...>` and
   `filter=<RQL>` when given, and `option=cursor(<cursor>)` for pages after the
   first. The page size is not set by the tool, so Ditto's default applies. If
   the search fails (HTTP, connection or timeout error), the error is logged and
   the run stops with exit status 1.
4. **Paginate** - if the response carries a `cursor`, the next page is
   requested and steps 2-3 repeat. The loop stops when there is no cursor or
   when a page has no Things. The whole search finishes before anything is
   deleted, and the identifiers found are kept in memory. If no Thing was found,
   the run ends with exit status 0 without asking anything.
5. **Confirm** - unless `-y`/`--yes` is given, the tool prints a summary (number
   of Things, namespaces, query, and up to 10 example identifiers followed by
   `... and N more`) and asks
   `This cannot be undone. Delete these things? [y/N]: `. Only `y` or `yes` (in
   any capitalisation) continues; any other answer, an empty answer (Enter) or
   end of input aborts with `Aborted, nothing was deleted` and exit status 1.
   Ctrl+C at the prompt interrupts it immediately (without waiting for Enter)
   and counts as a refusal: a blank line is printed and the run aborts as
   above (exit status 1, nothing deleted, OIDC logout done).
   If the input is not an interactive terminal (for example when run from cron)
   and `-y`/`--yes` was not given, the summary is printed, an error asks for
   `-y`/`--yes` and the run ends with exit status 1 without deleting anything.
   With `-y`/`--yes`, no summary is printed: the tool only logs
   `N thing(s) found, deleting (-y/--yes given)` and goes on.
6. **Delete** - for each returned `thingId`, sends
   `DELETE <base_url>/api/2/things/<thingId>`, sequentially, in groups of 50
   (`BATCH_SIZE` in `delete.py`). Before each group the access token is
   checked and renewed as in step 2, because the confirmation may have taken a
   while; if renewal fails, the run stops with exit status 1 and the remaining
   Things are not deleted. The `thingId` is URL-encoded (the `:` between
   namespace and name is preserved). A failed `DELETE` is logged and the tool
   moves on to the next Thing.
7. **Finish** - whatever the outcome once authenticated (success, error or
   abort or interruption with Ctrl+C), the HTTP session is closed and the OIDC session is ended (best
   effort) with a
   `POST <base_url>/auth/realms/<realm>/protocol/openid-connect/logout`
   (`client_id` and `refresh_token`), which invalidates the refresh token. A
   failure in this step only produces a warning. If any `DELETE` failed, the
   exit status is 1. If the run is interrupted with Ctrl+C during the search
   or the deletion (outside the confirmation prompt), the running task is
   cancelled, `ERROR: Interrupted by the user` is logged and the exit status
   is 130, without a traceback; Things already deleted stay deleted.

The program performs a single run and exits. Every request to Ditto carries the
access token as `Authorization: Bearer <token>`, so Ditto applies the
permissions of the configured OIDC user.

## Prerequisites

| Requirement | Details |
| :--- | :--- |
| Python | 3.13 or higher (`requires-python = ">=3.13"`, `.python-version` = `3.13`) |
| [uv](https://docs.astral.sh/uv/) | Dependency management (or any PEP 517/518-compatible tool) |
| Eclipse Ditto | Instance with the Things-Search service enabled and reachable over HTTPS (plain HTTP only for local testing) at `<base_url>/api/2/` |
| OIDC provider | Keycloak-style endpoint at `<base_url>/auth/realms/<realm>/protocol/openid-connect/token`, with a user and a client that allow the `password` grant (the client is used without a secret) |
| Network access | From the machine running the tool to `base_url` |

Python dependencies (declared in `pyproject.toml`): `aiohttp`,
`pydantic-settings` (which brings in `pydantic`) and `argparse`. The code uses
the `argparse` module of the standard library, so the `argparse` package listed
there is redundant. The development group adds `ruff` and `ty`.

## Installation

```bash
cd namespace_eraser
uv sync
```

`uv sync` creates `.venv` and installs the dependencies from `uv.lock`
(including the development group).

Alternatively, the repository provides a [devenv](https://devenv.sh/)
environment (`devenv.nix`, `devenv.yaml`) that enables Python and runs
`uv sync` automatically (`devenv shell`).

Then create the configuration file from the example:

```bash
cp config.toml.example config.toml
```

`config.toml` contains credentials and is git-ignored. Do not commit it.

## Configuration

Settings are read with
[pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
from two sources, in this order of priority:

1. **Environment variables** (highest priority).
2. **`config.toml`**.

Defaults apply when a key is set in neither. `.env` files are not read. The
recommended way to configure the tool is `config.toml`; environment variables
can be used instead of it or to override it.

The file is `config.toml` in the project folder, next to `main.py`
(`CONFIG_FILE` in `settings.py`), regardless of the directory the tool is
launched from. If the file does not exist no error is raised by itself: the
settings keep their defaults (empty strings) unless provided through
environment variables.

At start-up the tool checks (`Settings.check()`) that `base_url`, `oidc.realm`, `oidc.username`,
`oidc.password` and `oidc.client_id` are set (`oidc.scope` has a default). If
any is missing it exits with status 1 and a message of the form
`Missing configuration: base_url, oidc.realm, ... Set them in config.toml (next
to main.py) or via environment variables.`

| TOML key | Environment variable | Default | Description |
| :--- | :--- | :--- | :--- |
| `base_url` | `BASE_URL` | `""` (required) | Base URL of the Ditto instance, with scheme and no trailing slash (e.g. `https://ditto.example.com`). Used both for the OIDC token endpoint and for the Ditto API (`<base_url>/api/2/`). |
| `[oidc]` `realm` | `OIDC__REALM` | `""` (required) | Keycloak realm of the user. |
| `[oidc]` `username` | `OIDC__USERNAME` | `""` (required) | OIDC user name. |
| `[oidc]` `password` | `OIDC__PASSWORD` | `""` (required) | OIDC password. |
| `[oidc]` `client_id` | `OIDC__CLIENT_ID` | `""` (required) | OIDC client id. |
| `[oidc]` `scope` | `OIDC__SCOPE` | `"openid"` | OIDC scope to request. |

Nested keys use `__` as delimiter and there is no prefix. Names are
case-insensitive (pydantic-settings default). Only `BASE_URL` and the `OIDC__*`
variables are read: bare names such as `USERNAME` or `PASSWORD` are ignored.

Example `config.toml` (same keys and placeholder values as `config.toml.example`):

```toml
base_url = "https://<base_api_url>"

[oidc]
realm = "realm"
username = "username"
password = "password"
client_id = "client_id"
scope = "openid" # default if omitted
```

Example using only environment variables:

```bash
BASE_URL="https://ditto.example.com" \
OIDC__REALM="my-realm" \
OIDC__USERNAME="<user>" \
OIDC__PASSWORD="<password>" \
OIDC__CLIENT_ID="ditto" \
uv run main.py --namespaces example
```

## Usage

Run from the repository directory:

```bash
uv run main.py [--namespaces NS [NS ...]] [--query RQL] [-y]
```

(`python main.py ...` also works inside the virtual environment.)

| Argument | Type | Description |
| :--- | :--- | :--- |
| `--namespaces` | Zero or more strings | Restrict the search to these namespaces (sent as a comma-separated list). Without `--query`, **all** Things in the given namespaces are deleted. |
| `--query` | String | Ditto [RQL filter](https://www.eclipse.org/ditto/basic-rql.html). Only matching Things are deleted. Combined with `--namespaces`, both criteria apply. |
| `-y`, `--yes` | Flag | Skip the interactive confirmation and delete the matching Things right away. Required when the program is not run from an interactive terminal (for example from cron). **No summary and no confirmation are shown.** |

At least one of `--namespaces` and `--query` must be given with a non-empty
value. Without `-y`/`--yes`, the tool shows what it found and asks for
confirmation before deleting (see [How it works](#how-it-works)). Behaviour by
combination, once the deletion is confirmed (or `-y`/`--yes` is given):

| Invocation | Effect |
| :--- | :--- |
| `--namespaces A B` | Deletes **every** Thing in namespaces `A` and `B`. |
| `--query '<RQL>'` | Deletes every Thing matching the filter, in **any** namespace the user can see. |
| `--namespaces A --query '<RQL>'` | Deletes the Things of namespace `A` matching the filter. |
| *(no arguments)* | Deletes nothing: usage error, exit status 2. |
| `--namespaces` with no values, or `--query ""` | An empty or blank value counts as not given. If neither argument has a value, same as no arguments (usage error, exit status 2). If the other one has a value, only that criterion applies (for example `--namespaces A --query ""` deletes every Thing of `A`). |

Without any filter the tool stops before contacting the identity provider or
Ditto, and argparse prints the usage and an error message such as:

```
usage: Bulk Things Eraser [-h] [--namespaces [NAMESPACES ...]] [--query QUERY]
                          [-y]
Bulk Things Eraser: error: at least one of --namespaces or --query must be provided
```

Examples:

```bash
# All Things in one namespace (asks for confirmation)
uv run main.py --namespaces example

# All Things in several namespaces
uv run main.py --namespaces example org.other

# Things of one namespace selected by attribute
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'

# Things in any namespace whose id contains "test" (use with caution)
uv run main.py --query 'like(thingId,"*test*")'

# Same as the third example, but without asking for confirmation
# (for scripts and cron; there is no summary and no chance to abort)
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")' -y
```

Example of the confirmation step (the Things are only deleted after answering
`y` or `yes`):

```
$ uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'
3 thing(s) found and about to be PERMANENTLY deleted.
  namespaces: example
  query:      eq(attributes/type,"road_sign")
    - example:sign-001
    - example:sign-002
    - example:sign-003
This cannot be undone. Delete these things? [y/N]: y
Deleting thing example:sign-001
Deleting thing example:sign-002
Deleting thing example:sign-003
```

At most 10 identifiers are listed, followed by `... and N more` when there are
others. With `--query` only, the `namespaces` line shows `(all)`; with
`--namespaces` only, the `query` line shows `(none)`.

Quote the RQL expression so the shell does not interpret parentheses or
quotation marks. The syntax of filters is described in the
[Ditto RQL documentation](https://www.eclipse.org/ditto/basic-rql.html).

### Output

Logging is configured at start-up (`logging.basicConfig(level=INFO)`, format
`LEVEL: message`), so `INFO`, `WARNING` and `ERROR` messages are written to
standard error. In addition, the confirmation summary and prompt (see
[Usage](#usage)) and, for each Thing, `Deleting thing <thingId>` are printed to
standard output with `print`. The latter is printed (and flushed immediately,
so it shows up at once even when the output is redirected) just before sending
the `DELETE`, so the line also appears for Things whose deletion then fails.

Successful run (standard output):

```
Deleting thing example:sign-001
Deleting thing example:sign-002
```

Nothing matched (standard error; no question is asked and the exit status is 0):

```
INFO: No things found, stopping
```

Confirmation refused, or empty answer, end of input or Ctrl+C at the prompt
(standard error; exit status 1, nothing was deleted):

```
INFO: Aborted, nothing was deleted
```

Not an interactive terminal and `-y`/`--yes` not given (standard error, after
the summary; exit status 1, nothing was deleted):

```
ERROR: Confirmation is required but the input is not interactive. Use -y/--yes to delete without asking
INFO: Aborted, nothing was deleted
```

With `-y`/`--yes` (standard error):

```
INFO: 3 thing(s) found, deleting (-y/--yes given)
```

Token about to expire (standard error):

```
WARNING: The token is about to expire. Renewing the token
```

A `DELETE` fails (standard error; the run continues and ends with exit status 1):

```
ERROR: failed to delete thing example:sign-002 with error: 403, message='Forbidden', url='https://ditto.example.com/api/2/things/example:sign-002'
ERROR: 1 thing(s) could not be deleted
```

Search or authentication failure (standard error; exit status 1):

```
ERROR: failed to search things with error: 400, message='Bad Request', url='https://ditto.example.com/api/2/search/things'
ERROR: The search failed
ERROR: Stopping, nothing was deleted
```

```
ERROR: failed to acquire tokens with error: 401, message='Unauthorized', url='https://ditto.example.com/auth/realms/my-realm/protocol/openid-connect/token'
ERROR: Could not authenticate, stopping
```

If the token cannot be renewed between two groups of deletions, the run stops
with `ERROR: Could not renew the token` and
`ERROR: Stopping, the remaining things were not deleted` (exit status 1; the
Things already deleted stay deleted).

If ending the OIDC session fails, a warning is printed
(`WARNING: failed to end the OIDC session: <error>`) and the exit status is not
affected.

### Exit status

| Status | Meaning |
| :--- | :--- |
| `0` | The run finished and no `DELETE` failed (this includes "No things found"). |
| `1` | Missing configuration; authentication failed; token renewal failed (before a search page, in which case nothing was deleted, or before a group of deletions, in which case the Things already deleted stay deleted and the rest are not deleted); the search failed (nothing was deleted); the deletion was not confirmed (answer other than `y`/`yes`, empty answer or end of input: `Aborted, nothing was deleted`); the input is not an interactive terminal and `-y`/`--yes` was not given (nothing was deleted); or at least one `DELETE` failed (reported at the end, after all Things were processed). Ctrl+C at the confirmation prompt also gives 1 (`Aborted, nothing was deleted`). |
| `2` | Usage error: neither `--namespaces` nor `--query` given (or both empty), or an invalid argument. Nothing is deleted. |
| `130` | Interrupted with Ctrl+C during the search or the deletion (`ERROR: Interrupted by the user`). Things already deleted stay deleted; the HTTP session is closed and the OIDC session is ended. |

## Required permissions

The OIDC user is the identity under which Ditto evaluates every request, so it
must be able to read the Things it should find (the search only returns Things
the user has access to) and to delete them (Ditto policies must grant the user
write access to each Thing, and the user must be authorised to use the
Things-Search and Things APIs). Things that the user cannot see are not
returned by the search and are therefore never deleted; a Thing the user can
see but not delete produces a logged error (see [Known limitations](#known-limitations-and-error-behaviour)).

## Known limitations and error behaviour

These are factual properties of the current implementation:

- **Confirmation, but no dry run.** Unless `-y`/`--yes` is given, the tool shows
  how many Things match, the filters and up to 10 identifiers, and only deletes
  after an explicit `y`/`yes`. It is not a dry-run mode: there is no option to
  list the matches without the prompt, and the list shown is partial when there
  are more than 10 Things.
- **With `-y`/`--yes` there is no confirmation at all.** The Things found are
  deleted right away, with no summary. Without a terminal (for example from
  cron), `-y`/`--yes` is required, otherwise nothing is deleted.
- **A filter is mandatory, but it can still be broad.** `--namespaces` alone
  deletes every Thing of those namespaces, and `--query` alone acts on every
  namespace the user can see (see [Usage](#usage)). The summary shows the count
  and the filters to make an empty or too broad filter easier to notice, but it
  is only shown without `-y`/`--yes`.
- **Deletion is irreversible.** There is no undo; check the filter first and
  keep a backup if the data matters.
- **The list is a snapshot.** All Things are searched first and kept in memory,
  and deleted afterwards, possibly after a long wait for the confirmation.
  Things created in the meantime are not deleted, and Things that disappeared
  meanwhile are reported as failed `DELETE`s.
- **Search errors stop the run.** An HTTP, connection or timeout error in the
  search (for example an invalid RQL filter, a rejected token or a server error)
  is logged and the run stops with exit status 1. Since the search finishes
  before the first deletion, nothing has been deleted at that point.
- **Delete errors are logged and skipped.** If a `DELETE` fails (for example
  403, 404, 401 or a timeout), the error is logged with the `thingId` and the
  tool moves on to the next Thing. There is no retry. At the end the tool logs
  how many Things failed and exits with status 1. That summary is not logged if
  the run stops earlier because the token could not be renewed between two
  groups of deletions.
- **Authentication failures** (wrong credentials, unreachable identity
  provider, timeout, unexpected response) are logged and stop the run with exit
  status 1. The provider's error description is not logged, only the HTTP status
  or the connection error. The user name and password are sent to the identity
  provider on every run (`password` grant).
- **Timeouts are handled like other request errors, but not configured.** The
  tool sets no timeouts or retries (aiohttp defaults apply, including a total
  timeout of 5 minutes per request). When a request exceeds it, the error is
  caught in the search (the run stops with exit status 1), in each `DELETE` (a
  failed deletion, counted and skipped) and in the token requests (a failed
  authentication or renewal). The timeout error has no description, so the log
  line may end with an empty `error:`. A failure to end the OIDC session is
  only a warning.
- **Other errors are not handled.** Only `aiohttp` client errors and timeouts
  are caught. Errors such as a response body that is not valid JSON are not
  handled by the tool and are not covered by the messages above.
- **Ctrl+C is handled.** At the confirmation prompt it counts as a refusal
  (exit status 1, nothing deleted); during the search or the deletion it
  cancels the run with `ERROR: Interrupted by the user` and exit status 130.
  In both cases the HTTP session is closed and the OIDC session is ended. Things
  already deleted before the interruption are not restored.
- **Sequential deletion.** Things are deleted one request at a time, so large
  clean-ups take time proportional to the number of Things.
- **Permissions are those of the OIDC user.** Things the user cannot see are not
  found, and Things it can see but not delete are reported as failed (see
  [Required permissions](#required-permissions)).
- **Concurrent runs are not prevented.** There is no locking. The tool is meant
  to be run periodically (system cron or Kubernetes CronJob, with `-y`) or by
  hand; the repository provides no container image, Helm chart or CronJob
  manifest for it.

Exit status 0 means that no `DELETE` failed; it does not prove that the
selection was the intended one, so check the result in Ditto afterwards.

## Project structure

```
namespace_eraser/
├── main.py                 # Entry point: orchestrates login, search, confirmation and deletion
├── args.py                 # Command-line parser and arguments (--namespaces, --query, -y/--yes)
├── settings.py             # Settings: config.toml + environment variables
├── oidc.py                 # OIDC login, token refresh and logout (Auth class, Tokens model)
├── ditto.py                # Authenticated HTTP session for the Ditto API
├── search.py               # Ditto things search with cursor (SearchResponse model)
├── confirm.py              # Deletion summary and confirmation prompt
├── delete.py               # Ditto thing deletion, in batches
├── config.toml.example     # Configuration template
├── pyproject.toml          # Project metadata and dependencies
├── uv.lock                 # Locked dependencies
├── .python-version         # Python version (3.13)
├── devenv.nix / devenv.yaml            # Optional devenv environment
└── docs/                   # User and programmer manuals
```

| File | Responsibility |
| :--- | :--- |
| `main.py` | Entry point. `main()` only orchestrates the flow: `Auth.login()`, `open_session()`, `find_things()`, `confirm_deletion()` and `delete_all()`, and in a `finally` closes the HTTP session and ends the OIDC session. When run as a script it configures logging, calls `parse_args()`, validates the configuration with `settings.check()` (printing the message and exiting with status 1 if it fails) and sets the exit status (`asyncio.run()` is inside a `try`/`except KeyboardInterrupt`: Ctrl+C logs `Interrupted by the user` and gives exit status 130). |
| `args.py` | Defines the `Bulk Things Eraser` argument parser (`--namespaces`, `--query` and `-y`/`--yes`), the `Arguments` dataclass and `parse_args()`, which ignores blank values and rejects the absence of filters with a usage error (exit status 2). |
| `settings.py` | `Settings` and `OidcSettings` models; environment variables take priority over `config.toml` (`CONFIG_FILE`, next to `main.py`). `Settings.missing()` lists the mandatory settings that are not set and `Settings.check()` raises `SettingsError` (message `Missing configuration: ...`) if any is missing. A module-level `settings` instance is created at import time. |
| `oidc.py` | `get_tokens()` (password grant), `refresh_token()` (refresh grant) and `revoke_tokens()` (OIDC logout, best effort); each opens its own short-lived HTTP session. Connection and timeout errors and token responses with missing fields or fields of an unexpected type (including a password-grant response without `refresh_token`) make `get_tokens()` and `refresh_token()` return `None`. On top of them, the `Auth` class holds the tokens: `login()`, `headers` (the `Authorization: Bearer` header), `ensure_fresh()` (renews the access token when less than `MARGIN`, 30 s, remain and updates the session headers) and `logout()`. |
| `ditto.py` | `open_session()`: creates the shared `aiohttp` session pointed at `<base_url>/api/2/` with the access-token header. |
| `search.py` | `get_things()`: builds the form body and returns a `SearchResponse` (list of `thingId` plus optional `cursor`), or `None` if the request failed (HTTP, connection or timeout error). `find_things()` searches all pages, with `ensure_fresh()` before each page, without deleting anything, and returns `None` if the token cannot be renewed or the search fails. |
| `confirm.py` | `confirm_deletion()`: prints the summary (up to `PREVIEW_SIZE`, 10, identifiers) and asks `[y/N]`; refuses when the input is not interactive; during the prompt it restores the default SIGINT handler, so Ctrl+C interrupts at once and is treated as a refusal (blank line, returns `False`); with `-y`/`--yes` it only logs the `N thing(s) found, deleting (-y/--yes given)` line. |
| `delete.py` | `delete_thing()` / `delete_things()`: one `DELETE` per Thing with the `thingId` URL-encoded, announced with a flushed `Deleting thing <thingId>` line; failures (HTTP, connection or timeout) are logged and counted, and `delete_things()` returns how many failed. `delete_all()` deletes in groups of `BATCH_SIZE` (50) with `ensure_fresh()` before each group, and returns the number of failures, or `None` if the token cannot be renewed. |

## Further documentation

The user and programmer manuals are in [`docs/`](docs/), in English and
Portuguese:

| Document | English | Portuguese |
| :--- | :--- | :--- |
| User manual | [docs/user.md](docs/user.md) | [docs/user_pt.md](docs/user_pt.md) |
| Programmer manual | [docs/programmer.md](docs/programmer.md) | [docs/programmer_pt.md](docs/programmer_pt.md) |

The diagrams used by the programmer manual (control flow, sequence and
dependency diagrams) are in [`docs/figs/`](docs/figs/).

## Later additions to the delivered manual

Compared with the Namespace Remover chapters of the delivered manuals (D2.A),
the current version adds:

- **Confirmation.** In a terminal, the commands of those manuals now show a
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
