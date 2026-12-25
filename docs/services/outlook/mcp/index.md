# Outlook MCP reference

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [Data types](types.md)

Outlook tools run in the local personal MCP profile and can reuse the shared Microsoft browser profile. Manage that sign-in with the `microsoft_auth_*` tools, which are on whenever a tool that needs it is on. Outlook mail and workspace content returned by these tools is visible to the MCP client. [Microsoft sign-in tools](../../../mcp/tools.md#microsoft-sign-in)

All Outlook tools are enabled by default in the personal profile. Give the profile `read` [access](../../../mcp/configuration.md#profiles) to hide tools with side effects, including opening a message. Use `ntu mcp --profile personal tools disable TOOL_NAME` to hide an individual tool. Restart the local server to apply the selection. [MCP tool configuration](../../../mcp/configuration.md)

Each tool has an argument example and tables for its inputs and structured output. Replace uppercase placeholders with values returned by a listing or workspace inspection. An `unconfirmed` outcome means Outlook did not show enough evidence to verify the action. Check the relevant folder, appointment, contact list, or task list before retrying.

## Tools

- [Mail](mail.md) for browsing, reading, sending, and organizing messages
- [Calendar](calendar.md) for viewing and managing appointments
- [People](people.md) for managing personal contacts
- [Tasks](tasks.md) for managing Microsoft To Do items
- [Settings](settings.md) for inspecting and changing Outlook preferences
- [Workspace actions](workspace.md) for interacting with named controls

<a id="workspace-actions"></a>
The [workspace reference](workspace.md) lists action fields and control selection options.
