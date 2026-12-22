# Namespace Remover

Namespace Remover (the project folder and Python package are named
`namespace_eraser` / `namespace-eraser`, and `--help` shows the name
**Bulk Things Eraser**; all of these refer to the same tool) is a command-line
utility that bulk-deletes [Eclipse Ditto](https://www.eclipse.org/ditto/)
Things from a Ditto instance. It authenticates via OIDC (password grant),
searches for Things matching a namespace and/or [RQL filter](https://www.eclipse.org/ditto/basic-rql.html)
query, asks for confirmation and deletes them, with automatic pagination and
token refresh.

It is useful for cleaning up orphaned or outdated entities (e.g., static road
signs or safety barriers) that lack the `expiry_ts` lifecycle attribute and
therefore cannot be garbage-collected by the normal expiry mechanism.

> **_WARNING:_** Deletion is **permanent and cannot be undone**: there is no
> dry-run mode and no undo. Before deleting, the program lists what it found
> and asks for confirmation, but with `-y`/`--yes` there is no confirmation at
> all. `--namespaces` without `--query` deletes **all** Things of those
> namespaces, and `--query` without `--namespaces` acts on every namespace the
> configured OIDC user is allowed to see. Check the filter beforehand and make
> a backup if the data matters.

## Prerequisites

Before using the Namespace Remover, ensure you have:

| Requirement | Version/Details |
| ----------- | --------------- |
| Python | 3.13 or higher |
| Eclipse Ditto | An instance with the Things-Search module enabled and accessible over HTTPS (plain HTTP only for local testing) at `<base_url>/api/2/` |
| OIDC credentials | A Keycloak user with `password` grant access to the Ditto client (the client is used without a secret) |
| Python virtual environment | A configured virtual environment, either using `uv` or any other PEP-518 compliant system |
| Network access | From the machine running the program to `base_url` |

### Required permissions

The OIDC user is the identity under which Ditto evaluates every request. It
must be able to read the Things that should be found (the search only returns
Things the user has access to) and to delete them (the Ditto policies must grant
the user write access to each Thing, and the user must be authorised to use the
Things-Search and Things APIs). Things the user cannot see are never returned
by the search and are therefore never deleted. A Thing the user can see but
not delete causes an error to be logged, and the program continues with the
next Thing.

---

## Installation

```bash
cd namespace_eraser
uv sync
```

`uv sync` creates the `.venv` virtual environment and installs the dependencies
(`aiohttp` and `pydantic-settings`, among others) from `uv.lock`. Then create
the configuration file from the provided example:

```bash
cp config.toml.example config.toml
```

`config.toml` contains credentials. Do not commit it to version control.

---

## Configuration

The Namespace Remover is configured through a `config.toml` file placed in the
project root (where `main.py` is located), regardless of the directory the
program is launched from. The starting point is the provided
`config.toml.example`. Using `config.toml` is the recommended way to configure
the program; environment variables are the alternative. The structure is as follows:

| Setting | Type | Default | Description |
| ------- | ---- | ------- | ----------- |
| `base_url` | URL | `""` (required) | Base URL of the Eclipse Ditto instance, with scheme and no trailing slash (e.g. `https://ditto.example.com`). This is used for both the OIDC token endpoint and the Ditto API. |
| `[oidc]` | Object | — | OIDC authentication credentials. See below. |

### OIDC Object

| Setting | Type | Default | Description |
| ------- | ---- | ------- | ----------- |
| `realm` | String | `""` (required) | Keycloak realm that the user belongs to. |
| `username` | String | `""` (required) | OIDC username. |
| `password` | String | `""` (required) | OIDC password. |
| `client_id` | String | `""` (required) | OIDC client ID. |
| `scope` | String | `"openid"` | OIDC scope to request. The default `openid` is sufficient for most setups. |

`base_url`, `oidc.realm`, `oidc.username`, `oidc.password` and `oidc.client_id`
are mandatory. If any of them is missing (neither in `config.toml` nor in an
environment variable), the program exits with status 1 and a message such as:

```
Missing configuration: base_url, oidc.realm. Set them in config.toml (next to main.py) or via environment variables.
```

### Example `config.toml`

```toml
base_url = "https://ditto.example.com"

[oidc]
realm = "my-realm"
username = "my-user"
password = "s3cret"
client_id = "ditto"
# scope = "openid"   # optional, defaults to "openid"
```

---

## CLI Arguments

The program accepts the following command-line arguments:

| Argument | Type | Description |
| -------- | ---- | ----------- |
| `--namespaces` | List of strings (zero or more) | Namespace(s) to filter by. Only Things whose `thingId` matches any of these namespaces will be deleted. If no `--query` is given, **all** Things in the specified namespaces are deleted. |
| `--query` | String | A [Ditto RQL filter](https://www.eclipse.org/ditto/basic-rql.html) string. Only Things matching the filter will be deleted. When combined with `--namespaces`, the intersection of both criteria is used. If no `--namespaces` is given, it acts on all namespaces the OIDC user can see. |
| `-y`, `--yes` | Flag | Skips the interactive confirmation and deletes the matching Things right away, with no summary. Required when the program is not run from an interactive terminal (e.g. from cron). |

> **_NOTE:_** At least one of `--namespaces` and `--query` is required. If
> neither is provided, the program does not delete anything: it exits with a
> usage error (exit status 2) before contacting the identity provider or Ditto.
> An empty or blank value (`--namespaces` with no values, `--query ""`) counts
> as not provided; for example, `--namespaces example --query ""` deletes every
> Thing of `example`.

---

## Workflow

The program follows this sequence of operations:

1. **Authenticate** — Performs an OIDC password grant against `<base_url>/auth/realms/<realm>/protocol/openid-connect/token` to obtain an access token and a refresh token. If this fails, the program stops with exit status 1.
2. **Search** — Sends a POST request to `<base_url>/api/2/search/things` with the provided namespaces and/or filter query. The response contains a list of `thingId` values and, if there are more results, a cursor for pagination. If the search fails, the program stops with exit status 1 and nothing is deleted.
3. **Paginate** — If a cursor was returned, repeats step 2 with the cursor until no more results remain. **All pages are searched before anything is deleted**, and the identifiers found are kept in memory. If no Thing was found, the program ends with exit status 0 without asking anything.
4. **Confirm** — Unless `-y`/`--yes` was given, the program prints a summary and asks for confirmation (see [Confirmation](#confirmation)). If the deletion is not confirmed, nothing is deleted.
5. **Delete** — Sends a DELETE request for each found `thingId` to `<base_url>/api/2/things/<thingId>`, one at a time, in groups of 50. A failed DELETE is logged and the program moves on to the next Thing.
6. **Refresh** — Before each search page (including the first) and before each group of 50 deletions, checks whether the access token has less than 30 seconds left before expiring. If so, it refreshes the token using the stored refresh token before continuing. If the token cannot be renewed, the program stops with exit status 1; if this happens between two groups of deletions, the Things already deleted stay deleted and the remaining ones are not deleted.
7. **Finish** — Whatever the outcome once authenticated (success, error, abort or interruption with Ctrl+C), the HTTP session is closed and the OIDC session is ended with a request to `<base_url>/auth/realms/<realm>/protocol/openid-connect/logout`, which invalidates the refresh token. If this request fails, only a warning is shown.

### Confirmation

Unless `-y`/`--yes` is given, after the search the program prints the number of
Things found, the filters and up to 10 example identifiers, and asks whether to
proceed:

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

If there are more than 10 Things, the list ends with `... and N more`. With
only `--query`, the `namespaces` line shows `(all)`; with only `--namespaces`,
the `query` line shows `(none)`.

- Only `y` or `yes` (in any capitalisation) continues. Any other answer, an
  empty answer (Enter) or end of input aborts with `Aborted, nothing was deleted`
  and exit status 1. Ctrl+C at the prompt interrupts it immediately (without
  waiting for Enter) and counts as a refusal: a blank line is printed and the
  program aborts as above (exit status 1, nothing deleted, OIDC logout done).
- If the input is not an interactive terminal (cron, CI, pipe, `< /dev/null`)
  and `-y`/`--yes` was not given, the program prints the summary, reports that
  confirmation is required and ends with exit status 1 without deleting
  anything. In scripts, always pass `-y`/`--yes`.
- With `-y`/`--yes` no summary is printed: the program only logs
  `N thing(s) found, deleting (-y/--yes given)` and deletes right away.

---

## Usage

### Basic usage

Delete all Things in a single namespace:

```bash
uv run main.py --namespaces example
```

Delete Things in multiple namespaces:

```bash
uv run main.py --namespaces example org.other
```

Delete Things matching a filter query within a namespace:

```bash
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'
```

Delete Things matching a filter query across all namespaces (use with caution):

```bash
uv run main.py --query 'like(thingId,"*test*")'
```

Delete without asking for confirmation (for scripts and cron; there is no
summary and no chance to abort):

```bash
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")' -y
```

Quote the RQL expression so that the shell does not interpret parentheses or
quotation marks.

### Output

The program writes `INFO`, `WARNING` and `ERROR` log messages to standard error,
in the format `LEVEL: message`. The confirmation summary and prompt, and one
`Deleting thing <thingId>` line for each Thing, are written to standard output.
The latter is printed just before the DELETE request, so it also appears for
Things whose deletion then fails.

Examples of messages (standard error):

```
INFO: No things found, stopping
INFO: Aborted, nothing was deleted
ERROR: Interrupted by the user
WARNING: The token is about to expire. Renewing the token
ERROR: failed to delete thing example:sign-002 with error: 403, message='Forbidden', url='https://ditto.example.com/api/2/things/example:sign-002'
ERROR: 1 thing(s) could not be deleted
ERROR: Could not authenticate, stopping
ERROR: Stopping, nothing was deleted
```

### Exit status

| Status | Meaning |
| ------ | ------- |
| `0` | The run finished and no DELETE failed (this includes "No things found"). |
| `1` | Missing configuration; authentication failed; token renewal failed; the search failed (nothing was deleted); the deletion was not confirmed, or the input is not an interactive terminal and `-y`/`--yes` was not given (nothing was deleted); or at least one DELETE failed (reported at the end, after all Things were processed). Ctrl+C at the confirmation prompt also gives 1. |
| `2` | Usage error: neither `--namespaces` nor `--query` was given (or both are empty), or an invalid argument. Nothing is deleted. |
| `130` | Interrupted with Ctrl+C during the search or the deletion (`ERROR: Interrupted by the user`; no traceback). Things already deleted stay deleted; the HTTP session is closed and the OIDC session is ended. |

---

## Environment variable configuration

Because the project uses [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/),
all `config.toml` fields can be overridden via environment variables, which take
priority over the file. Nested fields use a double underscore (`__`) as the
delimiter.

| Environment variable | Corresponding field |
| ------------------- | ------------------- |
| `BASE_URL` | `base_url` |
| `OIDC__REALM` | `oidc.realm` |
| `OIDC__USERNAME` | `oidc.username` |
| `OIDC__PASSWORD` | `oidc.password` |
| `OIDC__CLIENT_ID` | `oidc.client_id` |
| `OIDC__SCOPE` | `oidc.scope` |

Example:

```bash
BASE_URL="https://ditto.example.com" \
OIDC__REALM="my-realm" \
OIDC__USERNAME="admin" \
OIDC__PASSWORD="s3cret" \
OIDC__CLIENT_ID="ditto" \
uv run main.py --namespaces example
```

---

## Execution notes

```bash
uv run main.py --namespaces example
```

Or, inside the virtual environment created by `uv sync`:

```bash
python main.py --namespaces example
```

The `config.toml` file must be in the project root directory (alongside
`main.py`). Environment variable overrides can be used in addition to or
instead of the configuration file.

The program performs a single run and exits. It can be run periodically, as a
system cron job or a Kubernetes CronJob, or by hand. In a script or scheduled
run (without a terminal), pass `-y`/`--yes`, otherwise it deletes nothing and
exits with status 1. The repository provides no CronJob manifest.

---

## Later additions to the delivered manual

Compared with the Namespace Remover chapter of the delivered User Manual (D2.A,
chapter 12), the current version adds:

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
