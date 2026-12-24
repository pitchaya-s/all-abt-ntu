# Authentication commands

[Back to command catalog](commands.md)

- [`ntu auth save`](#cmd-auth-save)
- [`ntu auth status`](#cmd-auth-status)
- [`ntu auth login outlook`](#cmd-auth-login)
- [Remember Microsoft sign-in](#remember-microsoft-sign-in)
- [`ntu auth delete`](#cmd-auth-delete)

## Command details

<a id="cmd-auth-save"></a>
### `ntu auth save`

Prompt for an NTU account and save it in the native OS keyring.

#### Usage

```sh
ntu auth save
```

#### Arguments and options

- `--help`, `-h`: Show help.

#### Notes

Use an interactive local terminal. The password is hidden while typing and is not accepted as a command argument. Running this again replaces the saved account and removes the Microsoft sign-in saved for the previous one, so sign in again with `ntu auth microsoft login`. If a running MCP server or Outlook shell is using that sign-in, the command saves the account, leaves the sign-in, and tells you to run `ntu auth microsoft logout` later.

<a id="cmd-auth-status"></a>
### `ntu auth status`

Check whether credentials are stored in the native keyring.

#### Usage

```sh
ntu auth status
ntu auth status --json
```

#### Arguments and options

- `--json`, `-j` writes the storage status as JSON.
- `--help`, `-h`: Show help.

#### Notes

This checks credential storage without revealing the account or password; it does not verify a service login.

<a id="cmd-auth-login"></a>
### `ntu auth login outlook`

Check Outlook sign-in with the NTU account saved in the native OS keyring. Install the `personal` extra and Playwright Chromium before running the check.

```sh
ntu auth login outlook
```

The headless browser stops at the first interactive verification prompt and reports the detected method. It closes after the check. The command exits successfully when the Outlook mailbox opens and returns a nonzero exit code for a prompt or sign-in failure.

### Remember Microsoft sign-in

Run `ntu auth microsoft login` to sign in through Outlook and save browser sign-in in the shared local Microsoft profile. `ntu auth microsoft status` reports whether a profile was saved. `ntu auth microsoft logout` removes the saved profile, including one left by an earlier account, and works without saved credentials. Outlook, the Student Intranet, InPlace, One Stop, Library exam papers and Library facility schedules all use this sign-in. See the [Outlook guide](../services/outlook/index.md#reusable-microsoft-sign-in) for profile reuse and browser ownership.

If the saved sign-in expires, a command such as `ntu outlook inbox` starts renewal and prompts for Authenticator approval in your terminal. After you approve, the command continues. Over MCP, `microsoft_auth_start` returns the same prompt and number for the AI client to show you. [Microsoft sign-in tools](../mcp/tools.md#microsoft-sign-in)

<a id="cmd-auth-delete"></a>
### `ntu auth delete`

Remove the saved NTU credentials from the native keyring, together with the saved Microsoft sign-in.

#### Usage

```sh
ntu auth delete
```

#### Arguments and options

- `--help`, `-h`: Show help.

#### Notes

The command requires local confirmation. It removes the saved Microsoft browser profile first. If a running MCP server or Outlook shell is using it, nothing is deleted: stop that process and run the command again.
