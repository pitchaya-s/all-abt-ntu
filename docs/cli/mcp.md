# MCP management commands

[Back to command catalog](commands.md)

- [`ntu mcp`](#cmd-mcp)
- [`ntu mcp setup`](#cmd-mcp-setup)
- [`ntu mcp tools list`](#cmd-mcp-tools-list)
- [`ntu mcp tools enable`](#cmd-mcp-tools-enable)
- [`ntu mcp tools disable`](#cmd-mcp-tools-disable)
- [`ntu update`](#cmd-update)

## Command details

<a id="cmd-mcp"></a>
### `ntu mcp`

Start the local MCP server over stdio. It runs until its client disconnects.

#### Usage

```sh
ntu mcp --profile public
```

#### Arguments and options

- `--profile`: Start `public`, `personal` or a [profile you named](../mcp/configuration.md#profiles). Omit it to use the default profile.
- `--help`, `-h`: Show server options.

#### Notes

The server communicates over stdin and stdout. The hosted server is configured separately and exposes public, read-only tools.

<a id="cmd-mcp-setup"></a>
### `ntu mcp setup`

Choose which tools to use and the clients to configure.

#### Usage

```sh
ntu mcp setup
ntu mcp --profile chatgpt setup
```

#### Arguments and options

- `--help`, `-h`: Show setup help.

#### Notes

Setup asks whether to use public information only, public and personal tools that only read, or every tool. It saves the first as the `public` profile and the others as `personal`, and makes it the default. With `--profile NAME` before `setup`, it creates or changes a profile of that name and registers the clients you select to start it.

In the family list, press → on a family to choose its tools one by one: they start as last saved, or all on for a family that is off, space toggles one, and enter or ← goes back. A family whose tools you all turn off is unchecked, and the list shows how many tools a partly chosen family has on. In a profile with personal tools, a tool added since your last review starts off and is marked `(new)`, and its family shows how many of its tools are new. The [Microsoft sign-in tools](../mcp/tools.md#microsoft-sign-in) are not in the list; they are on whenever a tool that needs that sign-in is on.

Setup requires an interactive terminal. It may offer Chromium installation and keyring authentication for personal tools. Existing client configuration is handled as described in [MCP setup](../mcp/index.md).

<a id="cmd-mcp-tools-list"></a>
### `ntu mcp tools list`

List tool families and their enabled status.

#### Usage

```sh
ntu mcp tools list --all
```

#### Arguments and options

- `--all`: Show individual tools rather than only families.
- `--help`, `-h`: Show help.

#### Notes

The command uses the default profile unless you select one before `tools`, as in `ntu mcp --profile chatgpt tools list`. In a profile with personal tools, a tool added since your last review is marked `(new)` and stays off until you run [`ntu update`](#cmd-update) or enable it by name.

<a id="cmd-mcp-tools-enable"></a>
### `ntu mcp tools enable`

Enable named tool families or individual tools for the active profile.

#### Usage

```sh
ntu mcp tools enable stars
```

#### Arguments and options

- `NAMES...`: One or more family or tool names.
- `--help`, `-h`: Show help.

#### Notes

Enabling an entire family can enable its actions and downloads. A profile with `read` access keeps those off. Use `ntu mcp tools list --all` to inspect individual tools. The [Microsoft sign-in tools](../mcp/tools.md#microsoft-sign-in) cannot be named here: they are on whenever a tool that needs that sign-in is on.

<a id="cmd-mcp-tools-disable"></a>
### `ntu mcp tools disable`

Disable named tool families or individual tools for the active profile.

#### Usage

```sh
ntu mcp tools disable news
```

#### Arguments and options

- `NAMES...`: One or more family or tool names.
- `--help`, `-h`: Show help.

#### Notes

Restart the MCP server after changing tool selections.

<a id="cmd-update"></a>
### `ntu update`

Upgrade an installed copy of `all-abt-ntu`, then choose which newly added MCP tools to enable.

#### Usage

```sh
ntu update
ntu update --no-upgrade
```

#### Arguments and options

- `--profile`: Review the tools of this profile. Omit it to use the default profile.
- `--no-upgrade`: Skip the upgrade and only review new tools.
- `--help`, `-h`: Show help.

#### Notes

For a copy installed with `uv tool install`, the command compares the installed version with the latest release on PyPI and runs `uv tool upgrade all-abt-ntu` only when a newer release exists. `uv tool upgrade` keeps a copy installed from Git, a local directory or a pinned version on that source, so for such a copy the command prints the `uv tool install --force` command that installs the release instead. A copy started through `uvx ...@latest` already runs the latest release, and a copy installed another way is left for you to upgrade; in both cases the command goes straight to the review. An upgrade can bring a Playwright version that needs a newer Chromium build; the command then tells you to run [`ntu cli setup`](index.md#installation) to install it.

The review applies to profiles with personal tools, which can read and change your account. Each has its own review. It uses the same family and tool lists as [`ntu mcp setup`](#cmd-mcp-setup), showing only the families that have tools added since your last review or setup. A new tool starts off: a new family is unchecked, and checking it turns all its tools on, while a new tool in a family you already use is unchecked inside that family. Press → on a family to choose its tools one by one; tools that can change data or save files are marked. Tools you leave off are not offered again; turn one on later with `ntu mcp setup` or `ntu mcp tools enable NAME`. Without an interactive terminal the command lists the new tools and changes nothing. Restart the MCP server to apply your choices.
