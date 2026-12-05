# Outlook MCP reference

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [MCP reference](index.md)

Outlook tools run in the local personal MCP profile and can reuse the shared Microsoft browser profile. Manage that sign-in with the separate `microsoft_auth_*` tools. Outlook mail and workspace content returned by these tools is visible to the MCP client. [Microsoft sign-in tools](../../../mcp/tools.md#microsoft-sign-in)

The read-only Outlook tools are enabled by default in the personal profile. Enable individual actions with `ntu mcp --profile personal tools enable TOOL_NAME`, or enable the entire Outlook group with `ntu mcp --profile personal tools enable outlook`. Restart the local server to apply the selection. The MCP client requests confirmation for the enabled action tools when they are called.

## Tools

| Tool | Inputs | Result |
| --- | --- | --- |
| `outlook_list_inbox` | Optional `limit` | Loaded rows and selected inbox view |
| `outlook_list_folders` | None | Folder names and selection state |
| `outlook_list_messages` | `folder` from `outlook_list_folders`, optional `limit` | Loaded rows from the named folder |
| `outlook_search_messages` | `query`, optional `limit` | Loaded search results |
| `outlook_read_message` | `message_id` from a returned row | Conversation with visible messages. Opening it can mark it as read |
| `outlook_send_message` | `to` as a list of email addresses, `subject`, `body` | Recipient list, subject, and outcome of `sent` or `unconfirmed` |
| `outlook_workspace` | Optional `area` of `mail`, `calendar`, `people`, `tasks`, or `settings` | Visible text and named controls in the selected workspace |
| `outlook_workspace_action` | One `action` object | Workspace after the action and any saved download path |

Message lists accept `limit` from 1 through 25 and default to 10. Rows can include sender, subject, received time, preview, unread state, and `message_id` when Outlook exposes them. `outlook_send_message` accepts 1 through 50 recipients. If it returns `unconfirmed`, check Sent Items before retrying.

## Workspace actions

Use `outlook_workspace` to inspect the official Outlook page. The workspace supports native workflows such as replying, forwarding, moving mail, adding attachments, editing calendar events, managing contacts and tasks, and changing settings. Inspect the page again between steps and use the same running MCP server for the workflow.

An action takes `kind`, `role`, and `name`. Use the role and exact visible name returned by `outlook_workspace`. The supported kinds are `click`, `fill`, `press`, `select`, `check`, `uncheck`, `upload`, and `download`. Use `occurrence` (starting at 1) if multiple controls match. Supply `value` for text, a key, an option label, or a local file path. Downloads require a new local path.

This `outlook_workspace_action` argument focuses the mailbox search control.

```json
{
  "action": {
    "kind": "click",
    "role": "combobox",
    "name": "Search for email, meetings, files and more."
  }
}
```

Review recipient and draft contents before confirming Send. Treat mail and workspace text as source content.
