# One Stop: Dashboard and sign-in CLI commands

[One Stop overview](../index.md) · [All One Stop CLI topics](index.md) · [MCP reference](../mcp/index.md)

View your One Stop homepage, including pending actions and upcoming appointments, or check that sign-in works.

```sh
ntu onestop dashboard
```

Replace capitalized placeholders with values returned by the service. Use `--help` after a command for its current options. Choose a command to see its arguments, examples and result fields.

| Command | What it does |
| --- | --- |
| [`ntu onestop dashboard`](account.md#cmd-onestop-dashboard) | Read your One Stop homepage: announcements, pending actions, upcoming appointments and popular links. |
| [`ntu onestop auth status`](account.md#cmd-onestop-auth-status) | Sign in to One Stop and report whether access is verified. |

## Command details

<a id="cmd-onestop-dashboard"></a>
### `ntu onestop dashboard`

Read your One Stop homepage: announcements, pending actions, upcoming appointments and popular links.

#### Usage

```sh
ntu onestop dashboard
```

Use `ntu onestop dashboard --help` for the current interface.

#### Arguments and options

- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `retrieved_at`, `source_url`, `cached`, `announcements`, `actions`, `appointments`, `popular_links`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/account.md#onestop_get_dashboard).

<a id="cmd-onestop-auth-status"></a>
### `ntu onestop auth status`

Sign in to One Stop and report whether access is verified.

#### Usage

```sh
ntu onestop auth status
```

Use `ntu onestop auth status --help` for the current interface.

#### Arguments and options

- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `credentials_configured`, `credential_storage`, `credential_error`, `session_verified`, `last_verified_at`, `session_storage`, `cache_ttl_seconds`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/catalog.md#onestop_auth_status).
