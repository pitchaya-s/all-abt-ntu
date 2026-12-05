# Outlook calendar MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [Data types](types.md) · [CLI reference](../cli/calendar.md)

| Tool | Inputs | Result |
| --- | --- | --- |
| [`outlook_calendar_view`](#outlook_calendar_view) | None | Event labels and controls in the current calendar view |
| [`outlook_read_calendar_event`](#outlook_read_calendar_event) | `target` | Appointment details and displayed time zones |
| [`outlook_create_calendar_event`](#outlook_create_calendar_event) | `event` | New personal appointment and save outcome |
| [`outlook_update_calendar_event`](#outlook_update_calendar_event) | `target`, `event` | Updated title, start and end times, and save outcome |
| [`outlook_delete_calendar_event`](#outlook_delete_calendar_event) | `target` | Selected personal appointment and deletion outcome |

Supply `target` with the exact visible event control `label` and its current `title`. Supply `event` with `title`, `start`, and `end`. Times use local ISO datetime strings such as `2026-12-07T09:00` in the Outlook calendar's time zone. Navigate the calendar through the workspace to reach another date or view.

Use the Outlook workspace for calendar sharing, recurring and all-day events, meetings with attendees, reminders, and invitation responses. [Workspace tools](workspace.md) · [Outlook Calendar](https://support.microsoft.com/en-us/accessibility/outlook/basic-tasks-using-a-screen-reader-with-the-calendar-in-outlook)

## Tool details

### `outlook_calendar_view`

Open the Outlook calendar and return the visible appointment labels, text, and controls. Copy the exact label of an appointment from `controls` for use in `target.label`. Use the workspace to change the date or view.

**Example arguments**

```json
{}
```

**Inputs**

Pass an empty argument object.

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `area` | `"mail"`, `"calendar"`, `"people"`, `"tasks"`, `"settings"` | Yes | Active Outlook area. |
| `text` | `string` | Yes | Visible page text, up to 16,000 characters. |
| `controls` | Array of [`OutlookControl`](types.md#mcp-type-outlookcontrol) | Yes | Current page of named visible controls. |
| `controls_offset` | `integer` | No | Zero-based position of the first returned control. Default `0`. |
| `next_controls_offset` | `integer` or `null` | No | Offset for another page of controls or null. Default `null`. |
| `file_saved` | `string` or `null` | No | Local path returned after a download or null. Default `null`. |

[`ntu outlook calendar`](../cli/calendar.md#cmd-outlook-calendar) · [`ntu outlook calendar list`](../cli/calendar.md#cmd-outlook-calendar-list)

### `outlook_read_calendar_event`

Read the current title, start and end times, and displayed time zones for a visible appointment. Supply the exact label from the calendar view and the current title shown in Outlook.

**Example arguments**

```json
{"target": {"label": "Project check-in, Monday at 9 AM", "title": "Project check-in"}}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `target` | [`OutlookEventTarget`](types.md#mcp-type-outlookeventtarget) | Yes | Current appointment label and title. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `event` | [`OutlookEvent`](types.md#mcp-type-outlookevent) | Yes | Title and times read back from Outlook. |
| `start_zone` | `string` | Yes | Displayed time zone for the start. |
| `end_zone` | `string` | Yes | Displayed time zone for the end. |

[`ntu outlook calendar show`](../cli/calendar.md#cmd-outlook-calendar-show)

### `outlook_create_calendar_event`

Create a timed personal appointment using Outlook's calendar editor. Supply local start and end times to the minute. The result echoes Outlook's displayed times and time zones. Check the calendar if the save is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{
  "event": {
    "title": "Project check-in",
    "start": "2026-12-07T09:00",
    "end": "2026-12-07T09:30"
  }
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `event` | [`OutlookEvent`](types.md#mcp-type-outlookevent) | Yes | New appointment title and times. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"unconfirmed"` | Yes | Observed calendar action outcome. |
| `event` | [`OutlookEventPreview`](types.md#mcp-type-outlookeventpreview) | Yes | Appointment details and displayed time zones. |

[`ntu outlook calendar create`](../cli/calendar.md#cmd-outlook-calendar-create)

### `outlook_update_calendar_event`

Find the visible appointment by its exact label and verify its current title before editing. Supply the full new title, start time, and end time. Use the appointment's displayed time zones. Check the calendar if the update is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{
  "target": {
    "label": "Project check-in, Monday at 9 AM",
    "title": "Project check-in"
  },
  "event": {
    "title": "Project check-in",
    "start": "2026-12-07T09:00",
    "end": "2026-12-07T09:45"
  }
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `target` | [`OutlookEventTarget`](types.md#mcp-type-outlookeventtarget) | Yes | Current appointment label and title. |
| `event` | [`OutlookEvent`](types.md#mcp-type-outlookevent) | Yes | New appointment title and times. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"unconfirmed"` | Yes | Observed calendar action outcome. |
| `event` | [`OutlookEventPreview`](types.md#mcp-type-outlookeventpreview) | Yes | Appointment details and displayed time zones. |

[`ntu outlook calendar update`](../cli/calendar.md#cmd-outlook-calendar-update)

### `outlook_delete_calendar_event`

Delete a timed personal appointment selected by its exact label and current title. The result includes the appointment's details and the observed deletion outcome. Check the calendar if the result is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{"target": {"label": "Project check-in, Monday at 9 AM", "title": "Project check-in"}}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `target` | [`OutlookEventTarget`](types.md#mcp-type-outlookeventtarget) | Yes | Current appointment label and title. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"unconfirmed"` | Yes | Observed calendar action outcome. |
| `event` | [`OutlookEventPreview`](types.md#mcp-type-outlookeventpreview) | Yes | Appointment details and displayed time zones. |

[`ntu outlook calendar delete`](../cli/calendar.md#cmd-outlook-calendar-delete)
