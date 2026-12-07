# Outlook mail MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [Data types](types.md) · [CLI reference](../cli/mail.md)

| Tool | Inputs | Result |
| --- | --- | --- |
| [`outlook_list_inbox`](#outlook_list_inbox) | Optional `limit`, `pinned` | Distinct rows and coverage for the selected inbox view |
| [`outlook_list_folders`](#outlook_list_folders) | None | Folder names, paths, item and unread counts, and selection state |
| [`outlook_list_messages`](#outlook_list_messages) | `folder` from `outlook_list_folders`, optional `limit`, `pinned` | Distinct rows and coverage for the named folder |
| [`outlook_search_messages`](#outlook_search_messages) | `query`, optional `limit` | Distinct search result rows and coverage |
| [`outlook_read_message`](#outlook_read_message) | `message_id`, optional `message_offset`, `message_limit`, `body_offset`, `body_limit` | Every message of the conversation with its rendered body, the message count, and attachment names, with continuation offsets. Opening a message marks it as read |
| [`outlook_mark_as_read`](#outlook_mark_as_read) | `message_id` | Read status of the selected message or conversation |
| [`outlook_mark_as_unread`](#outlook_mark_as_unread) | `message_id` | Unread status of the selected message or conversation |
| [`outlook_pin_message`](#outlook_pin_message) | `message_id` | Pinned status of the selected message or conversation |
| [`outlook_unpin_message`](#outlook_unpin_message) | `message_id` | Unpinned status of the selected message or conversation |
| [`outlook_move_message`](#outlook_move_message) | `message_id`, exact `folder` name from Outlook's Move to menu | Move outcome and destination folder |
| [`outlook_archive_message`](#outlook_archive_message) | `message_id` | Move outcome and the Archive destination |
| [`outlook_delete_message`](#outlook_delete_message) | `message_id` | Move outcome and the Deleted Items destination |
| [`outlook_reply_message`](#outlook_reply_message) | `message_id`, `body`, optional `reply_all` | Reply outcome of `sent` or `unconfirmed` |
| [`outlook_forward_message`](#outlook_forward_message) | `message_id`, `to` as a list of email addresses, optional `body` | Forward outcome of `sent` or `unconfirmed` |
| [`outlook_create_draft`](#outlook_create_draft) | `to` as a list of email addresses, `subject`, `body` | Recipient list, subject, and draft-save outcome |
| [`outlook_download_attachment`](#outlook_download_attachment) | `message_id`, `attachment_name`, `destination` | Saved path for the named Outlook attachment |
| [`outlook_send_message`](#outlook_send_message) | `to` as a list of email addresses, `subject`, `body` | Recipient list, subject, and outcome of `sent` or `unconfirmed` |

Message lists scroll the current view to collect distinct rows up to `limit`. The range is 1 through 25 and the default is 10. `complete` is true when the reader reaches the end of the view within that limit and false when it returns partial results. A row can represent a conversation of several messages, so a folder's `item_count` can be larger than its number of rows. `inbox_unread_count` is the separate Inbox badge count when Outlook displays it. Send, forward, and draft creation accept 1 through 50 recipients.

Each row carries who it is from or to, its subject, when it arrived, a preview, and whether it is unread, pinned, flagged, or has attachments. Outlook shows a full date and time for most rows and a short date for a pinned row.

Outlook keeps pinned rows at the top of a folder, above newer mail. Pass `pinned` as `exclude` to list the most recent mail without them, or as `only` to list the pinned rows. Rows left out do not count towards `limit`.

Use an Outlook listing's `message_id` to read a message or target a mail action. The ID works whichever folder or search Outlook is showing: the server remembers which listing returned it and goes back to that list. An ID from before the server restarted is looked up in the Inbox. If Outlook cannot find the message, the tool says to list its folder or repeat its search. Give the exact filename Outlook displays for an attachment and a new explicit local path. If an action returns `unconfirmed`, check the corresponding folder or view before retrying.

## Read a full email

Call `outlook_read_message` with the ID from an inbox, folder, or search result. Each entry in `messages` has a rendered plain-text `body` and `body_length` when Outlook displays it. A `null` body means Outlook did not expose it in the reading pane. `message_count` is the number of messages Outlook counts in the conversation, automatic replies included. If it is larger than the messages you receive across all pages, Outlook did not display them all.

```json
{"message_id": "MESSAGE_ID", "message_limit": 1}
```

The default page contains up to 10 messages with up to 30,000 characters per body. Pass `next_message_offset` as `message_offset` for the next group. To continue one body, set `message_offset` to that message's zero-based position and `message_limit` to 1, then pass its `next_body_offset` as `body_offset`. The example continues the first message when it returns `next_body_offset` of 30000. Use a smaller `body_limit` to request shorter portions.

```json
{"message_id": "MESSAGE_ID", "message_offset": 0, "message_limit": 1, "body_offset": 30000}
```

Use the Outlook workspace for folder management, categories, flags, rules, draft editing, formatting, attachments on outgoing messages, junk reporting, and shared mailboxes when those controls are available. [Workspace tools](workspace.md)

## Tool details

### `outlook_list_inbox`

Collect distinct rows in the selected Outlook inbox view. Use a row's `message_id` to open it or apply a mail action. Pinned rows come first unless `pinned` leaves them out.

**Example arguments**

```json
{"limit": 5, "pinned": "exclude"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `limit` | `integer` | No | Maximum distinct result rows. Default `10`. 1 through 25. |
| `pinned` | `"include"`, `"exclude"`, `"only"` | No | Keep pinned rows, leave them out, or list only them. Default `"include"`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `total_in_view` | `integer` or `null` | No | Reliable result-row total from Outlook, before any `pinned` filter. Zero for a verified empty view. Default `null`. |
| `complete` | `boolean` | No | Whether `messages` holds every matching row. False means the list continues past the limit. With `pinned` set to `only`, true once the pinned rows at the top were all read. Default `false`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread badge count for the Inbox folder. Default `null`. |

[`ntu outlook inbox`](../cli/mail.md#cmd-outlook-inbox)

### `outlook_list_folders`

Read the folders in the visible Outlook tree with their item and unread counts. The result includes up to 200 visible entries. A folder inside another has a `path` such as `Deleted Items/Projects`. Expand the relevant branch through the workspace to reveal nested folders.

**Example arguments**

```json
{}
```

**Inputs**

Pass an empty argument object.

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `folders` | Array of [`OutlookFolder`](types.md#mcp-type-outlookfolder) | Yes | Visible folders with their counts and selection states. |

[`ntu outlook folders`](../cli/mail.md#cmd-outlook-folders)

### `outlook_list_messages`

Select a folder by its `name` or `path` from `outlook_list_folders` and collect its rows. Folder matching ignores case. A name that is also a path, such as `Projects`, opens that folder. Use the path for a folder inside another, such as `Deleted Items/Projects`. If the name matches no folder, or more than one, the error lists the paths to choose from.

**Example arguments**

```json
{"folder": "Sent Items", "limit": 5}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `folder` | `string` | Yes | Outlook folder name or path. |
| `limit` | `integer` | No | Maximum distinct result rows. Default `10`. 1 through 25. |
| `pinned` | `"include"`, `"exclude"`, `"only"` | No | Keep pinned rows, leave them out, or list only them. Default `"include"`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `total_in_view` | `integer` or `null` | No | Reliable result-row total from Outlook, before any `pinned` filter. Zero for a verified empty view. Default `null`. |
| `complete` | `boolean` | No | Whether `messages` holds every matching row. False means the list continues past the limit. With `pinned` set to `only`, true once the pinned rows at the top were all read. Default `false`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread badge count for the Inbox folder. Default `null`. |

[`ntu outlook messages`](../cli/mail.md#cmd-outlook-messages)

### `outlook_search_messages`

Run a native Outlook query and wait for its result list or a no-match state. An empty search returns `messages: []`, `complete: true`, and `total_in_view: 0`. Use a returned `message_id` with `outlook_read_message` to retrieve the message body.

**Example arguments**

```json
{"query": "meeting notes", "limit": 5}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `query` | `string` | Yes | Query submitted to Outlook search. |
| `limit` | `integer` | No | Maximum distinct result rows. Default `10`. 1 through 25. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `total_in_view` | `integer` or `null` | No | Reliable result-row total from Outlook, before any `pinned` filter. Zero for a verified empty view. Default `null`. |
| `complete` | `boolean` | No | Whether `messages` holds every matching row. False means the list continues past the limit. With `pinned` set to `only`, true once the pinned rows at the top were all read. Default `false`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread badge count for the Inbox folder. Default `null`. |

[`ntu outlook search`](../cli/mail.md#cmd-outlook-search)

### `outlook_read_message`

Read every message of the conversation with its rendered body, and the attachment names. The tool opens the message from its row in the folder or search that listed it, whichever view Outlook is showing, and waits for Outlook to display the messages it counts. An automatic reply is returned as a message of its own, marked `automatic_reply`. Opening a conversation marks it as read. Use `next_message_offset` for the next page of messages and each message's `next_body_offset` for the rest of that body. A `null` body means Outlook could not expose the body through the reading pane.

**Example arguments**

```json
{"message_id": "MESSAGE_ID", "message_limit": 1, "body_limit": 8000}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `message_offset` | `integer` | No | Zero-based message position in the conversation. Default `0`. Minimum 0. |
| `message_limit` | `integer` | No | Maximum messages in the conversation page. Default `10`. 1 through 30. |
| `body_offset` | `integer` | No | Zero-based character offset applied to each returned body. Default `0`. Minimum 0. |
| `body_limit` | `integer` | No | Maximum characters per body. Default `30000`. 1 through 30,000. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID used to open the conversation. |
| `subject` | `string` or `null` | No | Conversation subject, when exposed. Default `null`. |
| `message_count` | `integer` or `null` | No | Messages Outlook counts in the conversation, automatic replies included. Default `null`. |
| `messages` | Array of [`OutlookMessageBody`](types.md#mcp-type-outlookmessagebody) | Yes | Page of rendered message bodies. |
| `attachments` | Array of `string` | No | Unique attachment names exposed for the returned messages. |
| `message_offset` | `integer` | No | Zero-based position requested for this page. Default `0`. |
| `next_message_offset` | `integer` or `null` | No | Offset for the next page. Null ends this conversation page sequence. Default `null`. |

[`ntu outlook read`](../cli/mail.md#cmd-outlook-read)

### `outlook_mark_as_read`

Set the selected message or conversation to read. The tool uses the message's row in the folder or search that listed it, including rows that require scrolling, and does not open the message. It returns `read` when Outlook shows the requested state, including when the message was already read. An `unconfirmed` result means Outlook did not show enough information to verify the state.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook mark-read`](../cli/mail.md#cmd-outlook-mark-read)

### `outlook_mark_as_unread`

Set the selected message or conversation to unread. The tool uses the message's row in the folder or search that listed it, including rows that require scrolling, and does not open the message. It returns `unread` when Outlook shows the requested state, including when the message was already unread. An `unconfirmed` result means Outlook did not show enough information to verify the state.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook mark-unread`](../cli/mail.md#cmd-outlook-mark-unread)

### `outlook_pin_message`

Pin the selected message or conversation, which keeps it at the top of its folder. The tool uses the message's row and does not open the message, so an unread message stays unread. It returns `pinned` when Outlook shows the message as pinned, including when it already was. An `unconfirmed` result means Outlook did not show enough information to verify the state.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook pin`](../cli/mail.md#cmd-outlook-pin)

### `outlook_unpin_message`

Unpin the selected message or conversation, which returns it to its place by date. The tool uses the message's row and does not open the message. It returns `unpinned` when Outlook no longer shows the message as pinned, including when it was not pinned. An `unconfirmed` result means Outlook did not show enough information to verify the state.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook unpin`](../cli/mail.md#cmd-outlook-unpin)

### `outlook_move_message`

Move the selected message or conversation to one unique folder offered by Outlook's Move to menu. Supply the exact destination name. Check the destination if the result is `unconfirmed`.

**Example arguments**

```json
{"message_id": "MESSAGE_ID", "folder": "Projects"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `folder` | `string` | Yes | Outlook folder name. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook move`](../cli/mail.md#cmd-outlook-move)

### `outlook_archive_message`

Move the selected message or conversation to Archive. A verified move returns `moved` with `Archive` as the folder. Check Archive if the result is `unconfirmed`.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook archive`](../cli/mail.md#cmd-outlook-archive)

### `outlook_delete_message`

Move the selected message or conversation to Deleted Items. A verified move returns `moved` with `Deleted Items` as the folder. Check Deleted Items if the result is `unconfirmed`.

**Example arguments**

```json
{"message_id": "MESSAGE_ID"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |

[`ntu outlook delete`](../cli/mail.md#cmd-outlook-delete)

### `outlook_reply_message`

Compose and send a plain-text reply from the selected conversation. Use `reply_all` to choose Outlook's Reply all action. Outlook supplies the recipients and any quoted content. Check Sent Items if the result is `unconfirmed`.

**Example arguments**

```json
{"message_id": "MESSAGE_ID", "body": "Thanks for the update.", "reply_all": true}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `body` | `string` | Yes | Plain-text message content. |
| `reply_all` | `boolean` | No | Select Outlook's Reply all action when true. Default `false`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID of the original message or conversation. |
| `outcome` | `"sent"`, `"unconfirmed"` | Yes | Observed send completion. |

[`ntu outlook reply`](../cli/mail.md#cmd-outlook-reply)

### `outlook_forward_message`

Forward the selected message to the supplied recipients using Outlook's address picker. An optional plain-text note appears above the forwarded content. Check Sent Items if the result is `unconfirmed`.

**Example arguments**

```json
{
  "message_id": "MESSAGE_ID",
  "to": [
    "taylor@example.invalid"
  ],
  "body": "Please review the notes below."
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `to` | Array of `string` | Yes | Recipient addresses resolved by Outlook. 1 through 50 items. Each item. 3 through 254 characters. Pattern `^[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+$`. |
| `body` | `string` | No | Plain-text message content. Default `""`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID of the original message or conversation. |
| `outcome` | `"sent"`, `"unconfirmed"` | Yes | Observed send completion. |
| `recipients` | Array of `string` | Yes | Addresses supplied for the forward. |

[`ntu outlook forward`](../cli/mail.md#cmd-outlook-forward)

### `outlook_create_draft`

Create a plain-text draft with the supplied recipients, subject, and body. `saved` means Outlook confirmed the save to Drafts. Check Drafts if the result is `unconfirmed`.

**Example arguments**

```json
{
  "to": [
    "taylor@example.invalid"
  ],
  "subject": "Project check-in",
  "body": "Can we meet on Monday?"
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `to` | Array of `string` | Yes | Recipient addresses resolved by Outlook. 1 through 50 items. Each item. 3 through 254 characters. Pattern `^[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+$`. |
| `subject` | `string` | Yes | Subject of the new message or draft. |
| `body` | `string` | Yes | Plain-text message content. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"saved"`, `"unconfirmed"` | Yes | Observed save completion. |
| `recipients` | Array of `string` | Yes | Addresses supplied for the draft. |
| `subject` | `string` | Yes | Draft subject. |

[`ntu outlook draft`](../cli/mail.md#cmd-outlook-draft)

### `outlook_download_attachment`

Download one attachment named by Outlook. Use the exact displayed filename and a new file name or path inside the [download directory](../../../mcp/configuration.md#local-files); its parent directory must already exist. The result gives the absolute path where the attachment was saved.

**Example arguments**

```json
{
  "message_id": "MESSAGE_ID",
  "attachment_name": "notes.pdf",
  "destination": "notes.pdf"
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `attachment_name` | `string` | Yes | Exact attachment filename shown in Outlook. |
| `destination` | `string` | Yes | New file name or path inside the [download directory](../../../mcp/configuration.md#local-files). |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID of the source message or conversation. |
| `attachment_name` | `string` | Yes | Filename requested from Outlook. |
| `file_saved` | `string` | Yes | Absolute local path to the saved attachment. |

[`ntu outlook download-attachment`](../cli/mail.md#cmd-outlook-download-attachment)

### `outlook_send_message`

Send a plain-text email once Outlook resolves the supplied recipient addresses. The tool reports `sent` when it observes Outlook's send confirmation. Check Sent Items before retrying an `unconfirmed` result.

**Example arguments**

```json
{
  "to": [
    "taylor@example.invalid"
  ],
  "subject": "Project check-in",
  "body": "Can we meet on Monday?"
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `to` | Array of `string` | Yes | Recipient addresses resolved by Outlook. 1 through 50 items. Each item. 3 through 254 characters. Pattern `^[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+$`. |
| `subject` | `string` | Yes | Subject of the new message or draft. |
| `body` | `string` | Yes | Plain-text message content. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"sent"`, `"unconfirmed"` | Yes | Observed send completion. |
| `recipients` | Array of `string` | Yes | Reviewed recipient addresses. |
| `subject` | `string` | Yes | Reviewed subject. |

[`ntu outlook send`](../cli/mail.md#cmd-outlook-send) · [`ntu outlook compose`](../cli/mail.md#cmd-outlook-compose)
