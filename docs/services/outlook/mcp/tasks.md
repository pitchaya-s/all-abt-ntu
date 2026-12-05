# Outlook tasks MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [Data types](types.md) · [CLI reference](../cli/tasks.md)

| Tool | Inputs | Result |
| --- | --- | --- |
| [`outlook_list_tasks`](#outlook_list_tasks) | Optional `list_name` | Visible task names and To Do controls |
| [`outlook_create_task`](#outlook_create_task) | `title`, optional `list_name` | New task and creation outcome |
| [`outlook_rename_task`](#outlook_rename_task) | `title`, `new_title`, optional `list_name` | Updated task and save outcome |
| [`outlook_set_task_completion`](#outlook_set_task_completion) | `title`, `completed`, optional `list_name` | `completed`, `reopened`, or `unconfirmed` |
| [`outlook_delete_task`](#outlook_delete_task) | `title`, optional `list_name` | Selected task and deletion outcome |

Use the exact To Do list name and task title from `outlook_list_tasks`. Omitting `list_name` uses the current list. If a completed task is hidden, expand the completed section in the workspace first.

Use the Outlook workspace to manage lists, sharing, due dates, reminders, recurring tasks, steps, notes, and importance. [Workspace tools](workspace.md) · [Microsoft To Do](https://support.microsoft.com/en-us/accessibility/todo/use-a-screen-reader-to-work-with-tasks-in-to-do)

## Tool details

### `outlook_list_tasks`

Open the named To Do list and return its visible tasks and controls. Omit `list_name` to inspect the current list. Use visible task titles to target actions and the workspace to expand a hidden completed section.

**Example arguments**

```json
{"list_name": "Work"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `list_name` | `string` or `null` | No | Visible To Do list name. Omit to use the current list. Default `null`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `area` | `"mail"`, `"calendar"`, `"people"`, `"tasks"`, `"settings"` | Yes | Active Outlook area. |
| `text` | `string` | Yes | Visible page text, up to 16,000 characters. |
| `controls` | Array of [`OutlookControl`](types.md#mcp-type-outlookcontrol) | Yes | Current page of named visible controls. |
| `controls_offset` | `integer` | No | Zero-based position of the first returned control. Default `0`. |
| `next_controls_offset` | `integer` or `null` | No | Offset for another page of controls or null. Default `null`. |
| `file_saved` | `string` or `null` | No | Local path returned after a download or null. Default `null`. |

[`ntu outlook tasks list`](../cli/tasks.md#cmd-outlook-tasks-list)

### `outlook_create_task`

Add a task to the named or current To Do list. The tool reports `created` after the task appears. Check the list for the task if the result is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{"title": "Review meeting notes", "list_name": "Work"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `title` | `string` | Yes | Task title in the selected list. 1 through 320 characters. |
| `list_name` | `string` or `null` | No | Visible To Do list name. Omit to use the current list. Default `null`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook tasks add`](../cli/tasks.md#cmd-outlook-tasks-add)

### `outlook_rename_task`

Change the title of one visible task in the named or current list. Supply the current title and the replacement. The result reports the replacement title and update outcome.

The MCP host requests confirmation.

**Example arguments**

```json
{
  "title": "Review meeting notes",
  "list_name": "Work",
  "new_title": "Review project notes"
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `title` | `string` | Yes | Task title in the selected list. 1 through 320 characters. |
| `new_title` | `string` | Yes | Replacement task title. 1 through 320 characters. |
| `list_name` | `string` or `null` | No | Visible To Do list name. Omit to use the current list. Default `null`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook tasks rename`](../cli/tasks.md#cmd-outlook-tasks-rename)

### `outlook_set_task_completion`

Set the selected task's completion state to `true` for completed or `false` to reopen it. To reopen a hidden task, expand the completed section first. If Outlook shows that the state already matches, the tool returns the corresponding outcome without toggling it.

The MCP host requests confirmation.

**Example arguments**

```json
{"title": "Review meeting notes", "list_name": "Work", "completed": true}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `title` | `string` | Yes | Task title in the selected list. 1 through 320 characters. |
| `completed` | `boolean` | Yes | True completes the task. False reopens it. |
| `list_name` | `string` or `null` | No | Visible To Do list name. Omit to use the current list. Default `null`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook tasks complete`](../cli/tasks.md#cmd-outlook-tasks-complete) · [`ntu outlook tasks reopen`](../cli/tasks.md#cmd-outlook-tasks-reopen)

### `outlook_delete_task`

Delete one task identified by its title in the named or current list. Check the list if the deletion is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{"title": "Review meeting notes", "list_name": "Work"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `title` | `string` | Yes | Task title in the selected list. 1 through 320 characters. |
| `list_name` | `string` or `null` | No | Visible To Do list name. Omit to use the current list. Default `null`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook tasks delete`](../cli/tasks.md#cmd-outlook-tasks-delete)
