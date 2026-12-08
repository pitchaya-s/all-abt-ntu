# Outlook mail MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [Data types](types.md) · [CLI reference](../cli/mail.md)

| Tool | Inputs | Result |
| --- | --- | --- |
| [`outlook_list_inbox`](#outlook_list_inbox) | Optional `limit`, `pinned`, `filter`, `view`, `cursor` | Distinct rows and coverage for the Focused or Other tab of the Inbox |
| [`outlook_list_folders`](#outlook_list_folders) | None | Folder names, paths, item and unread counts, and selection state |
| [`outlook_list_messages`](#outlook_list_messages) | `folder` from `outlook_list_folders`, optional `limit`, `pinned`, `filter`, `cursor` | Distinct rows and coverage for the named folder |
| [`outlook_search_messages`](#outlook_search_messages) | `query`, optional `limit`, `folder`, `cursor` | Distinct search result rows and coverage |
| [`outlook_read_message`](#outlook_read_message) | `message_id`, optional `message_offset`, `message_limit`, `body_offset`, `body_limit`, `mark_read` | Every message of the conversation with its rendered body, recipients, attachments and links, the message count, and continuation offsets. An unread message stays unread unless `mark_read` is set |
| [`outlook_read_messages`](#outlook_read_messages) | `message_ids` as a list of 1 through 10 IDs, optional `message_limit`, `body_limit` | Each conversation as `outlook_read_message` returns it, or the reason it could not be read |
| [`outlook_mark_as_read`](#outlook_mark_as_read) | `message_id` | Read status of the selected message or conversation |
| [`outlook_mark_as_unread`](#outlook_mark_as_unread) | `message_id` | Unread status of the selected message or conversation |
| [`outlook_pin_message`](#outlook_pin_message) | `message_id` | Pinned status of the selected message or conversation |
| [`outlook_unpin_message`](#outlook_unpin_message) | `message_id` | Unpinned status of the selected message or conversation |
| [`outlook_move_message`](#outlook_move_message) | `message_id`, `folder` name from `outlook_list_folders` | Move outcome, destination folder, and whether the message is unread there |
| [`outlook_archive_message`](#outlook_archive_message) | `message_id` | Move outcome, the Archive destination, and whether the message is unread there |
| [`outlook_delete_message`](#outlook_delete_message) | `message_id` | Move outcome, the Deleted Items destination, and whether the message is unread there |
| [`outlook_reply_message`](#outlook_reply_message) | `message_id`, `body`, optional `reply_all` | Reply outcome of `sent` or `unconfirmed` |
| [`outlook_forward_message`](#outlook_forward_message) | `message_id`, `to` as a list of email addresses, optional `body` | Forward outcome of `sent` or `unconfirmed` |
| [`outlook_create_draft`](#outlook_create_draft) | `to` as a list of email addresses, `subject`, `body` | Recipient list, subject, and draft-save outcome |
| [`outlook_download_attachment`](#outlook_download_attachment) | `message_id`, `attachment_name`, `destination`, optional `item_id` or `message_offset` | Saved path for the named Outlook attachment |
| [`outlook_send_message`](#outlook_send_message) | `to` as a list of email addresses, `subject`, `body` | Recipient list, subject, and outcome of `sent` or `unconfirmed` |

Message lists scroll the current view to collect distinct rows up to `limit`. The range is 1 through 25 and the default is 10. `complete` is true when the list ends with the last row returned. When it is false, call the same tool again with the same arguments and `cursor` set to the result's `next_cursor` to get the rows that follow. A row can represent a conversation of several messages, so a folder's `item_count` can be larger than its number of rows. Send, forward, and draft creation accept 1 through 50 recipients.

```json
{"limit": 25, "cursor": "NEXT_CURSOR"}
```

A cursor names the last row returned. The next call continues from that row when the list is still on screen, and finds the row again from the top of the list when another folder or search was opened in between. Finding it again reads up to 600 rows. If the row has left the list, the tool says to list again without a cursor.

Each row carries who it is from or to, its subject, when it arrived, a preview, and whether it is unread, a draft, pinned, flagged, or has attachments. Outlook shows a full date and time for most rows and a short date for a pinned row. `received_at` gives the same moment in ISO 8601 form, such as `2026-12-07T21:42`, in the mailbox's own time zone. It is `null` when Outlook does not state the full date. The value has no offset. `time_zone`, beside the rows, names the zone as Outlook does, such as `Singapore Standard Time`. That is a Windows zone name, which is the same in winter and in summer, so it names the zone and not an offset.

`filter` applies one of the filters in Outlook's own Filter menu: `unread`, `flagged`, `to_me`, `has_files`, or `mentions_me`. Outlook's Has files filter also lists a message that only links to a file kept in SharePoint or OneDrive. Outlook does not mark such a row as having attachments, so a row listed with `has_files` can have `has_attachments` set to `false`. To list only messages that carry a file, search for `hasattachment:yes`. `outlook_list_inbox` reads the Focused tab, and `view` set to `other` reads the Other tab. A mailbox that does not split its Inbox has no Other tab, and the tool says so.

`inbox_unread_count` is the Inbox badge. It counts unread messages, and a row can be a conversation that holds several of them, so the badge can be larger than the number of unread rows.

Outlook keeps pinned rows at the top of a folder, above newer mail. Pass `pinned` as `exclude` to list the most recent mail without them, or as `only` to list the pinned rows. Rows left out do not count towards `limit`.

Use an Outlook listing's `message_id` to read a message or target a mail action. The ID works whichever folder or search Outlook is showing: the server remembers which listing returned it and goes back to that list. An ID from before the server restarted is looked up in the Inbox. If Outlook cannot find the message, the tool says to list its folder or repeat its search. Give the exact filename Outlook displays for an attachment and a new explicit local path. If an action returns `unconfirmed`, check the corresponding folder or view before retrying.

## Read a full email

Call `outlook_read_message` with the ID from an inbox, folder, or search result. A row can be a conversation, and the tool returns every message in it, in the order Outlook displays them. Each entry in `messages` has a rendered plain-text `body` and `body_length` when Outlook displays it. A message without text, such as a forwarded file or an accepted invitation, has an empty body with a length of 0. A `null` body means Outlook did not expose it in the reading pane. Each entry also names its sender, the people on its To and Cc lines, its attachments with their sizes, and where the links in its body lead.

`message_count` is the number of messages Outlook counts in the conversation, automatic replies included. Outlook does not group every folder into conversations: a row in Junk Email is one message, and reading it returns that message. Outlook can show some messages of a conversation folded to one line, and the tool opens them before it reads. `undisplayed_messages` is the number of messages that Outlook counts but did not display. When it is above 0 the tool has already loaded the mailbox again and read the conversation a second time, and the result is still partial.

Outlook opens a draft for editing and shows no message to read. The tool closes the editor again without changing the draft and says that the message is a draft. A draft's row has `draft` set, with its recipients, subject, and preview.

Reading leaves an unread message unread. Outlook marks an open message as read on its own, so the tool closes the message after reading it and marks it as unread again if Outlook changed it. It does the same when the reading fails after the message was opened. Set `mark_read` to `true` to mark the message as read instead. `unread` reports the state after the call.

Each message has an `item_id`, Outlook's own mark for that one message. It is the same each time the conversation is read, from any folder or search, and after the conversation is moved. Use it to tell the messages of a conversation apart between calls, and pass it to `outlook_download_attachment` to take a file from one of them. A message's attachments include the pictures Outlook lists apart from its files.

`outlook_read_messages` reads up to 10 rows in one call. Each result is the conversation as `outlook_read_message` returns it, or the reason that row could not be read, and one failure does not stop the others. Its pages are smaller by default, 5 messages and 4,000 characters a body, and `outlook_read_message` continues from the offsets it returns.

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

Collect distinct rows in the Focused or Other tab of the Inbox. Use a row's `message_id` to open it or apply a mail action. Pinned rows come first unless `pinned` leaves them out.

**Example arguments**

```json
{"limit": 5, "pinned": "exclude", "filter": "unread"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `limit` | `integer` | No | Maximum distinct result rows. Default `10`. 1 through 25. |
| `pinned` | `"include"`, `"exclude"`, `"only"` | No | Keep pinned rows, leave them out, or list only them. Default `"include"`. |
| `filter` | `"all"`, `"unread"`, `"flagged"`, `"to_me"`, `"has_files"`, `"mentions_me"` | No | Filter from Outlook's Filter menu to apply to the list. Default `"all"`. |
| `view` | `"focused"`, `"other"` | No | Inbox tab to list. Default `"focused"`. |
| `cursor` | `string` or `null` | No | `next_cursor` from the previous result, to get the rows that follow. Default `null`. 1 through 600 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search of every folder. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `filter` | `"all"`, `"unread"`, `"flagged"`, `"to_me"`, `"has_files"`, `"mentions_me"` | No | Filter the rows were read with. Default `"all"`. |
| `total_in_view` | `integer` or `null` | No | Rows Outlook counts in the whole list, before any `pinned` filter. Zero for a verified empty view. Null when Outlook does not state it, as for search results that continue. Default `null`. |
| `complete` | `boolean` | No | Whether the list ends with the last row in `messages`. False means it continues. With `pinned` set to `only`, true once the pinned rows at the top were all read. Default `false`. |
| `next_cursor` | `string` or `null` | No | Pass as `cursor`, with the other arguments unchanged, to get the rows that follow. Null when `complete` is true. Default `null`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread messages in the Inbox, from its badge. A row can be a conversation that holds several of them. Default `null`. |
| `time_zone` | `string` or `null` | No | Outlook's name for the mailbox's time zone, such as `Singapore Standard Time`. `received_at` is stated in it. It is a Windows zone name, which stays the same when the clocks change for summer. Null when Outlook does not state it. Default `null`. |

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
| `filter` | `"all"`, `"unread"`, `"flagged"`, `"to_me"`, `"has_files"`, `"mentions_me"` | No | Filter from Outlook's Filter menu to apply to the list. Default `"all"`. |
| `cursor` | `string` or `null` | No | `next_cursor` from the previous result, to get the rows that follow. Default `null`. 1 through 600 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search of every folder. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `filter` | `"all"`, `"unread"`, `"flagged"`, `"to_me"`, `"has_files"`, `"mentions_me"` | No | Filter the rows were read with. Default `"all"`. |
| `total_in_view` | `integer` or `null` | No | Rows Outlook counts in the whole list, before any `pinned` filter. Zero for a verified empty view. Null when Outlook does not state it, as for search results that continue. Default `null`. |
| `complete` | `boolean` | No | Whether the list ends with the last row in `messages`. False means it continues. With `pinned` set to `only`, true once the pinned rows at the top were all read. Default `false`. |
| `next_cursor` | `string` or `null` | No | Pass as `cursor`, with the other arguments unchanged, to get the rows that follow. Null when `complete` is true. Default `null`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread messages in the Inbox, from its badge. A row can be a conversation that holds several of them. Default `null`. |
| `time_zone` | `string` or `null` | No | Outlook's name for the mailbox's time zone, such as `Singapore Standard Time`. `received_at` is stated in it. It is a Windows zone name, which stays the same when the clocks change for summer. Null when Outlook does not state it. Default `null`. |

[`ntu outlook messages`](../cli/mail.md#cmd-outlook-messages)

### `outlook_search_messages`

Run a native Outlook query and wait for its result list or a no-match state. The search covers every folder. Pass `folder` to search one folder only. When that folder holds no match, Outlook lists the matches of the other folders, and the tool returns no rows, since none of them is in the folder. An empty search returns `messages: []`, `complete: true`, and `total_in_view: 0`. The query takes Outlook's own search words. For a range of dates use `received:2026-12-01..2026-12-07`, and for one day `received:2026-11-30`. Outlook does not read comparisons such as `received>=2026-12-01` or phrases such as `last week` as dates. Outlook counts only the results it has loaded, so `total_in_view` is `null` until the last page. Use a returned `message_id` with `outlook_read_message` to retrieve the message body.

**Example arguments**

```json
{"query": "isread:no", "folder": "Inbox", "limit": 25}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `query` | `string` | Yes | Query submitted to Outlook search. |
| `limit` | `integer` | No | Maximum distinct result rows. Default `10`. 1 through 25. |
| `folder` | `string` or `null` | No | Name or path of the one folder to search. Null searches every folder. Default `null`. |
| `cursor` | `string` or `null` | No | `next_cursor` from the previous result, to get the rows that follow. Default `null`. 1 through 600 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `view` | `"focused"`, `"other"`, `"inbox"`, `"folder"`, `"search"` | Yes | Outlook view for this result. |
| `folder` | `string` or `null` | No | Path of the folder the rows were read from. Null for a search of every folder. Default `null`. |
| `messages` | Array of [`InboxMessage`](types.md#mcp-type-inboxmessage) | Yes | Distinct message or conversation rows. |
| `filter` | `"all"`, `"unread"`, `"flagged"`, `"to_me"`, `"has_files"`, `"mentions_me"` | No | Filter the rows were read with. Always `"all"` for a search. Default `"all"`. |
| `total_in_view` | `integer` or `null` | No | Rows Outlook counts in the whole list, before any `pinned` filter. Zero for a verified empty view. Null when Outlook does not state it, as for search results that continue. Default `null`. |
| `complete` | `boolean` | No | Whether the list ends with the last row in `messages`. False means it continues. Default `false`. |
| `next_cursor` | `string` or `null` | No | Pass as `cursor`, with the other arguments unchanged, to get the rows that follow. Null when `complete` is true. Default `null`. |
| `inbox_unread_count` | `integer` or `null` | No | Unread messages in the Inbox, from its badge. A row can be a conversation that holds several of them. Default `null`. |
| `time_zone` | `string` or `null` | No | Outlook's name for the mailbox's time zone, such as `Singapore Standard Time`. `received_at` is stated in it. It is a Windows zone name, which stays the same when the clocks change for summer. Null when Outlook does not state it. Default `null`. |

[`ntu outlook search`](../cli/mail.md#cmd-outlook-search)

### `outlook_read_message`

Read every message of the conversation with its rendered body, recipients, attachments, and links. The tool opens the message from its row in the folder or search that listed it, whichever view Outlook is showing, waits for Outlook to display the messages it counts, and opens the ones Outlook shows folded. An automatic reply is returned as a message of its own, marked `automatic_reply`. An unread message stays unread unless `mark_read` is `true`. Use `next_message_offset` for the next page of messages and each message's `next_body_offset` for the rest of that body. A `null` body means Outlook could not expose the body through the reading pane.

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
| `mark_read` | `boolean` | No | Mark the conversation as read. When false, an unread conversation is left unread. Default `false`. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID used to open the conversation. |
| `subject` | `string` or `null` | No | Conversation subject, when exposed. Default `null`. |
| `message_count` | `integer` or `null` | No | Messages Outlook counts in the conversation, automatic replies included. Default `null`. |
| `messages` | Array of [`OutlookMessageBody`](types.md#mcp-type-outlookmessagebody) | Yes | Page of rendered message bodies. |
| `undisplayed_messages` | `integer` | No | Messages Outlook counts in the conversation but did not display, so they are missing from every page. Above 0 means the result is partial. Default `0`. |
| `attachments` | Array of `string` | No | Unique attachment names exposed for the returned messages. |
| `message_offset` | `integer` | No | Zero-based position requested for this page. Default `0`. |
| `next_message_offset` | `integer` or `null` | No | Offset for the next page. Null ends this conversation page sequence. Default `null`. |
| `unread` | `boolean` or `null` | No | Whether the conversation is unread after this call. Null when Outlook did not show its row. Default `null`. |
| `time_zone` | `string` or `null` | No | Outlook's name for the mailbox's time zone, such as `Singapore Standard Time`. `received_at` is stated in it. It is a Windows zone name, which stays the same when the clocks change for summer. Null when Outlook does not state it. Default `null`. |

[`ntu outlook read`](../cli/mail.md#cmd-outlook-read)

### `outlook_read_messages`

Read up to 10 conversations in one call. Each is read as `outlook_read_message` reads it, and unread messages stay unread. A row that cannot be read, such as a draft or a message Outlook no longer lists, is returned with the reason in `error`, and the rows after it are still read. The call fails as a whole only when the Outlook sign-in has ended.

Bodies are cut at `body_limit` and conversations at `message_limit`. Continue one with `outlook_read_message`, using the `next_body_offset` or `next_message_offset` in its result.

**Example arguments**

```json
{"message_ids": ["MESSAGE_ID", "ANOTHER_MESSAGE_ID"], "body_limit": 2000}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_ids` | Array of `string` | Yes | Message or conversation IDs from loaded Outlook listings. 1 through 10 items. Each item. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `message_limit` | `integer` | No | Maximum messages of each conversation. Default `5`. 1 through 30. |
| `body_limit` | `integer` | No | Maximum characters per body. Default `4000`. 1 through 30,000. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `results` | Array of [`OutlookBatchRead`](types.md#mcp-type-outlookbatchread) | Yes | One entry for each ID, in the order given. |

No CLI command. Run [`ntu outlook read`](../cli/mail.md#cmd-outlook-read) once for each message.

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

[`ntu outlook unpin`](../cli/mail.md#cmd-outlook-unpin)

### `outlook_move_message`

Move the selected message or conversation to a folder of the mailbox. Give the folder's name as `outlook_list_folders` returns it, in any letter case. Outlook's Move to menu names a few folders, and the tool finds any other by typing its name there. Outlook also offers to create a folder of a name it does not know. The tool does not take that offer: a folder that does not exist is refused. Folders that share a name cannot be told apart in that menu, and the tool refuses when Outlook offers more than one of that name. A message that is already in that folder returns `moved`. Check the destination if the result is `unconfirmed`.

After a move the message keeps its ID and is found in the folder it went to. Outlook can take a few seconds to list it there, and a call that follows at once waits for it.

A move does not change whether a message is unread. Outlook can mark the message as read as it leaves, so the tool looks for it where it went and marks it as unread again. `unread` in the result says how it was left. It is `null` when Outlook had not listed the message in the new folder within a few seconds: check the message there in that case. When a move is refused, an unread message is left unread where it was. Outlook also opens the message that follows the one that left, and the tool closes it again so that an unread message stays unread.

**Example arguments**

```json
{"message_id": "MESSAGE_ID", "folder": "Projects"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | Message or conversation ID from a loaded Outlook listing. 8 through 512 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |
| `folder` | `string` | Yes | Name of the folder, from `outlook_list_folders`. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message_id` | `string` | Yes | ID supplied for the selected message or conversation. |
| `outcome` | `"read"`, `"unread"`, `"pinned"`, `"unpinned"`, `"moved"`, `"unconfirmed"` | Yes | Observed read state, pin state, or move outcome. |
| `folder` | `string` or `null` | No | Destination for a move or null for a read-state or pin action. Default `null`. |
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

[`ntu outlook move`](../cli/mail.md#cmd-outlook-move)

### `outlook_archive_message`

Move the selected message or conversation to Archive. A verified move returns `moved` with `Archive` as the folder: Outlook confirmed it, or the message left the list it was in. A message that is already in Archive also returns `moved`. Check Archive if the result is `unconfirmed`.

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

[`ntu outlook archive`](../cli/mail.md#cmd-outlook-archive)

### `outlook_delete_message`

Move the selected message or conversation to Deleted Items. A verified move returns `moved` with `Deleted Items` as the folder: Outlook confirmed it, or the message left the list it was in. A message that is already in Deleted Items also returns `moved`. Check Deleted Items if the result is `unconfirmed`.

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
| `unread` | `boolean` or `null` | No | After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move. Default `null`. |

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

Messages of one conversation can carry files of the same name, such as two versions of a document. The tool then names the messages that carry it. Choose one by its `item_id` from `outlook_read_message`, which stays the same when a new message joins the conversation, or by `message_offset`, its place in the `messages` of `outlook_read_message`, counted from 0. Give one of the two. An unread message is still unread after the download.

Pictures attached to a message are downloaded the same way, by the name `outlook_read_message` gives for them.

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
| `message_offset` | `integer` or `null` | No | Message of the conversation that carries the file, counted from 0. Needed when several messages carry a file of that name. Default `null`. |
| `item_id` | `string` or `null` | No | `item_id` of the message that carries the file, from `outlook_read_message`. Use it in place of `message_offset`. Default `null`. 4 through 128 characters. Pattern `^[A-Za-z0-9_+=/-]+$`. |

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
