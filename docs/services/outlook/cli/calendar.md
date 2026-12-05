# Outlook calendar CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/calendar.md)

| Command | What it does |
| --- | --- |
| [`ntu outlook calendar`](#cmd-outlook-calendar) | Open the calendar workspace |
| [`ntu outlook calendar list`](#cmd-outlook-calendar-list) | List events and controls in the current calendar view |
| [`ntu outlook calendar show`](#cmd-outlook-calendar-show) | Read a visible appointment's times and time zones |
| [`ntu outlook calendar create`](#cmd-outlook-calendar-create) | Prepare and review a personal appointment before saving |
| [`ntu outlook calendar update`](#cmd-outlook-calendar-update) | Update an appointment's title and times |
| [`ntu outlook calendar delete`](#cmd-outlook-calendar-delete) | Delete a selected personal appointment |

Use the exact event control `LABEL` from `calendar list` and the appointment's current title. Give `START` and `END` in `YYYY-MM-DD HH:MM` format in the calendar's displayed time zone. Use `ntu outlook shell` to navigate to another calendar view and run these commands in that view.

## Create an appointment

`ntu outlook calendar create` prompts for a title and start and end times in `YYYY-MM-DD HH:MM` format. Enter the times in your Outlook calendar’s time zone. Review the actual dates and time zones Outlook displays before confirming Save. Declining closes the unsaved editor. If Outlook returns `unconfirmed`, check the calendar before retrying.

Use the Outlook workspace for calendar sharing, recurring and all-day events, meetings with attendees, reminders, and invitation responses. [Workspace commands](workspace.md)

## Command details

<a id="cmd-outlook-calendar"></a>
### `ntu outlook calendar`

Open the calendar in the Outlook browser and show the current calendar view. Use the named controls to find an appointment label for `calendar show`, `update`, or `delete`.

#### Usage

```sh
ntu outlook calendar --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The workspace result includes `area`, `text`, `controls`, and control pagination fields.

[Related MCP fields](../mcp/calendar.md#outlook_calendar_view)

<a id="cmd-outlook-calendar-list"></a>
### `ntu outlook calendar list`

List the events and controls exposed by the current Outlook calendar view. In `ntu outlook shell`, navigate the calendar before listing to inspect another date or view.

#### Usage

```sh
ntu outlook calendar list --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The `controls` array includes each visible event label Outlook exposes and the named calendar controls.

[Related MCP fields](../mcp/calendar.md#outlook_calendar_view)

<a id="cmd-outlook-calendar-show"></a>
### `ntu outlook calendar show`

Read one appointment in the current calendar view. Supply the exact control label from `calendar list` and the current title as it appears in Outlook.

#### Usage

```sh
ntu outlook calendar show "Project check-in, Monday at 9 AM" --title "Project check-in" --json
```

#### Arguments and options

- `LABEL` — **Required.** Exact event control label returned by `calendar list`.
- `--title` — **Required.** Current title of the selected appointment.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `event` with `title`, `start`, and `end`, plus `start_zone` and `end_zone`.

[Related MCP fields](../mcp/calendar.md#outlook_read_calendar_event)

<a id="cmd-outlook-calendar-create"></a>
### `ntu outlook calendar create`

Enter a title and local start and end times at the prompts. Review the dates and time zones displayed by Outlook before confirming Save. Declining closes the unsaved editor.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook calendar create
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `outcome` and the Outlook `event` preview with its title, start and end times, and time zones.

[Related MCP fields](../mcp/calendar.md#outlook_create_calendar_event)

<a id="cmd-outlook-calendar-update"></a>
### `ntu outlook calendar update`

Select a visible personal appointment by its exact label and current title. Provide the full new title, start time, and end time in the event's displayed time zones.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook calendar update "Project check-in, Monday at 9 AM" --current-title "Project check-in" --title "Project check-in" --start "2026-12-07 09:00" --end "2026-12-07 09:45"
```

#### Arguments and options

- `LABEL` — **Required.** Exact event control label returned by `calendar list`.
- `--current-title` — **Required.** Current title of the selected appointment.
- `--title` — **Required.** New title of the appointment.
- `--start` — **Required.** New local start time in `YYYY-MM-DD HH:MM` format.
- `--end` — **Required.** New local end time in `YYYY-MM-DD HH:MM` format. The end must follow the start.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `event` and an `outcome` of `updated` or `unconfirmed`.

[Related MCP fields](../mcp/calendar.md#outlook_update_calendar_event)

<a id="cmd-outlook-calendar-delete"></a>
### `ntu outlook calendar delete`

Delete one timed personal appointment in the current calendar view. Use the exact event label and current title.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook calendar delete "Project check-in, Monday at 9 AM" --title "Project check-in"
```

#### Arguments and options

- `LABEL` — **Required.** Exact event control label returned by `calendar list`.
- `--title` — **Required.** Current title of the selected appointment.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `event` and an `outcome` of `deleted` or `unconfirmed`.

[Related MCP fields](../mcp/calendar.md#outlook_delete_calendar_event)
