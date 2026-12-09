# MCP configuration

## Configuration file


Local settings are stored in `$XDG_CONFIG_HOME/all-abt-ntu/tools.json` (normally `~/.config/all-abt-ntu/tools.json`), or `%APPDATA%\all-abt-ntu\tools.json` on Windows. The CLI and local MCP share the `env` section. The `profile` and `tools` sections apply only to MCP.

```json
{
  "profile": "personal",
  "tools": {
    "write": true,
    "enabled": ["stars_save_stars_plan"],
    "disabled": ["mazemap_get_directions"],
    "families": {
      "enabled": ["stars", "mazemap"],
      "disabled": ["news"]
    }
  },
  "env": {
    "stars": {"cache_ttl_seconds": 3600},
    "ntulearn": {"headless": false},
    "onestop": {"upload_dir": "/home/me/ntu-uploads"}
  }
}
```

The server enables every tool in the selected profile when you first set it up. In the personal profile, a tool added by a later release stays off until you review it with [`ntu update`](../cli/mcp.md#cmd-update) or enable it by name; `tools.known` records the tools you have reviewed, and setup and `ntu update` maintain it. Family settings apply to tools added later. The Microsoft sign-in tools are not a family you choose: they are on whenever any Outlook tool is on. An individually enabled tool can be used within a disabled family, and an individually disabled tool stays off within an enabled family. `tools enable` and `tools disable` accept families or individual names and update the file.

Set `tools.write` to `false` to advertise only read-only tools in the personal profile. The setting covers actions and downloads, including individually enabled actions. Restart the local MCP server or its tunnel to apply the change.

```sh
ntu config set tools.write false
ntu config unset tools.write
```

All sections are optional, and omitted values use their defaults. To view the settings on demand, run this command.

```sh
uvx --from 'all-abt-ntu[cli]@latest' ntu config list
```

With `ntu` installed, run the configuration commands directly.

```sh
ntu config set ntulearn.headless false
ntu config set stars.cache_ttl_seconds 600
ntu config list
ntu config unset ntulearn.headless
```

The table lists the supported settings under `env`.


| Group         | Settings                                                                                                                 |
| ------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `stars`       | `cache_ttl_seconds`, `personal_cache_ttl_seconds`                                                                        |
| `ntulearn`    | `cache_ttl_seconds`, `headless`, `browser_cookies`, `request_concurrency`, `request_interval_seconds`, `timeout_seconds` |
| `careeraxis`  | `cache_ttl_seconds`, `headless`                                                                                          |
| `onestop`     | `upload_dir`                                                                                                             |
| `outlook`     | `upload_dir`                                                                                                             |
| `downloads`   | `dir`                                                                                                                    |
| `public_http` | `concurrency`, `interval_seconds`, `timeout_seconds`, `max_retry_delay_seconds`                                          |
| `browser`     | `browsers_path` for Playwright, `idle_seconds`                                                                           |


Use JSON booleans for switches, numbers for durations and limits, and strings for paths. Other non-sensitive environment variables can be stored under `env.other`, for example with `ntu config set other.CUSTOM_SETTING value`. Set configuration-location variables such as `XDG_CONFIG_HOME` outside the file. Process environment variables take precedence. Restart the server after changing settings. Use the keyring for credentials.

## Local files

Tools called through MCP save downloads only inside one download directory. The default is `~/Downloads/all-abt-ntu`, created on first use with owner-only access. A destination is a file name or a path inside that directory; anything that resolves outside it, including through `..` or a symbolic link, is refused. Choose another directory with `ntu config set downloads.dir /absolute/directory` or `NTU_DOWNLOAD_DIR`. CLI download commands save wherever you tell them and are not restricted.

One Stop and Outlook uploads read only regular files placed directly inside that service's upload directory, from both the CLI and MCP. The defaults are `onestop-uploads` and `outlook-uploads` under the app configuration directory. Set `onestop.upload_dir` or `outlook.upload_dir` to another absolute directory, or to an empty string to disable uploads for that service.

## Browser sessions

Personal services that need a browser keep a signed-in headless Chromium open between calls so later calls are fast. A browser unused for 15 minutes is closed and reopened on the next call; Outlook is closed only when its Microsoft sign-in is remembered, so it can resume without asking you to approve again. A browser stays open while something is waiting for you: an unexpired One Stop request draft or checkout preview, a prepared Outlook event, or an Outlook message with a visible Send button. Change the period with `ntu config set browser.idle_seconds 300` (60 to 86400).

To disable NTULearn's default browser discovery, run `ntu config set ntulearn.browser_cookies false`. Set an optional `NTULEARN_SESSION_COOKIE` in the process environment only. See the [NTULearn sign-in order](../services/ntulearn/index.md#sessions).
