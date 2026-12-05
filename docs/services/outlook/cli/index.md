# Outlook CLI reference

[Service overview](../index.md) · [MCP reference](../mcp/index.md)

Use `ntu outlook --help` for the command list and append `--help` for command options. The CLI reuses your saved Microsoft profile and prompts for Authenticator approval when Microsoft requires it. [Microsoft sign-in](../../../cli/auth.md#remember-microsoft-sign-in)

Replace uppercase placeholders and example addresses with values from your mailbox or Outlook workspace. Commands that send, change, open a message, or save a file require an interactive confirmation. Where available, `--json` writes the structured result to stdout while prompts stay in the terminal.

## Commands

- [Mail](mail.md) for browsing, reading, sending, and organizing messages
- [Calendar](calendar.md) for viewing and managing appointments
- [People](people.md) for managing personal contacts
- [Tasks](tasks.md) for managing Microsoft To Do items
- [Settings](settings.md) for inspecting and changing Outlook preferences
- [Workspace actions](workspace.md) for interacting with named controls

<a id="guided-workflows"></a>
[Compose and send an email](mail.md#compose-and-send) or [create a calendar appointment](calendar.md#create-an-appointment) in one guided command.

<a id="workspace-actions"></a>
Use [the Outlook shell](workspace.md) to keep the current page open across commands.
