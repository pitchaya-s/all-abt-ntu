# Outlook tasks CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/tasks.md)

| Command | What it does |
| --- | --- |
| [`ntu outlook tasks`](#cmd-outlook-tasks) | Open the Microsoft To Do workspace |
| [`ntu outlook tasks list`](#cmd-outlook-tasks-list) | Show tasks in the current or named To Do list |
| [`ntu outlook tasks add`](#cmd-outlook-tasks-add) | Create a task |
| [`ntu outlook tasks rename`](#cmd-outlook-tasks-rename) | Rename a task |
| [`ntu outlook tasks complete`](#cmd-outlook-tasks-complete) | Mark a task complete |
| [`ntu outlook tasks reopen`](#cmd-outlook-tasks-reopen) | Mark a completed task incomplete |
| [`ntu outlook tasks delete`](#cmd-outlook-tasks-delete) | Delete a selected task |

Supply the exact list name and task title shown in To Do. Omitting `--list` uses the current list. Open the completed section in the workspace if the task you want to reopen is hidden.

Use the Outlook workspace to manage lists, sharing, due dates, reminders, recurring tasks, steps, notes, and importance. [Workspace commands](workspace.md)

## Command details

<a id="cmd-outlook-tasks"></a>
### `ntu outlook tasks`

Open Microsoft To Do to inspect the current list and the visible list controls.

#### Usage

```sh
ntu outlook tasks --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The workspace result includes `area`, `text`, `controls`, and control pagination fields.

[Related MCP fields](../mcp/workspace.md#outlook_workspace)

<a id="cmd-outlook-tasks-list"></a>
### `ntu outlook tasks list`

Read the visible tasks in the named or current list. Copy a title from the returned text or task control for related operations.

#### Usage

```sh
ntu outlook tasks list --list "Work" --json
```

#### Arguments and options

- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The workspace result contains the current list's visible `text` and `controls`.

[Related MCP fields](../mcp/tasks.md#outlook_list_tasks)

<a id="cmd-outlook-tasks-add"></a>
### `ntu outlook tasks add`

Add a task to the named or current To Do list. The command verifies that the new task appears before reporting creation.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook tasks add "Review meeting notes" --list "Work"
```

#### Arguments and options

- `TITLE` — **Required.** Title of the new task.
- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the task `name` and an `outcome` of `created` or `unconfirmed`.

[Related MCP fields](../mcp/tasks.md#outlook_create_task)

<a id="cmd-outlook-tasks-rename"></a>
### `ntu outlook tasks rename`

Rename one visible task. Supply the current task title and the replacement title.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook tasks rename "Review meeting notes" "Review project notes" --list "Work"
```

#### Arguments and options

- `TITLE` — **Required.** Exact title of the current task.
- `NEW_TITLE` — **Required.** New title of the task.
- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the replacement `name` and an `outcome` of `updated` or `unconfirmed`.

[Related MCP fields](../mcp/tasks.md#outlook_rename_task)

<a id="cmd-outlook-tasks-complete"></a>
### `ntu outlook tasks complete`

Mark one visible task complete. A task that already shows the completed state returns `completed`.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook tasks complete "Review meeting notes" --list "Work"
```

#### Arguments and options

- `TITLE` — **Required.** Exact title of the current task.
- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the task `name` and an `outcome` of `completed` or `unconfirmed`.

[Related MCP fields](../mcp/tasks.md#outlook_set_task_completion)

<a id="cmd-outlook-tasks-reopen"></a>
### `ntu outlook tasks reopen`

Mark one task incomplete. If the task is hidden, expand the completed section in the same Outlook shell before reopening it.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook tasks reopen "Review meeting notes" --list "Work"
```

#### Arguments and options

- `TITLE` — **Required.** Exact title of the current task.
- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the task `name` and an `outcome` of `reopened` or `unconfirmed`.

[Related MCP fields](../mcp/tasks.md#outlook_set_task_completion)

<a id="cmd-outlook-tasks-delete"></a>
### `ntu outlook tasks delete`

Delete one visible task from the named or current list by its exact title.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook tasks delete "Review meeting notes" --list "Work"
```

#### Arguments and options

- `TITLE` — **Required.** Exact title of the current task.
- `--list` — Exact name of the To Do list. Omit to use the current list.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the task `name` and an `outcome` of `deleted` or `unconfirmed`.

[Related MCP fields](../mcp/tasks.md#outlook_delete_task)
