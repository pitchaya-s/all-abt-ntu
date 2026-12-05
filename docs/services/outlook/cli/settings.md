# Outlook settings CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/settings.md)

Open Outlook settings to find the mail, calendar, account, and notification preferences exposed in your account. For a workflow across several views, run `ntu outlook shell`, open `workspace settings --json`, and run `interact ACTION_FILE` on the selected control inside that shell. [Workspace commands](workspace.md)

## Command details

<a id="cmd-outlook-settings"></a>
### `ntu outlook settings`

Open Outlook settings and inspect the preferences and controls exposed by the signed-in account. Use the Outlook shell for changes that need multiple steps.

#### Usage

```sh
ntu outlook settings --json
```

#### Arguments and options

- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The workspace result includes `area` set to `settings`, visible `text` and `controls`, and control pagination fields.

[Related MCP fields](../mcp/workspace.md#outlook_workspace)
