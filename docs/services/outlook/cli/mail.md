# Outlook mail CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/mail.md)

| Command | What it does |
| --- | --- |
| [`ntu outlook inbox`](#cmd-outlook-inbox) | List rows in the Focused or Other tab of the Inbox |
| [`ntu outlook folders`](#cmd-outlook-folders) | List visible mailbox folders |
| [`ntu outlook messages`](#cmd-outlook-messages) | List rows in a named folder |
| [`ntu outlook search`](#cmd-outlook-search) | Search every Outlook folder, or one folder |
| [`ntu outlook read`](#cmd-outlook-read) | Read every message of a conversation with its body, recipients, attachments and links |
| [`ntu outlook mark-read`](#cmd-outlook-mark-read) | Mark a selected message or conversation as read |
| [`ntu outlook mark-unread`](#cmd-outlook-mark-unread) | Mark a selected message or conversation as unread |
| [`ntu outlook pin`](#cmd-outlook-pin) | Pin a selected message or conversation to the top of its folder |
| [`ntu outlook unpin`](#cmd-outlook-unpin) | Unpin a selected message or conversation |
| [`ntu outlook move`](#cmd-outlook-move) | Move a selected message or conversation to a folder of the mailbox |
| [`ntu outlook archive`](#cmd-outlook-archive) | Move a selected message or conversation to Archive |
| [`ntu outlook delete`](#cmd-outlook-delete) | Move a selected message or conversation to Deleted Items |
| [`ntu outlook reply`](#cmd-outlook-reply) | Review and send a plain-text reply |
| [`ntu outlook forward`](#cmd-outlook-forward) | Review and forward the selected message |
| [`ntu outlook draft`](#cmd-outlook-draft) | Save a plain-text message to Drafts |
| [`ntu outlook download-attachment`](#cmd-outlook-download-attachment) | Save a named attachment to a new local path |
| [`ntu outlook send`](#cmd-outlook-send) | Review and send a plain-text message |
| [`ntu outlook compose`](#cmd-outlook-compose) | Enter, review, and send a message in one guided command |

Use `--json` (`-j`) for structured output. The `inbox`, `messages`, and `search` commands scroll the current view to collect distinct rows up to `--limit` (`-l`). The range is 1 through 25 and the default is 10. `complete` indicates whether the list ends with the last row returned. When it does not, the command prints a cursor, and the same command with `--cursor` returns the rows that follow. A row can represent a conversation of several messages. `inbox_unread_count` is the Inbox badge, which counts messages and so can be larger than the number of unread rows. Quote folder names and search queries with spaces.

Outlook keeps pinned rows at the top of a folder, above newer mail. Use `--pinned exclude` with `inbox` or `messages` to list the most recent mail without them, or `--pinned only` to list the pinned rows. Use `--filter` with `inbox` or `messages` to apply one of Outlook's own list filters, and `--view other` with `inbox` to list the Other tab. `search` covers every folder unless `--folder` names one, and returns no rows when that folder holds no match. For a range of dates, search with Outlook's own words, such as `received:2026-12-01..2026-12-07`. Outlook's `has_files` filter also lists messages that only link to a file in SharePoint or OneDrive: search for `hasattachment:yes` to list only messages that carry a file. `time_zone` in the JSON output names the mailbox's time zone, in which `received_at` is stated.

```sh
ntu outlook inbox --limit 5 --pinned exclude
ntu outlook inbox --filter unread --limit 25
ntu outlook inbox --limit 25 --cursor 'NEXT_CURSOR'
ntu outlook messages "Sent Items" --json
ntu outlook search "meeting notes" --folder Inbox
ntu outlook search "received:2026-12-01..2026-12-07" --folder "Sent Items"
```

A separate command finds a message by its ID when the message is in the Inbox. To read or act on a message from another folder or from a search, list it and use it in one [`ntu outlook shell`](workspace.md#cmd-outlook-shell) session, which remembers where each listed message came from.

## Read a full email

`read` displays up to 10 messages per call with up to 30,000 characters per body by default. Use `--message-offset` with `next_message_offset` to continue a thread. To continue one message's body, use `--message-limit 1`, select that message with `--message-offset`, and pass its `next_body_offset` as `--body-offset`. You can also use `--body-limit` to request a smaller portion. The result includes each rendered `body`, its `body_length`, the names on its To and Cc lines, its attachments, and where its links lead. `message_count` is the number of messages Outlook counts in the conversation, automatic replies included. `undisplayed_messages` above 0 means Outlook did not display that many of them, so the result is partial. A draft cannot be read: Outlook opens it for editing, and the command says so and leaves the draft as it was.

An unread message stays unread after `read`, also when the reading fails. Add `--mark-read` to mark it as read.

Each message has an `item_id`, Outlook's own mark for that one message. It stays the same each time the conversation is read and after it is moved, and `download-attachment --item-id` takes a file from the message it names. A message's attachments include the pictures Outlook lists apart from its files.

```sh
ntu outlook read MESSAGE_ID --message-limit 1 --json
ntu outlook read MESSAGE_ID --message-limit 1 --body-offset 30000 --json
```

## Compose and send

`ntu outlook compose` prompts for recipients, subject, and a multiline body. Enter a line containing only `.` to finish typing, or supply `--body-file`. Review the full message before confirming Send. Use `ntu outlook send` to pass the recipient, subject, and body file up front. Repeat `--to` for multiple recipients when sending, saving a draft, or forwarding. If a send returns `unconfirmed`, check Sent Items before retrying.

Use the Outlook workspace for folder management, categories, flags, rules, draft editing, formatting, attachments on outgoing messages, junk reporting, and shared mailboxes when those controls are available. [Workspace commands](workspace.md)

## Command details

<a id="cmd-outlook-inbox"></a>
### `ntu outlook inbox`

Collect rows from the Focused or Other tab of the Inbox. Copy a row's `message_id` to read the message or run a mail action.

#### Usage

```sh
ntu outlook inbox --limit 5
ntu outlook inbox --pinned only --json
ntu outlook inbox --view other --filter unread
```

#### Arguments and options

- `--limit`, `-l` — Maximum distinct rows to return. Range 1 through 25. Default `10`.
- `--pinned` — `include` keeps pinned rows, `exclude` leaves them out, and `only` lists just them. Default `include`.
- `--filter` — One of Outlook's own list filters: `unread`, `flagged`, `to_me`, `has_files`, or `mentions_me`. Default `all`.
- `--view` — Inbox tab to list, `focused` or `other`. Default `focused`.
- `--cursor` — Cursor printed by the previous listing, to get the rows that follow. Quote it.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result includes `view`, `folder`, `filter`, `messages`, `complete`, `next_cursor`, `total_in_view`, and `inbox_unread_count`. The total counts result rows when Outlook exposes a reliable count. Each row has its sender or recipients, subject, time, preview, and its unread, pinned, flagged, and attachment states. `received_at` is the row's time in ISO 8601 form.

[Related MCP fields](../mcp/mail.md#outlook_list_inbox)

<a id="cmd-outlook-folders"></a>
### `ntu outlook folders`

Read the visible Outlook folders with their item and unread counts. Expand a collapsed folder group in the workspace when you need its children.

#### Usage

```sh
ntu outlook folders --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The `folders` array contains each folder's `name`, `path`, `item_count`, `unread_count`, and `selected` state. The path includes the parent folders, such as `Deleted Items/Projects`.

[Related MCP fields](../mcp/mail.md#outlook_list_folders)

<a id="cmd-outlook-messages"></a>
### `ntu outlook messages`

Select a folder from `ntu outlook folders` by its name or path and collect its rows. Folder matching ignores case. If the name matches no folder, or more than one, the error lists the paths to choose from.

#### Usage

```sh
ntu outlook messages "Sent Items" --limit 5 --json
ntu outlook messages "Deleted Items/Projects"
```

#### Arguments and options

- `FOLDER` — **Required.** Name or path of one Outlook folder. Quote values containing spaces.
- `--limit`, `-l` — Maximum distinct rows to return. Range 1 through 25. Default `10`.
- `--pinned` — `include` keeps pinned rows, `exclude` leaves them out, and `only` lists just them. Default `include`.
- `--filter` — One of Outlook's own list filters: `unread`, `flagged`, `to_me`, `has_files`, or `mentions_me`. Default `all`.
- `--cursor` — Cursor printed by the previous listing, to get the rows that follow. Quote it.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result names the `folder` it read and the `filter` it applied. The `messages` array contains the sender or recipients, subject, time, preview, read state, and `message_id` when available. `next_cursor` is set when the list continues.

[Related MCP fields](../mcp/mail.md#outlook_list_messages)

<a id="cmd-outlook-search"></a>
### `ntu outlook search`

Submit a native Outlook query and collect rows from its results view. The search covers every folder unless `--folder` names one. A verified no-match search returns an empty list with `complete` set to `true`. Use `ntu outlook read` with a returned ID to retrieve the rendered message.

#### Usage

```sh
ntu outlook search "meeting notes" --limit 5
ntu outlook search "isread:no" --folder Inbox --json
```

#### Arguments and options

- `QUERY` — **Required.** Outlook search query. Quote values containing spaces.
- `--limit`, `-l` — Maximum distinct rows to return. Range 1 through 25. Default `10`.
- `--folder` — Name or path of the one folder to search. Every folder is searched without it.
- `--cursor` — Cursor printed by the previous listing, to get the rows that follow. Quote it.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result contains `messages`, `complete`, `next_cursor`, and the `folder` searched. `total_in_view` is set once the last results are reached, because Outlook counts only the results it has loaded.

[Related MCP fields](../mcp/mail.md#outlook_search_messages)

<a id="cmd-outlook-read"></a>
### `ntu outlook read`

Open a message or conversation from a listing and read every message in it. An unread message stays unread unless `--mark-read` is given. Use the continuation offsets to retrieve the rest of a long body or conversation.

With `--mark-read`, confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook read MESSAGE_ID --message-limit 1 --json
ntu outlook read MESSAGE_ID --mark-read
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.
- `--message-offset` — Zero-based position of the first message to return. Use the previous `next_message_offset` to continue the conversation. Minimum 0. Default `0`.
- `--message-limit` — Maximum messages to return from the conversation. Range 1 through 30. Default `10`.
- `--body-offset` — Zero-based character offset applied to each returned body. Use one message per call when continuing a single body. Minimum 0. Default `0`.
- `--body-limit` — Maximum characters returned for each message body. Range 1 through 30,000. Default `30000`.
- `--mark-read` — Mark the message as read. Without it, an unread message is left unread.

#### Result

The result includes `message_id`, `subject`, `message_count`, `undisplayed_messages`, `messages`, `attachments`, and `unread`. Each message can include `sender`, `to`, `cc`, `received_at`, `body`, `body_length`, `next_body_offset`, `attachments`, and `links`. The conversation includes `message_offset` and `next_message_offset`.

[Related MCP fields](../mcp/mail.md#outlook_read_message)

<a id="cmd-outlook-mark-read"></a>
### `ntu outlook mark-read`

Mark the selected message or conversation as read. The command returns `read` if Outlook already shows that state.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook mark-read MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The command uses the message's row and does not open the message. It returns `message_id` with an `outcome` of `read` when Outlook shows the requested state, or `unconfirmed` when the state could not be verified.

[Related MCP fields](../mcp/mail.md#outlook_mark_as_read)

<a id="cmd-outlook-mark-unread"></a>
### `ntu outlook mark-unread`

Mark the selected message or conversation as unread. The command returns `unread` if Outlook already shows that state.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook mark-unread MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The command uses the message's row and does not open the message. It returns `message_id` with an `outcome` of `unread` when Outlook shows the requested state, or `unconfirmed` when the state could not be verified.

[Related MCP fields](../mcp/mail.md#outlook_mark_as_unread)

<a id="cmd-outlook-pin"></a>
### `ntu outlook pin`

Pin the selected message or conversation, which keeps it at the top of its folder. The command returns `pinned` if Outlook already shows that state.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook pin MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The command uses the message's row and does not open the message, so an unread message stays unread. It returns `message_id` with an `outcome` of `pinned` when Outlook shows the requested state, or `unconfirmed` when the state could not be verified.

[Related MCP fields](../mcp/mail.md#outlook_pin_message)

<a id="cmd-outlook-unpin"></a>
### `ntu outlook unpin`

Unpin the selected message or conversation, which returns it to its place by date. The command returns `unpinned` if the message was not pinned.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook unpin MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The command uses the message's row and does not open the message. It returns `message_id` with an `outcome` of `unpinned` when Outlook no longer shows the message as pinned, or `unconfirmed` when the state could not be verified.

[Related MCP fields](../mcp/mail.md#outlook_unpin_message)

<a id="cmd-outlook-move"></a>
### `ntu outlook move`

Move the selected message or conversation to a folder of the mailbox, named as `ntu outlook folders` names it. The command finds a folder that Outlook's Move to menu does not list by typing its name there. A folder that does not exist is refused and is not created. An unread message is left unread where it goes, and `unread` in the result says how it was left: `null` means Outlook had not listed the message in the new folder yet.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook move MESSAGE_ID "Projects"
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `FOLDER` — **Required.** Name of the destination folder. Quote names containing spaces.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `message_id`, `folder`, and an `outcome` of `moved` or `unconfirmed`. A message that is already in the folder gives `moved`. The message keeps its ID in the folder it went to.

[Related MCP fields](../mcp/mail.md#outlook_move_message)

<a id="cmd-outlook-archive"></a>
### `ntu outlook archive`

Move the selected message or conversation to Archive.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook archive MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `message_id`, `folder` set to `Archive`, and an `outcome` of `moved` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_archive_message)

<a id="cmd-outlook-delete"></a>
### `ntu outlook delete`

Move the selected message or conversation to Deleted Items.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook delete MESSAGE_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `message_id`, `folder` set to `Deleted Items`, and an `outcome` of `moved` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_delete_message)

<a id="cmd-outlook-reply"></a>
### `ntu outlook reply`

Use Outlook's Reply action or choose Reply all with `--reply-all`. Type the reply at the prompt or load it from a UTF-8 file. Finish interactive entry with a line containing only a period.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook reply MESSAGE_ID --reply-all --body-file ./reply.txt
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--body-file` — UTF-8 reply file. Omit to type the reply at the prompt.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.
- `--reply-all` — Use Outlook's Reply all action. Omit this flag to reply to the sender.

#### Result

The result gives `message_id` and an `outcome` of `sent` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_reply_message)

<a id="cmd-outlook-forward"></a>
### `ntu outlook forward`

Forward the selected message using Outlook's address picker. Repeat `--to` for each recipient. Add a UTF-8 note with `--body-file` or omit it to forward the message as shown.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook forward MESSAGE_ID --to taylor@example.invalid --body-file ./note.txt
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `--to` — **Required.** Recipient email address. Repeat the option for additional recipients, up to 50 in total.
- `--body-file` — UTF-8 file containing an optional note to add above the forwarded message.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives `message_id`, `recipients`, and an `outcome` of `sent` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_forward_message)

<a id="cmd-outlook-draft"></a>
### `ntu outlook draft`

Fill a new plain-text message and use Outlook's Save draft control.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook draft --to taylor@example.invalid --subject "Project check-in" --body-file ./body.txt
```

#### Arguments and options

- `--to` — **Required.** Recipient email address. Repeat the option for additional recipients, up to 50 in total.
- `--subject` — **Required.** Subject for the new message or draft.
- `--body-file` — **Required.** Readable UTF-8 file containing the text to put in Outlook.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result includes `recipients`, `subject`, and an `outcome` of `saved` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_create_draft)

<a id="cmd-outlook-download-attachment"></a>
### `ntu outlook download-attachment`

Save one attachment named in the reading pane to a new local path. Supply the filename as Outlook displays it. Choose a destination whose parent directory already exists. When several messages of a conversation carry a file of that name, the command names them, and `--item-id` or `--message-offset` chooses one. Pictures attached to a message are saved the same way. An unread message is still unread afterwards.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook download-attachment MESSAGE_ID "notes.pdf" ./notes.pdf
ntu outlook download-attachment MESSAGE_ID "plan.docx" ./plan-v2.docx --message-offset 4
ntu outlook download-attachment MESSAGE_ID "plan.docx" ./plan-v2.docx --item-id ITEM_ID
```

#### Arguments and options

- `MESSAGE_ID` — **Required.** ID from an Outlook inbox, folder, or search result.
- `ATTACHMENT_NAME` — **Required.** Exact filename shown for the attachment in Outlook.
- `DESTINATION` — **Required.** New local file path in an existing directory.
- `--message-offset` — Message of the conversation that carries the file, counted from 0 as in `read`. Needed when several messages carry a file of that name.
- `--item-id` — The `item_id` that `read` gives for the message that carries the file. Use it in place of `--message-offset`.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result returns `message_id`, `attachment_name`, and the absolute `file_saved` path.

[Related MCP fields](../mcp/mail.md#outlook_download_attachment)

<a id="cmd-outlook-send"></a>
### `ntu outlook send`

Review and send a plain-text email with recipients, subject, and body file supplied up front. Outlook resolves addresses through its address picker.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook send --to taylor@example.invalid --subject "Project check-in" --body-file ./body.txt
```

#### Arguments and options

- `--to` — **Required.** Recipient email address. Repeat the option for additional recipients, up to 50 in total.
- `--subject` — **Required.** Subject for the new message or draft.
- `--body-file` — **Required.** Readable UTF-8 file containing the text to put in Outlook.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result includes `recipients`, `subject`, and an `outcome` of `sent` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_send_message)

<a id="cmd-outlook-compose"></a>
### `ntu outlook compose`

Enter recipients, subject, and body in one interactive command. Separate addresses with commas. Finish a typed body with a line containing only a period. Review the full message at the terminal before confirming Send.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook compose
```

#### Arguments and options

- `--body-file` — UTF-8 file with the message body. Omit to type the body at the prompt.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result includes `recipients`, `subject`, and an `outcome` of `sent` or `unconfirmed`.

[Related MCP fields](../mcp/mail.md#outlook_send_message)
