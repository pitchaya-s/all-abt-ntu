# Outlook

[Service overview](index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Use Outlook on the web with the NTU account saved by `ntu auth save`, the `personal` package extra, and Playwright Chromium. Outlook exposes the features available to the signed-in account through mail, calendar, people, Microsoft To Do, and settings.

## Reusable Microsoft sign-in

```sh
ntu auth microsoft login
ntu auth microsoft status --json
ntu auth microsoft logout
```

`login` opens Outlook to establish and verify Microsoft sign-in in the application’s shared local Chromium profile. Complete number matching on your phone when prompted. Later CLI commands and personal MCP processes can reopen that profile. The Student Intranet, InPlace, One Stop, Library exam papers and Library facility schedules reuse that sign-in in separate tabs.

The saved profile belongs to the current NTU account revision. Only one process can own it at a time. The [shared browser](../../mcp/configuration.md#browser-sessions) can reserve an existing profile when another service starts Chromium first. Finish the command or close the server that owns it before opening it in a second process.

Chromium selects the profile at startup. To remember Microsoft sign-in for the first time, sign in before starting other browser work. If the server already has an incompatible browser open, finish pending work and let those sessions go idle or restart the server. A temporary Microsoft sign-in can use an isolated context in the running browser.

Logging out closes the Microsoft pages and revokes the saved sign-in. If other services are still using Chromium, their sessions stay open and the server removes the profile files when Chromium exits.

Outlook CLI commands try the saved profile first. When Microsoft asks for Authenticator number matching, the command shows the number in the terminal and continues after approval. The personal MCP server can reopen a valid profile. When verification is required, `microsoft_auth_start` returns the Authenticator prompt and number for the AI client to show you, and the sign-in continues after you approve on your phone. You can also complete it in a terminal with `ntu auth microsoft login`. [Microsoft sign-in tools](../../mcp/tools.md#microsoft-sign-in)

## Code layout

`OutlookClient` provides the mail, calendar, contacts, task, and workspace operations used by the CLI and personal MCP. The `browser/` package contains the signed-in session and Outlook web controls. The `browser/mail/` package handles message lists, full bodies, attachments, and mail actions. `Application` owns the client and session.
