# Outlook CLI reference

[Service overview](../index.md) · [CLI reference](index.md) · [MCP reference](../mcp/index.md)

Use `ntu outlook --help` for the command list and append `--help` for command options. The CLI reuses your saved Microsoft profile and prompts for Authenticator approval when Microsoft requires it. [Microsoft sign-in](../../../cli/auth.md#remember-microsoft-sign-in)

## Commands

| Command | What it does |
| --- | --- |
| `ntu outlook inbox` | List loaded rows in the selected inbox view |
| `ntu outlook folders` | List visible mailbox folders |
| `ntu outlook messages FOLDER` | List loaded rows in a named folder |
| `ntu outlook search QUERY` | Run an Outlook mailbox search |
| `ntu outlook read MESSAGE_ID` | Read a conversation from a returned message ID |
| `ntu outlook send --to ADDRESS --subject SUBJECT --body-file FILE` | Review and send a plain-text message |
| `ntu outlook compose` | Enter, review, and send a message in one guided command |
| `ntu outlook calendar create` | Prepare and review a personal calendar event before saving |
| `ntu outlook calendar`, `people`, `tasks`, `settings` | Open the respective workspace and list its available controls |
| `ntu outlook workspace [AREA]` | Inspect the active page or open an Outlook area |
| `ntu outlook interact ACTION_FILE` | Confirm and run one action against a named Outlook control |
| `ntu outlook shell` | Keep the browser and its current page open across commands |

Use `--json` (`-j`) for structured output. The `inbox`, `messages`, and `search` commands accept `--limit` (`-l`) from 1 through 25 and default to 10. Outlook returns the rows it has loaded in the current view. Quote folder names and search queries with spaces. Opening a conversation can mark it as read.

```sh
ntu outlook inbox --limit 5
ntu outlook messages "Sent Items" --json
ntu outlook search "meeting notes"
```

## Guided workflows

`ntu outlook compose` prompts for recipients, subject, and a multiline body. Enter a line containing only `.` to finish typing, or supply `--body-file`. Review the full message before confirming Send. Use `ntu outlook send` to pass the recipient, subject, and body file up front. Repeat `--to` for multiple recipients. If a send returns `unconfirmed`, check Sent Items before retrying.

`ntu outlook calendar create` prompts for a title and start and end times in `YYYY-MM-DD HH:MM` format. Enter the times in your Outlook calendar’s time zone. Review the actual dates and time zones Outlook displays before confirming Save. Declining closes the unsaved editor. If Outlook returns `unconfirmed`, check the calendar before retrying.

## Workspace actions

Use `ntu outlook shell` to keep the Outlook page open across a workflow. At the `outlook>` prompt, enter commands such as `workspace mail` and `interact action.json`. Enter `exit` when finished. The action file holds one JSON action object using the same fields as the MCP tool's `action` argument. [Workspace action fields](../mcp/index.md#workspace-actions)
