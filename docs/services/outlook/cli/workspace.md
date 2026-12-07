# Outlook workspace CLI commands

[Service overview](../index.md) · [All CLI commands](index.md) · [MCP reference](../mcp/workspace.md)

| Command | What it does |
| --- | --- |
| [`ntu outlook workspace`](#cmd-outlook-workspace) | Inspect the active page or open `mail`, `calendar`, `people`, `tasks`, or `settings` |
| [`ntu outlook interact`](#cmd-outlook-interact) | Confirm and run an action on a named Outlook control |
| [`ntu outlook shell`](#cmd-outlook-shell) | Keep the browser and its current page open across commands |

Use `ntu outlook shell` to keep the Outlook page open across a workflow. At the `outlook>` prompt, enter commands such as `workspace mail` and `interact action.json`. Enter `exit` when finished. The action file holds one JSON action object using the same fields as the MCP tool's `action` argument. [Workspace action fields](../mcp/workspace.md)

Use `workspace --controls-limit` to request a smaller set of controls and `--controls-offset` with the returned `next_controls_offset` to continue. Run `workspace` again after navigating or expanding a panel.

## Run an action in the shell

Start `ntu outlook shell`, then enter `workspace mail --json`. Find the search control in the returned `controls`. Save a file named `action.json` with the current role and name. [Action fields](../mcp/types.md#mcp-type-outlookaction)

```json
{
  "kind": "click",
  "role": "combobox",
  "name": "Search for email, meetings, files and more."
}
```

In the same shell, run `interact action.json --json` and confirm the click. Inspect the returned controls to choose the next action. If the name differs in your account, use the name from the current workspace result.

## Command details

<a id="cmd-outlook-workspace"></a>
### `ntu outlook workspace`

Open the chosen area or inspect the current page. Use the same Outlook shell and keep the current view open when continuing through a page of controls.

#### Usage

```sh
ntu outlook workspace calendar --controls-limit 25 --json
```

#### Arguments and options

- `AREA` — Outlook area to open. Omit to inspect the current page. Choose from `"mail"`, `"calendar"`, `"people"`, `"tasks"`, `"settings"`.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.
- `--controls-offset` — Zero-based position of the first control to return. Use the previous `next_controls_offset` to continue in the same view. Minimum 0. Default `0`.
- `--controls-limit` — Maximum controls to return in this page. Range 1 through 300. Default `300`.

#### Result

The result gives `area`, `text`, `controls`, `controls_offset`, and `next_controls_offset`.

[Related MCP fields](../mcp/workspace.md#outlook_workspace)

<a id="cmd-outlook-interact"></a>
### `ntu outlook interact`

Run one action against a named control on the current Outlook page after reviewing it in `workspace`. Within `ntu outlook shell`, enter `interact ./action.json --json` to operate on the page opened in that shell.

Confirm the action in an interactive terminal.

#### Usage

```sh
ntu outlook interact ./action.json --json
```

#### Arguments and options

- `ACTION_FILE` — **Required.** Readable UTF-8 JSON file containing one `OutlookAction` object.
- `--json`, `-j` — Write structured JSON to stdout. Prompts and diagnostics use stderr.

#### Result

The result gives the workspace after the action and `file_saved` for a download. An `upload` action reads only a regular file placed directly inside the [Outlook upload directory](../../../mcp/configuration.md#local-files).

[Related MCP fields](../mcp/workspace.md#outlook_workspace_action)

<a id="cmd-outlook-shell"></a>
### `ntu outlook shell`

Keep the signed-in browser and the current page across Outlook commands. At the `outlook>` prompt, enter commands without the `ntu outlook` prefix. Enter `exit` when finished.

#### Usage

```sh
ntu outlook shell
```

#### Arguments and options

Run the shell without arguments.

#### Result

The shell shows the result of each command you run and closes the browser it owns when you leave.
