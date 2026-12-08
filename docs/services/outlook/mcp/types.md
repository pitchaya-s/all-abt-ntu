# Outlook MCP data types

[Service overview](../index.md) · [All MCP tools](index.md)

These types define nested tool inputs and results. The Required column reflects the advertised MCP schema. A field can allow `null` even when it is required.

<a id="mcp-type-inboxmessage"></a>
## `InboxMessage`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` or `null` | No | Identifier for reading or acting on this message. Default `null`. |
| `sender` | `string` or `null` | No | Sender name from the row. Null for sent mail and drafts. Default `null`. |
| `sender_email` | `string` or `null` | No | Sender address from the row. Default `null`. |
| `recipients` | `string` or `null` | No | Who the message is addressed to, for sent mail and drafts. Default `null`. |
| `subject` | `string` or `null` | No | Subject shown on the row. Default `null`. |
| `received` | `string` or `null` | No | When the message was received or sent, as Outlook states it. A full date and time for most rows, such as `Mon 12/7/2026 9:42 PM`, and the short date Outlook shows for a pinned row. Default `null`. |
| `received_at` | `string` or `null` | No | `received` as an ISO 8601 date, with the time when Outlook states one, such as `2026-12-07T21:42`. It is in the mailbox's own time zone and has no offset. Null when Outlook does not state the full date. Default `null`. |
| `preview` | `string` or `null` | No | Preview snippet from the message list. Default `null`. |
| `unread` | `boolean` or `null` | No | Read state if Outlook exposes it. Default `null`. |
| `draft` | `boolean` or `null` | No | Whether the row is a draft. Outlook opens a draft for editing, so it cannot be read as a message. Default `null`. |
| `pinned` | `boolean` or `null` | No | Whether the row is pinned to the top of its folder. Default `null`. |
| `flagged` | `boolean` or `null` | No | Whether the row is flagged. Default `null`. |
| `has_attachments` | `boolean` or `null` | No | Whether Outlook marks the row as having attachments. A message that only links to a file in SharePoint or OneDrive is not marked. Default `null`. |
| `conversation_collapsed` | `boolean` or `null` | No | `true` for a collapsed conversation, which can hold several messages, and `false` for an expanded one when Outlook exposes the state. Default `null`. |
| `display_lines` | Array of `string` | No | Visible text lines from the row. |
| `accessible_label` | `string` or `null` | No | Accessible name of the row. Default `null`. |

<a id="mcp-type-outlookaction"></a>
## `OutlookAction`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `kind` | `"click"`, `"double_click"`, `"right_click"`, `"hover"`, `"fill"`, `"press"`, `"select"`, `"check"`, `"uncheck"`, `"upload"`, `"download"` | Yes | Browser action to perform. |
| `role` | `"button"`, `"link"`, `"tab"`, `"menuitem"`, `"menuitemcheckbox"`, `"menuitemradio"`, `"option"`, `"treeitem"`, `"row"`, `"gridcell"`, `"columnheader"`, `"listitem"`, `"checkbox"`, `"radio"`, `"switch"`, `"textbox"`, `"searchbox"`, `"combobox"`, `"spinbutton"` | Yes | Role copied from the workspace result. |
| `name` | `string` | Yes | Exact visible name copied from the workspace result. 1 through 320 characters. |
| `occurrence` | `integer` or `null` | No | One-based match to use when several controls have the same role and name. Default `null`. Minimum 1. |
| `value` | `string` | No | Text, key, option label, or local file path used by the action. Default `""`. Maximum 30,000 characters. |

Copy the role and name from the current Outlook page. The workspace reference shows which values to supply for each action kind. [Workspace actions](workspace.md#action-values)

<a id="mcp-type-outlookattachment"></a>
## `OutlookAttachment`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `name` | `string` | Yes | File name, as `outlook_download_attachment` expects it. |
| `size` | `string` or `null` | No | Size as Outlook states it, such as `345 KB`. Default `null`. |

<a id="mcp-type-outlookbatchread"></a>
## `OutlookBatchRead`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID that was asked for. |
| `conversation` | [Result of `outlook_read_message`](mail.md#outlook_read_message) or `null` | No | The conversation, when it was read. Default `null`. |
| `error` | `string` or `null` | No | Why the conversation could not be read. Null when it was read. Default `null`. |

<a id="mcp-type-outlookcontact"></a>
## `OutlookContact`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `first_name` | `string` | Yes | Contact's given name. 1 through 320 characters. |
| `last_name` | `string` | No | Surname. Supply an empty string to clear it during an update. Default `""`. Maximum 320 characters. |
| `email` | `string` or `null` | No | Contact address. Supply null to clear it during an update. Default `null`. 3 through 254 characters. Pattern `^[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+$`. |

<a id="mcp-type-outlookcontrol"></a>
## `OutlookControl`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `role` | `string` | Yes | Role of the visible control. |
| `name` | `string` | Yes | Displayed or accessible control name. |
| `occurrence` | `integer` | No | One-based index among controls sharing the role and name. Default `1`. |

<a id="mcp-type-outlookevent"></a>
## `OutlookEvent`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `title` | `string` | Yes | Appointment title. Minimum 1 character. |
| `start` | `string` | Yes | Local start time, to the minute, without a time zone suffix. Format `date-time`. |
| `end` | `string` | Yes | Local end time, after the start, to the minute, without a time zone suffix. Format `date-time`. |

For appointment writes, use the start and end time zones shown by Outlook. [Calendar tools](calendar.md)

<a id="mcp-type-outlookeventpreview"></a>
## `OutlookEventPreview`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `event` | [`OutlookEvent`](#mcp-type-outlookevent) | Yes | Title and times read back from Outlook. |
| `start_zone` | `string` | Yes | Displayed time zone for the start. |
| `end_zone` | `string` | Yes | Displayed time zone for the end. |

<a id="mcp-type-outlookeventtarget"></a>
## `OutlookEventTarget`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `label` | `string` | Yes | Exact accessible event name from the calendar workspace. 1 through 320 characters. |
| `title` | `string` | Yes | Current event title, verified before an edit or deletion. 1 through 320 characters. |

<a id="mcp-type-outlookfolder"></a>
## `OutlookFolder`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `name` | `string` | Yes | Folder name shown in Outlook. |
| `path` | `string` | Yes | The name with its parent folders, such as `Deleted Items/Projects`. It tells apart folders that share a name. |
| `selected` | `boolean` | Yes | Whether this folder is currently selected. |
| `item_count` | `integer` or `null` | No | Messages in the folder. A listing row can be a conversation of several. Default `null`. |
| `unread_count` | `integer` or `null` | No | Unread messages in the folder. Default `null`. |

<a id="mcp-type-outlooklink"></a>
## `OutlookLink`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `text` | `string` or `null` | No | Text of the link, or the description of its image. Default `null`. |
| `url` | `string` | Yes | Web or mail address the link leads to, with Outlook's link protection removed. |

<a id="mcp-type-outlookmessagebody"></a>
## `OutlookMessageBody`

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `item_id` | `string` or `null` | No | Outlook's own mark for this one message of the conversation. It stays the same when the conversation is read again or moved. Null when Outlook shows none. Default `null`. |
| `sender` | `string` or `null` | No | Sender shown in the reading pane. Default `null`. |
| `to` | Array of `string` | No | Names on the To line, as displayed. Outlook shows names here and not addresses. |
| `cc` | Array of `string` | No | Names on the Cc line, as displayed. |
| `received` | `string` or `null` | No | Visible time or date label. Default `null`. |
| `received_at` | `string` or `null` | No | `received` as an ISO 8601 date and time in the mailbox's own time zone, without an offset. Null when Outlook's date can be read with the day or the month first and nothing settles which. Default `null`. |
| `subject` | `string` or `null` | No | Message subject or conversation subject. Default `null`. |
| `body` | `string` or `null` | No | Requested portion of the rendered plain-text body. Empty for a message without text. Null means unavailable. Default `null`. |
| `body_length` | `integer` or `null` | No | Total rendered character count before slicing. Default `null`. |
| `next_body_offset` | `integer` or `null` | No | Character offset for the next portion. Null ends this body. Default `null`. |
| `automatic_reply` | `boolean` | No | Whether this entry is an automatic reply, such as an out-of-office notice. Default `false`. |
| `attachments` | Array of [`OutlookAttachment`](#mcp-type-outlookattachment) | No | Files and pictures attached to this message. |
| `links` | Array of [`OutlookLink`](#mcp-type-outlooklink) | No | Where the body's links lead, up to 40, each listed once. Returned with the first part of a body, when `body_offset` is 0. |
