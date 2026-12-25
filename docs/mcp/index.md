# MCP setup

Connect a cloud AI client to the [hosted endpoint](hosted-endpoint.md), or run your own HTTP server with the [hosting guide](hosting.md).

## Local setup

Install `ntu` with MCP support, then run setup.

```sh
uv tool install --python '>=3.10,<3.15' 'all-abt-ntu[cli,mcp,personal]@latest'
ntu mcp setup
```

Choose a profile, tools, and clients. Setup registers the absolute path to the installed `ntu`, so clients find it without relying on their `PATH`. When you configure a client by hand, use the absolute path if the client cannot find `ntu`.

To start the public stdio server directly, run the following command.

```sh
ntu mcp --profile public
```

Run [`ntu update`](../cli/mcp.md#cmd-update) to upgrade the installed copy and choose which tools added by a new release to enable.

### Run without installing

`uvx` runs the latest release without installing it.

```sh
uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[cli,mcp,personal]@latest' ntu mcp setup
```

Setup run this way registers `uvx` with your clients, so they start the newest release each time. To start the public stdio server directly, run the following command.

```sh
uvx --from 'all-abt-ntu[mcp]@latest' ntu mcp --profile public
```

Prefix the other `ntu` commands on this page the same way, such as `uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[cli,mcp,personal]@latest' ntu mcp tools list`. Each client section below shows its `uvx` configuration.

## Choose tools

List tool families or change which tools are enabled.

```sh
ntu mcp tools list
ntu mcp tools list --all
ntu mcp tools disable ntulearn
ntu mcp tools enable mazemap_get_directions
```

Run `setup` again to change your access or family selection; press → on a family there to choose its individual tools. `tools list` shows families, and `--all` shows individual tools. `[~]` means a family is partially enabled. Commands manage the default profile; add `--profile NAME` before `tools` for another. Disabling a family also disables tools added to it later. Explicitly enabling a family enables all its tools in the active profile, including actions and downloads. You can disable individual tools afterward. Restart the MCP server after changes. Settings do not affect the hosted server.

Without saved settings, the server uses the public profile. See [Configuration file](configuration.md#configuration-file) for the file format and service settings.

## Profiles

Profiles limit which tools a local server can offer:

- **public:** public information only.
- **personal** includes public and authenticated tools. Actions and downloads are available by default. Run `ntu config set profiles.personal.access read` for a read-only personal server.
- **Your own**, each with its own access and tools. For example, `ntu mcp --profile chatgpt setup` creates one and registers it with the clients you select. See [Profiles](configuration.md#profiles).

Setup saves your default profile. Pass `--profile` to start another. Each profile keeps its own tool selection. MCP clients can apply their own approval settings before sending an action or download call.

## Codex

Add this block to `~/.codex/config.toml`.

```toml
[mcp_servers.all-abt-ntu-mcp]
command = "ntu"
args = ["mcp"]
startup_timeout_sec = 120
tool_timeout_sec = 240
```

To launch through `uvx` without installing, use these values in the same block.

```toml
command = "uvx"
args = ["--python", ">=3.10,<3.15", "--from", "all-abt-ntu[mcp,personal]@latest", "ntu", "mcp"]
```

On Linux, add this line to the same server block if it needs access to your desktop keyring.

```toml
env_vars = ["DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"]
```

For keyring-based sign-in, start Codex from a terminal where `ntu auth status` succeeds. NTULearn can also authenticate using a [validated cookie session](../services/ntulearn/index.md#sessions). Restart Codex and check `codex mcp list`.

Remove any fixed D-Bus address from the server block so `env_vars` can forward the current session when Codex starts.

## Claude Code

Register the server for your user.

```sh
claude mcp add --scope user all-abt-ntu-mcp -- ntu mcp
```

To launch through `uvx` without installing, register this command.

```sh
claude mcp add --scope user all-abt-ntu-mcp \
  -- uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[mcp,personal]@latest' ntu mcp
```

Check `claude mcp list` or `/mcp` inside Claude Code. See [Claude Code's MCP guide](https://code.claude.com/docs/en/mcp) for details.

## OpenCode

Add this configuration to `~/.config/opencode/opencode.json` or `opencode.jsonc`. If both files exist, configure the active file manually.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "all-abt-ntu-mcp": {
      "type": "local",
      "command": ["ntu", "mcp"],
      "enabled": true,
      "timeout": 240000
    }
  }
}
```

To launch through `uvx` without installing, use this `command` array.

```json
["uvx", "--python", ">=3.10,<3.15", "--from", "all-abt-ntu[mcp,personal]@latest", "ntu", "mcp"]
```

Check `opencode mcp list`. See [OpenCode's MCP guide](https://docs.opencode.ai/docs/mcp-servers/) for details.

## Claude Desktop

`ntu mcp setup` can add the server to Claude Desktop for you. To configure it by hand, add this block to `claude_desktop_config.json`. You can open the file from **Settings → Developer → Edit Config**. It is in `~/Library/Application Support/Claude/` on macOS, `%APPDATA%\Claude\` on Windows and `~/.config/Claude/` on Linux.

```json
{
  "mcpServers": {
    "all-abt-ntu-mcp": {
      "command": "/absolute/path/to/ntu",
      "args": ["mcp"]
    }
  }
}
```

Claude Desktop may not see your shell's `PATH`, so use the absolute path printed by `which ntu` (`where ntu` on Windows). To launch through `uvx` without installing, set `command` to the absolute path of `uvx` and use these `args`.

```json
["--python", ">=3.10,<3.15", "--from", "all-abt-ntu[mcp,personal]@latest", "ntu", "mcp"]
```

Quit Claude Desktop completely and reopen it. To check that the server loaded, open **+ → Connectors → Manage connectors** in the message box and look for `all-abt-ntu-mcp`. This adds the local server, including personal tools. To use the public tools without installing anything, add the [hosted endpoint](hosted-endpoint.md) as a connector instead. See [Claude's local MCP guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers) for details.

## Manual install

Clone the repository and run the server from a local checkout:

```sh
git clone --branch main https://github.com/pitchaya-s/all-abt-ntu.git
cd all-abt-ntu
uv sync --no-default-groups --extra mcp
uv run --no-sync ntu mcp
```

For setup and personal tools, run `uv sync --no-default-groups --extra cli --extra mcp --extra personal`, then `uv run --no-sync ntu mcp setup` to choose your tools. See [Credentials](../getting-started.md#credentials) to manage your account.

The process uses MCP stdio, so it stays open while its MCP client is connected. Course responses are cached in memory for one hour by default; vacancy snapshots are cached for at most 60 seconds. Set `NTU_CACHE_TTL_SECONDS` to change the cache time or use `0` to disable caching.

## Chromium

Browser-based services need Playwright and its matching Chromium build. You can list personal MCP tools and use public tools before installing Chromium. With an installed `ntu`, run `ntu mcp setup` or `ntu cli setup` and select Chromium installation.

If your client launches the server through `uvx`, install Chromium through the same package selection.

```sh
uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[mcp,personal]@latest' playwright install chromium
```

For a repository checkout, include `--extra personal` in the appropriate `uv sync` command above, then run `uv run --no-sync playwright install chromium`. Playwright versions can require different Chromium builds, so repeat the matching command after upgrading. NTULearn can reuse an existing validated browser session for reads without launching Chromium.

See the [configuration guide](configuration.md#configuration-file) for settings and environment variables.
