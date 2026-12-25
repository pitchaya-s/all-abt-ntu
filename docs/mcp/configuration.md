# MCP configuration

## Configuration file

Local settings are stored in `$XDG_CONFIG_HOME/all-abt-ntu/config.json` (normally `~/.config/all-abt-ntu/config.json`), or `%APPDATA%\all-abt-ntu\config.json` on Windows. `ntu mcp setup`, `ntu mcp tools` and `ntu config` write it for you, and you can edit it by hand. If you used 0.1.0-beta.8 or earlier, see [Move from tools.json](#move-from-toolsjson).

```json
{
  "$schema": "https://pitchaya-s.github.io/all-abt-ntu/config.schema.json",
  "version": 1,
  "default_profile": "personal",
  "profiles": {
    "personal": {
      "access": "full",
      "tools": {"news": "off", "outlook_send_message": "off"}
    },
    "chatgpt": {
      "access": "read",
      "tools": {"onestop": "off"}
    }
  },
  "settings": {
    "stars": {"cache_ttl_seconds": 3600},
    "browser": {"headless": false},
    "onestop": {"upload_dir": "/home/me/ntu-uploads"}
  },
  "environment": {"HTTPS_PROXY": "http://proxy.example:8080"}
}
```

Every section is optional. The CLI and local MCP server share `settings` and `environment`; `default_profile` and `profiles` apply only to MCP. With `$schema`, editors such as VS Code complete names and mark mistakes. `version` is the layout of the file, so leave it as it is. Restart the local MCP server or its tunnel after a change.

### Profiles

A profile decides which tools a local MCP server offers. `ntu mcp` starts the `default_profile`, or `public` if there is none. `ntu mcp --profile NAME` starts another. The `public` and `personal` profiles always exist. Name others yourself to give each AI client its own tools:

```sh
ntu mcp --profile chatgpt setup
```

Setup asks for the access and tools of the new profile, then adds `--profile chatgpt` to the clients you select. Choices in one profile don't affect another. Remove a profile with `ntu config unset profiles.chatgpt`.

`access` sets what a profile can offer:

| Access   | Tools                                                          |
| -------- | -------------------------------------------------------------- |
| `public` | Public information only. The `public` profile always uses this |
| `read`   | Public and personal tools that only read                       |
| `full`   | Every tool, including actions and downloads                    |

```sh
ntu config set profiles.personal.access read
ntu config set default_profile personal
```

`tools` turns families and individual tools `on` or `off`. A tool's own entry goes before its family's, so one tool can be on in a family that is off. `read` access keeps tools that change data or save files off, whatever their entry. A tool without an entry is on, except in a profile with personal tools when a later release added it: it stays off until you review it with [`ntu update`](../cli/mcp.md#cmd-update) or enable it by name. The tools you have reviewed are recorded outside this file, in `~/.local/state/all-abt-ntu/reviewed-tools.json` (`%LOCALAPPDATA%\all-abt-ntu` on Windows). If that record is lost, newer tools turn off until you review them again. The [Microsoft sign-in tools](tools.md#microsoft-sign-in) have no entry: they are on whenever a tool that needs that sign-in is on.

### Settings

```sh
ntu config set browser.headless false
ntu config set stars.cache_ttl_seconds 600
ntu config list
ntu config unset browser.headless
```

| Group         | Settings                                                                                                     |
| ------------- | ------------------------------------------------------------------------------------------------------------ |
| `stars`       | `cache_ttl_seconds`, `personal_cache_ttl_seconds`                                                            |
| `ntulearn`    | `cache_ttl_seconds`, `browser_cookies`, `request_concurrency`, `request_interval_seconds`, `timeout_seconds` |
| `careeraxis`  | `cache_ttl_seconds`                                                                                          |
| `onestop`     | `upload_dir`                                                                                                 |
| `outlook`     | `upload_dir`                                                                                                 |
| `downloads`   | `dir`                                                                                                        |
| `public_http` | `concurrency`, `interval_seconds`, `timeout_seconds`, `max_retry_delay_seconds`                              |
| `browser`     | `headless`, `browsers_path` for Playwright, `idle_seconds`                                                   |

Use JSON booleans for switches, numbers for durations and limits, and strings for paths. Omitted settings use their defaults, and variables set in the process environment take precedence.

`environment` holds other environment variables that are not sensitive, for example from `ntu config set environment.CUSTOM_SETTING value`. Set configuration-location variables such as `XDG_CONFIG_HOME` outside the file, and use the keyring for credentials.

### Files from other versions

A setting that your version does not have, such as one saved by a newer release, is ignored, named in a message on stderr and kept in the file. In a profile, whatever your version does not know counts as the strictest choice: an unknown key or `access` leaves only public tools, and an unknown word for a tool turns it off. An invalid setting stops the command and names what to correct. A file with a newer `version` is refused, so that no restriction in it is missed; upgrade that copy to use it.

### Move from tools.json

Releases up to 0.1.0-beta.8 saved everything in `tools.json`, in the same folder. Later releases do not read or change that file, so set up again:

1. Run `ntu mcp setup` and choose your access and tools. Every tool starts selected, including the ones you had turned off.
2. Repeat each setting under `env` with `ntu config set`, such as `ntu config set ntulearn.timeout_seconds 60`.
3. Restart your MCP clients. Delete `tools.json` when no older copy of `ntu` uses it.

Until then, `ntu mcp` offers the public tools, and a client that starts `ntu mcp --profile personal` gets an error instead of the tools you had turned off. To move without the interactive setup, set the access first:

| In `tools.json`                       | Command                                                         |
| ------------------------------------- | --------------------------------------------------------------- |
| `tools.write`                         | `ntu config set profiles.personal.access full`, or `read` if it was `false` |
| `profile`                             | `ntu config set default_profile personal`                       |
| `tools.disabled`, `families.disabled` | `ntu mcp --profile personal tools disable NAME...`              |
| `tools.enabled`                       | `ntu mcp --profile personal tools enable NAME...`               |
| `tools.known`                         | `ntu update --no-upgrade --profile personal` to review newer tools |
| `env.GROUP.NAME`                      | `ntu config set GROUP.NAME VALUE`                               |
| `env.other.NAME`                      | `ntu config set environment.NAME VALUE`                         |

Do not rename `tools.json` to `config.json`; the layouts differ and the file is refused. `ntulearn.headless` and `careeraxis.headless` are now one setting, `browser.headless`, because both services share a browser. `ntu config` still accepts both old names and `tools.write`, and the environment variables `NTULEARN_HEADLESS` and `CAREERAXIS_HEADLESS` still work.

## Local files

Tools called through MCP save downloads only inside one download directory. The default is `~/Downloads/all-abt-ntu`, created on first use with owner-only access. A destination is a file name or a path inside that directory, and missing folders in the path are created; anything that resolves outside it, including through `..` or a symbolic link, is refused. Choose another directory with `ntu config set downloads.dir /absolute/directory` or `NTU_DOWNLOAD_DIR`. CLI download commands save wherever you tell them and are not restricted.

One Stop and Outlook uploads read only regular files placed directly inside that service's upload directory, from both the CLI and MCP. The defaults are `onestop-uploads` and `outlook-uploads` under the app configuration directory. Set `onestop.upload_dir` or `outlook.upload_dir` to another absolute directory, or to an empty string to disable uploads for that service.

## Browser sessions

Each local MCP server starts one Chromium instance on the first browser request. STARS Planner, CareerAxis, Library facilities and One Stop each get a private browser context with separate cookies and site storage. Outlook, the Student Intranet, InPlace and Library exam papers share the Microsoft sign-in. Library facilities and One Stop take only their own site's cookies from it. NTULearn opens temporary contexts for sign-in and video playback when needed.

After 15 minutes of inactivity, a service releases its context or closes its Microsoft pages. Chromium exits when the last service releases it. An unexpired One Stop draft or open Outlook editor keeps its session alive. Outlook also stays open if the sign-in is temporary, so you don't have to approve it again. Change the idle timeout with `ntu config set browser.idle_seconds 300` (60 to 86400 seconds).

Chromium runs headless by default. Set `browser.headless` to `false` to show it, including the pages of every service. Restart the server after changing settings.

To disable NTULearn's default browser discovery, run `ntu config set ntulearn.browser_cookies false`. Set an optional `NTULEARN_SESSION_COOKIE` in the process environment only. See the [NTULearn sign-in order](../services/ntulearn/index.md#sessions).
