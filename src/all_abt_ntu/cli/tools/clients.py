"""Register the local MCP server with selected client applications."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile

from ..config import ConfigError

NAME = "all-abt-ntu-mcp"
# browser-cookie3 requires lz4, which lacks CPython 3.15 Windows wheels.
PERSONAL_PYTHON = ">=3.10,<3.15"
UVX_COMMAND = [
    "uvx",
    "--python",
    PERSONAL_PYTHON,
    "--from",
    "all-abt-ntu[mcp,personal]@latest",
    "ntu",
    "mcp",
]


def runs_from_uvx_cache() -> bool:
    prefix = Path(sys.prefix).resolve()
    return bool(
        re.fullmatch(r"archive-v[0-9]+", prefix.parent.name)
        and (prefix.parent.parent / "CACHEDIR.TAG").is_file()
    )


def mcp_launch_command() -> list[str]:
    """Use a persistent launcher for the Python environment running setup."""
    if runs_from_uvx_cache():
        # uvx runs from a cached environment that uv can remove at any time.
        return UVX_COMMAND.copy()

    name = "ntu.exe" if sys.platform == "win32" else "ntu"
    invoked = Path(sys.argv[0])
    # Retain tool-install symlinks so their destination can change on upgrade.
    if invoked.name.lower() in {"ntu", name} and invoked.parent != Path("."):
        launcher = invoked.with_name(name).absolute()
        if launcher.is_file():
            return [str(launcher), "mcp"]

    launcher = Path(sysconfig.get_path("scripts")) / name
    if launcher.is_file():
        return [str(launcher.absolute()), "mcp"]
    return UVX_COMMAND.copy()


def replace_file(path: Path, content: str) -> None:
    """Write beside the target and swap it in, keeping the existing permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            output.write(content)
        if path.exists():
            os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def configure_codex_forwarding() -> None:
    """Forward the active Linux desktop session instead of storing its address."""
    import tomlkit

    path = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    try:
        path = path.resolve(strict=True)
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        server = document["mcp_servers"][NAME]
        existing = server.get("env_vars", [])
        if not isinstance(existing, list):
            raise ValueError("Codex env_vars must be an array")
        variables = list(existing)
        for name in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
            if name not in variables:
                variables.append(name)
        server["env_vars"] = variables
        server.setdefault("startup_timeout_sec", 120)
        server.setdefault("tool_timeout_sec", 240)
        replace_file(path, tomlkit.dumps(document))
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ConfigError(
            f"Codex was registered, but D-Bus forwarding could not be configured: {error}. "
            "See the Codex setup guide to add env_vars manually."
        ) from error
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        print(
            "DBUS_SESSION_BUS_ADDRESS is not set; start Codex from your desktop session "
            "or follow the Linux keyring guide.",
            file=sys.stderr,
        )


def client_command(provider: str, *arguments: str) -> list[str] | str:
    """The command that runs a client, which npm installs as a batch file on Windows."""
    if sys.platform != "win32":
        return [provider, *arguments]
    command = [shutil.which(provider) or provider, *arguments]
    if not command[0].lower().endswith((".cmd", ".bat")):
        return command
    # Windows runs a batch file through cmd.exe, which would read the < and > of an
    # unquoted version range as redirections.
    return " ".join(f'"{part}"' for part in command)


def register_command(provider: str, launcher: list[str]) -> None:
    import questionary

    try:
        existing = subprocess.run(
            client_command(provider, "mcp", "get", NAME),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise ConfigError(f"Could not run {provider}: {error}") from error
    if existing.returncode == 0:
        if provider == "claude":
            print(
                f"{NAME} is already configured in Claude Code; left unchanged. To replace "
                f"it, run `claude mcp remove {NAME}` and set up again."
            )
            return
        if not questionary.confirm(
            f"Replace the existing {NAME} configuration in Codex?", default=False
        ).unsafe_ask():
            print("Existing Codex configuration left unchanged.")
            return
    scope = ["--scope", "user"] if provider == "claude" else []
    try:
        result = subprocess.run(
            client_command(provider, "mcp", "add", *scope, NAME, "--", *launcher),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise ConfigError(f"Could not run {provider}: {error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise ConfigError(f"Could not configure {provider}: {detail}")
    if provider == "codex" and sys.platform.startswith("linux"):
        configure_codex_forwarding()
    print(f"Configured {NAME} in {provider}.")


def register_opencode(launcher: list[str]) -> None:
    directory = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    )
    json_path = directory / "opencode.json"
    jsonc_path = directory / "opencode.jsonc"
    if json_path.exists() and jsonc_path.exists():
        raise ConfigError(
            "Both opencode.json and opencode.jsonc exist; configure the server manually "
            "to avoid conflicting settings. See the OpenCode setup guide."
        )
    path = jsonc_path if jsonc_path.exists() else json_path
    try:
        source = path.read_text(encoding="utf-8") if path.exists() else "{}"
        if path == jsonc_path:
            from json5.loader import loads

            data = loads(source)
        else:
            data = json.loads(source)
        if not isinstance(data, dict) or not isinstance(data.get("mcp", {}), dict):
            raise ValueError("expected an object with an MCP object")
        servers = data.setdefault("mcp", {})
        entry = {
            "type": "local",
            "command": launcher,
            "enabled": True,
            "timeout": 240000,
        }
        if NAME in servers:
            if servers[NAME] == entry:
                print(f"{NAME} is already configured in OpenCode.")
                return
            import questionary

            if not questionary.confirm(
                f"Replace the existing {NAME} configuration in OpenCode?", default=False
            ).unsafe_ask():
                print("Existing OpenCode configuration left unchanged.")
                return
        if path == jsonc_path:
            content = update_opencode_jsonc(source, entry)
        else:
            servers[NAME] = entry
            content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        replace_file(path, content)
    except (OSError, ValueError) as error:
        raise ConfigError(f"Could not configure OpenCode: {error}") from error
    print(f"Configured {NAME} in {path}.")


def update_opencode_jsonc(source: str, entry: dict) -> str:
    """Update the server entry without discarding unrelated JSONC comments."""
    from json5.dumper import ModelDumper, dumps
    from json5.loader import ModelLoader, loads
    from json5.model import JSONObject

    document = loads(source, loader=ModelLoader())
    root = document.value
    if not isinstance(root, JSONObject):
        raise ValueError("expected an object with an MCP object")

    def index_of(obj, name):
        matches = [
            i
            for i, key in enumerate(obj.keys)
            if getattr(key, "characters", getattr(key, "name", None)) == name
        ]
        if len(matches) > 1:
            raise ValueError(f"duplicate {name!r} keys")
        return matches[0] if matches else None

    index = index_of(root, "mcp")
    if index is None:
        node = loads('{"mcp":{}}', loader=ModelLoader()).value
        root.keys.extend(node.keys)
        root.values.extend(node.values)
        servers = node.values[0]
    else:
        servers = root.values[index]
    if not isinstance(servers, JSONObject):
        raise ValueError("expected an object with an MCP object")
    index = index_of(servers, NAME)
    node = loads(json.dumps({NAME: entry}), loader=ModelLoader()).value
    if index is None:
        servers.keys.extend(node.keys)
        servers.values.extend(node.values)
    else:
        value = node.values[0]
        value.wsc_before = servers.values[index].wsc_before
        value.wsc_after = servers.values[index].wsc_after
        servers.values[index] = value
    # json-five's ModelDumper implements the runtime protocol but not BaseDumper.
    return dumps(document, dumper=ModelDumper())  # type: ignore[arg-type]


def claude_desktop_config_path() -> Path | None:
    """Return the config file Claude Desktop reads on this platform."""
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json"
        )
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "Claude" / "claude_desktop_config.json"
    if sys.platform.startswith("linux"):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return base / "Claude" / "claude_desktop_config.json"
    return None


def register_claude_desktop(launcher: list[str]) -> None:
    path = claude_desktop_config_path()
    if path is None:
        raise ConfigError("Claude Desktop is not available on this platform.")
    command, *args = launcher
    if not Path(command).is_absolute():
        # Claude Desktop starts servers with a minimal PATH, so record where uvx is.
        resolved = shutil.which(command)
        if resolved is None:
            raise ConfigError(
                f"Could not find {command} for Claude Desktop; install it or "
                "configure the server manually. See the Claude Desktop setup guide."
            )
        command = str(Path(resolved).absolute())
    entry = {"command": command, "args": args}
    try:
        source = path.read_text(encoding="utf-8-sig") if path.exists() else "{}"
        data = json.loads(source)
        if not isinstance(data, dict) or not isinstance(
            data.get("mcpServers", {}), dict
        ):
            raise ValueError("expected an object with an mcpServers object")
        servers = data.setdefault("mcpServers", {})
        if NAME in servers:
            if servers[NAME] == entry:
                print(f"{NAME} is already configured in Claude Desktop.")
                return
            import questionary

            if not questionary.confirm(
                f"Replace the existing {NAME} configuration in Claude Desktop?",
                default=False,
            ).unsafe_ask():
                print("Existing Claude Desktop configuration left unchanged.")
                return
        servers[NAME] = entry
        replace_file(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except (OSError, ValueError) as error:
        raise ConfigError(f"Could not configure Claude Desktop: {error}") from error
    print(f"Configured {NAME} in {path}. Quit and reopen Claude Desktop to load it.")


def configure_clients(profile: str | None = None) -> None:
    """Register the server, which starts the default profile unless one is named."""
    import questionary

    choices = [
        questionary.Choice("Codex", value="codex"),
        questionary.Choice("Claude Code", value="claude"),
        questionary.Choice("OpenCode", value="opencode"),
    ]
    if claude_desktop_config_path() is not None:
        choices.append(questionary.Choice("Claude Desktop", value="claude-desktop"))
    providers = questionary.checkbox(
        "Which MCP clients should be configured?",
        instruction="(space to select, enter to continue; select none to skip)",
        choices=choices,
    ).unsafe_ask()
    if providers is None:
        raise ConfigError("Client configuration cancelled; tool choices were saved.")
    if not providers:
        return
    launcher = mcp_launch_command()
    if profile is not None:
        launcher = [*launcher, "--profile", profile]
    failures = []
    for provider in providers:
        try:
            if provider == "opencode":
                register_opencode(launcher)
            elif provider == "claude-desktop":
                register_claude_desktop(launcher)
            else:
                register_command(provider, launcher)
        except ConfigError as error:
            failures.append(str(error))
    if failures:
        raise ConfigError("\n".join(failures))
