# Service configuration commands

[Back to command catalog](commands.md)

- [`ntu config list`](#cmd-config-list)
- [`ntu config set`](#cmd-config-set)
- [`ntu config unset`](#cmd-config-unset)

## Command details

<a id="cmd-config-list"></a>
### `ntu config list`

Show saved settings and MCP profiles as JSON, in the layout of the [configuration file](../mcp/configuration.md#configuration-file).

#### Usage

```sh
ntu config list
```

#### Arguments and options

- `--help`, `-h`: Show help.

#### Notes

The CLI and local MCP server share [service settings](../mcp/configuration.md#settings). [Profiles](../mcp/configuration.md#profiles) apply only to MCP; use `ntu mcp setup` and `ntu mcp tools` to choose their tools. A value that may be a secret is shown as `[hidden]`.

<a id="cmd-config-set"></a>
### `ntu config set`

Save a setting for the CLI and local MCP server, or the access of an MCP profile.

#### Usage

```sh
ntu config set browser.headless false
ntu config set profiles.personal.access read
ntu config set default_profile personal
ntu config set environment.HTTPS_PROXY http://proxy.example:8080
```

#### Arguments and options

- `NAME`: **Required.** A setting such as `ntulearn.timeout_seconds`, or `default_profile`, `profiles.NAME.access` or `environment.NAME`.
- `VALUE`: **Required.** The value to save in the setting’s expected format.
- `--help`, `-h`: Show help.

#### Notes

Changes apply to the next CLI command. Restart the MCP server to apply them there. An explicit environment variable takes precedence for service settings. Keep credentials out of the configuration file.

<a id="cmd-config-unset"></a>
### `ntu config unset`

Remove a saved setting or profile.

#### Usage

```sh
ntu config unset browser.headless
ntu config unset profiles.chatgpt
```

#### Arguments and options

- `NAME`: **Required.** The dotted setting name to remove. It can be invalid or unknown to your version.
- `--help`, `-h`: Show help.

#### Notes

After removal, a setting uses its default unless an environment variable overrides it. A profile without `access` offers public tools only. Restart the MCP server to apply the change.
