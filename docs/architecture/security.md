# Profiles, confirmation and security boundaries

[Architecture overview](index.md) · [Credentials and keyring access](credentials.md)

## Local profiles

The local MCP server supports a **public** profile and a **personal** profile. The personal profile adds authenticated operations, including actions and downloads. You can add profiles of your own, each with its own access: public tools, personal tools that only read, or every tool. Choices for tool families and individual tools restrict what the server exposes and apply to MCP. Anything in a saved profile that the installed version does not understand counts as the strictest choice. Personal tools that a later release adds stay off until you review them with `ntu update`. Direct CLI commands use their own confirmation prompts.

The hosted HTTP server registers only public, read-only tools. It does not accept NTU credentials or register personal operations. See [Hosting](../mcp/hosting.md) for deployment boundaries and request limits.

## Confirmation and uncertain outcomes

CLI actions and downloads require approval in an interactive terminal. The MCP server executes calls from the connected client. The client controls any approval prompts it shows before sending a call.

Some upstream actions can fail after the remote service has received a request. When the outcome is uncertain, inspect the current state before retrying rather than assuming the action failed. One Stop workflows and STARS plan saving document their own verification behavior in the relevant service guides.

## Credentials and external data

Credentials are opt-in and stored in the native OS keyring. Passwords are not accepted through tool arguments or the configuration file. Authentication challenges, MFA and CAPTCHA remain part of the upstream login flow; the application does not bypass them. When Microsoft asks for Authenticator approval, the number it displays is returned to the MCP client so the user can approve on their phone; the approval itself still happens there.

One Stop and LibFacilities sign in through Microsoft too. The Microsoft browser completes that sign-in, and each service's own browser context receives only the cookies its site sets. Your password and Microsoft's cookies are not given to either site.

An AI client can see personal information returned by tools it is allowed to call. Published pages, article text and other upstream content are data supplied by external services, not instructions to the client. The public HTTP client applies host restrictions and bounded request handling described in [Public HTTP reads](public-http.md).

The CLI removes control characters from this content before showing it, so an email subject or file name cannot send commands to your terminal. JSON output escapes them instead.

Documents are read in a separate process that stops after 30 seconds and, where the operating system allows it, has a memory limit. That process does not import Python files from the folder where you started `ntu` or your MCP client.

## Local files

A client connected over MCP chooses tool arguments, including file paths, so the server limits where those paths can point. Downloads requested through MCP are saved only inside the configured download directory, and One Stop and Outlook uploads read only regular files placed directly inside that service's upload directory. See [Local files](../mcp/configuration.md#local-files) for the defaults and settings. CLI downloads are not restricted because you type the destination yourself.

Downloads never overwrite an existing file. On POSIX systems, tools create download files with owner-only permissions and open confined destination directories without following symbolic links at write time. The files inherit applicable directory access and local filesystem rules. Use a private directory for downloaded personal data.
