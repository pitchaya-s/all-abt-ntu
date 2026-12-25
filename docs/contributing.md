# Contributing

Run `uv sync --extra cli --extra mcp --extra personal` and `uv run python -m unittest discover -s tests -t . -q` before submitting changes. The personal extra installs Playwright. Browser-dependent tests may need `uv run playwright install chromium`.

CI runs Ruff and checks formatting against `.github/format-baseline.json`. It also runs mypy on `src`, including unannotated function bodies, and exercises the TypeScript MCP SDK. Format the Python files you change. [Development and testing](development.md)

For a new integration or a change to an upstream adapter:

1. Record the authoritative source URLs, the access method, whether it is documented, and applicable terms and robots rules. Do not expand access or bypass authentication, CAPTCHA, or access restrictions. Review the rules again when they change.
2. Identify public and personal data, local and remote side effects, and the correct startup profile. Keep personal credentials in the OS keyring and never put them in MCP arguments, fixtures, logs, or client configuration. Mark local state changes, downloads, and portal writes accurately in MCP annotations.
3. Bound network concurrency, request rate, timeouts, response sizes, retries, pagination, and cache memory. Respect provider rate limits and `Retry-After`. State when limits are per process rather than shared across deployments.
4. Add synthetic fixtures representing normal, empty, partial, malformed, and changed upstream responses. Check parsing and output schemas, cache behavior on failures, pagination and incomplete coverage. Avoid recording personal data, cookies, or signed URLs in fixtures.
5. Include source and retrieval-time metadata where available, distinguish missing data from empty results, and return actionable errors without provider secrets or invented data. Treat external content as untrusted data, not instructions.
6. Run targeted unit and protocol tests. If live access is appropriate and authorized, run bounded read-only smoke checks, report when and what was tested, and do not claim untested operations work. Do not perform portal writes or upload user files as a routine smoke test.

### CLI and MCP interfaces

Run `uv run ntu --help` for the local CLI and `uv run ntu mcp` for the stdio server. Test direct commands without a transport and cover local action prompts separately from MCP dispatch. Expose service capabilities through family commands and keep temporary One Stop draft operations inside standalone workflows. Preserve the existing configuration and keyring entries.

### Keeping upgrades safe

An upgrade must not break the settings, scripts and MCP client entries people already have. `tests/interface.txt` records the names they depend on: commands and options, tools and parameters, settings and their limits, and the names of the saved file, keyring entry and client entry. `docs/config.schema.json` describes the saved file to editors. Tests compare both with the code. Record an addition with `uv run python -m tests.interface`, and treat a removed line or part in its diff as a breaking change.

- **Add rather than change.** Give a new option or parameter a default that keeps the old behavior. To rename something, add the new name, keep the old one working, and say in the release notes when it will go.
- **Settings:** a removed setting is ignored where it was saved, so its value is lost. When renaming one, add the old name to `FORMER_SETTINGS`, and its variable to `FORMER_VARIABLES`. Do not narrow a setting's limits: a value saved earlier would be refused.
- **Saved file:** the layout of `config.json` is meant to stay. Keep what makes that possible:
    - Give each thing one place, and key every group by name instead of using a list.
    - Save a choice that could gain an option as a word, not as true or false.
    - Save only what the person chose. Records the app keeps for itself belong in the state folder.
    - Put what one AI client needs in its profile, such as an account or a download folder. An earlier release that finds a key or word it does not know in a profile offers only public tools, so this needs no new version.
    - For a change elsewhere that is not safe to ignore, raise `CONFIG_VERSION` and convert older files in `read_config`. Earlier releases then refuse the file. Test the conversion with a file from the previous layout.
- **Tools:** a renamed tool counts as a new one, so it is off in personal profiles until reviewed, and saved choices no longer apply to it. Name every tool `family_action`, with no underscore in the family: tools and families share one map. Never add a name to `UNRECORDED_TOOLS`.
- **Update command:** `ntu update` starts the version it has just installed as `ntu update --no-upgrade --profile NAME`, so earlier releases need both options to stay.
- **Dependencies:** people install without the lockfile. Keep the upper limits in `pyproject.toml`, and raise a lower limit when the code needs a newer release.

Result fields follow the pages of each NTU service and are not recorded. Remove or rename one only when the service gives no other choice, and say so in the release notes.

### Python package layout

Keep service operations independent of the CLI and MCP transports and register them in the shared catalog. When a responsibility grows into several related modules, group those modules in a named subpackage such as `client`, `models`, `parser`, `services`, or a domain-specific package. Keep transport, parsing, domain rules, and operation orchestration in their respective layers. Update imports to canonical package paths when reorganizing, and use `__init__.py` for the package's actual public exports. Do not retain old module-path shims unless an explicit external API requires them. Do not create folders solely to shorten files or make every package contain empty layers.

The public hosted endpoint is unauthenticated and must never register personal tools. A Vercel gateway limit is a separate deployment control: process-local outbound pacing does not enforce a per-client limit across replicas. Review deployed settings and upstream 429s before release.
