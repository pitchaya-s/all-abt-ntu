# Outlook settings MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [CLI reference](../cli/settings.md)

## Inspect settings

Set `area` to `settings` to inspect the settings available to your account. The output includes visible text and named controls for mail, calendar, account, and notification preferences. [Workspace input and output](workspace.md#outlook_workspace)

```json
{"area": "settings"}
```

## Change a preference

1. Choose the settings section from the returned `controls`. Copy its `role` and `name` into a `click` action.
2. Inspect the returned view for the preference. Use the action kind appropriate for its control, such as `check` for a checkbox or `select` for a native dropdown.
3. If Outlook displays a Save control, invoke it as a separate action. Read the updated workspace to verify the setting.

Each action targets the current page in the same MCP server session. [Action values](workspace.md#action-values) · [Action input and output](workspace.md#outlook_workspace_action)
