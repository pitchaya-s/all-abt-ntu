# Outlook people CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/people.md)

| Command | What it does |
| --- | --- |
| [`ntu outlook people`](#cmd-outlook-people) | Open the People workspace |
| [`ntu outlook people list`](#cmd-outlook-people-list) | List visible personal contacts |
| [`ntu outlook people create`](#cmd-outlook-people-create) | Create a personal contact |
| [`ntu outlook people update`](#cmd-outlook-people-update) | Update supplied fields on a personal contact |
| [`ntu outlook people delete`](#cmd-outlook-people-delete) | Delete the selected personal contact |

Use the exact contact name from `people list` to update or delete. Give `--last-name ""` to clear the surname. Use the Outlook workspace for contact details, directory search, contact lists, and additional contact fields. [Workspace commands](workspace.md)

## Command details

<a id="cmd-outlook-people"></a>
### `ntu outlook people`

Open the People workspace to inspect personal contacts and the controls available in your account.

#### Usage

```sh
ntu outlook people --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The workspace result includes `area`, `text`, `controls`, and control pagination fields.

[Related MCP fields](../mcp/workspace.md#outlook_workspace)

<a id="cmd-outlook-people-list"></a>
### `ntu outlook people list`

Read the personal contact names exposed by the current list. Use the exact displayed name for an update or deletion.

#### Usage

```sh
ntu outlook people list --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The `contacts` array contains display names.

[Related MCP fields](../mcp/people.md#outlook_list_contacts)

<a id="cmd-outlook-people-create"></a>
### `ntu outlook people create`

Create a personal contact with a given name and optional surname and email address.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook people create --first-name Taylor --last-name Example --email taylor@example.invalid
```

#### Arguments and options

- `--first-name` — **Required.** Given name for the contact. Supply a nonblank value of up to 320 characters.
- `--last-name` — Surname for the contact, up to 320 characters.
- `--email` — Email address for the contact.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the display `name` and an `outcome` of `created` or `unconfirmed`.

[Related MCP fields](../mcp/people.md#outlook_create_contact)

<a id="cmd-outlook-people-update"></a>
### `ntu outlook people update`

Find the personal contact by its exact name and update the supplied fields. Omit the optional surname or email to preserve it. Pass `--last-name ""` to clear a surname.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook people update "Taylor Example" --first-name Taylor --last-name "New Example"
```

#### Arguments and options

- `NAME` — **Required.** Exact contact display name from `people list`.
- `--first-name` — **Required.** Given name for the contact. Supply a nonblank value of up to 320 characters.
- `--last-name` — Surname for the contact, up to 320 characters.
- `--email` — Email address for the contact.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the resulting display `name` and an `outcome` of `updated` or `unconfirmed`.

[Related MCP fields](../mcp/people.md#outlook_update_contact)

<a id="cmd-outlook-people-delete"></a>
### `ntu outlook people delete`

Delete one visible personal contact identified by the exact display name from `people list`.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook people delete "Taylor Example"
```

#### Arguments and options

- `NAME` — **Required.** Exact contact display name from `people list`.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the contact `name` and an `outcome` of `deleted` or `unconfirmed`.

[Related MCP fields](../mcp/people.md#outlook_delete_contact)
