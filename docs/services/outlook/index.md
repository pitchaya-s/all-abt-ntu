# Outlook

[Service overview](index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Use Outlook on the web with the NTU account saved by `ntu auth save`, the `personal` package extra, and Playwright Chromium. Outlook exposes the features available to the signed-in account through mail, calendar, people, Microsoft To Do, and settings.

## Reusable Microsoft sign-in

```sh
ntu auth microsoft login
ntu auth microsoft status --json
ntu auth microsoft logout
```

`login` opens Outlook to establish and verify Microsoft sign-in in the application’s shared local Chromium profile. Complete number matching on your phone when prompted. Later CLI commands and personal MCP processes can reopen that profile. Future Microsoft-backed services can use the same profile through the shared browser helper and their own sign-in entry point.

The browser profile belongs to the current saved account revision. It uses local state storage and Chromium’s browser-managed persistence. A profile has one browser owner at a time. Finish a command or close the Outlook shell or MCP server that owns it before opening it from a second process. `logout` removes this account’s saved profile from the machine.

Outlook CLI commands try the saved profile first. When Microsoft asks for Authenticator number matching, the command shows the number in the terminal and continues after approval. The personal MCP server can reopen a valid profile. When verification is required, complete it locally with `ntu auth microsoft login`. [Microsoft sign-in tools](../../mcp/tools.md#microsoft-sign-in)

## Code layout

`OutlookClient` provides the mail, calendar, and workspace operations used by the CLI and personal MCP. `OutlookSession` holds the authenticated browser and serializes access to it. `Application` owns both resources.
