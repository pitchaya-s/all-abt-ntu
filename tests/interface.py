"""Record the names that people's settings, scripts and MCP clients depend on.

Each line of interface.txt is an entry and its parts: a command and its options, a tool
and its parameters, or a setting and its limits. A part starting with "!" is required.
Run `uv run python -m tests.interface` to record an addition. The names of result fields
are left out, because they follow the pages of each NTU service.
"""

from pathlib import Path

RECORD = Path(__file__).with_name("interface.txt")
Interface = dict[str, set[str]]


def _commands(command, path):
    parts = set()
    position = 0
    for parameter in command.params:
        if parameter.param_type_name == "argument":
            position += 1
            names = [f"<{position}{'...' if parameter.nargs == -1 else ''}>"]
        else:
            names = [*parameter.opts, *parameter.secondary_opts]
        parts.update(names)
        if parameter.required:
            parts.add("!" + names[0])
    yield path, parts
    for name, child in getattr(command, "commands", {}).items():
        yield from _commands(child, f"{path} {name}")


def _tool(schema) -> set[str]:
    parts = {"!" + name for name in schema.get("required", ())}
    definitions = schema.get("$defs", {})

    def add(name, value):
        if "$ref" in value:
            value = definitions[value["$ref"].rsplit("/", 1)[-1]]
        for option in value.get("anyOf", ()):
            add(name, option)
        kinds = value.get("type", ())
        for kind in [kinds] if isinstance(kinds, str) else kinds:
            parts.add(f"{name}:{kind}")
        for choice in value.get("enum", [value["const"]] if "const" in value else ()):
            parts.add(f"{name}={choice}".replace(" ", "_"))

    for name, value in schema.get("properties", {}).items():
        parts.add(name)
        add(name, value)
    return parts


def current_interface() -> Interface:
    from typer.main import get_command

    from all_abt_ntu.cli.cli import create_app
    from all_abt_ntu.cli.config import CONFIG_VERSION, config_path
    from all_abt_ntu.cli.tools.clients import NAME, UVX_COMMAND
    from all_abt_ntu.cli.tools.commands import registered_tools
    from all_abt_ntu.shared.credentials import ACCOUNT, SERVICE
    from all_abt_ntu.shared.settings import SETTINGS

    interface = dict(_commands(get_command(create_app()), "ntu"))
    for profile in ("public", "personal"):
        for tool in registered_tools(profile):
            interface[f"{profile} tool {tool.name}"] = _tool(tool.input_schema)
    for section, settings in SETTINGS.items():
        for name, (variable, kind, minimum, maximum) in settings.items():
            interface[f"setting {section}.{name}"] = {
                variable,
                kind.__name__,
                *([] if minimum is None else [f"min={minimum}"]),
                *([] if maximum is None else [f"max={maximum}"]),
            }
    path = config_path()
    interface["saved settings"] = {
        f"{path.parent.name}/{path.name}",
        f"version={CONFIG_VERSION}",
    }
    interface["saved credentials"] = {f"{SERVICE}/{ACCOUNT}"}
    # Setup writes both of these into the configuration of each MCP client.
    interface["client entry"] = {NAME, "_".join(UVX_COMMAND)}
    return interface


def breaking_changes(before: Interface, after: Interface) -> list[str]:
    """What in `after` stops something that worked with `before`."""
    changes = []
    for entry, parts in before.items():
        if entry not in after:
            changes.append(f"{entry} was removed")
            continue
        changes += [
            f"{entry}: {part} was removed or changed"
            for part in sorted(parts - after[entry])
            if not part.startswith("!")
        ]
        changes += [
            f"{entry}: {part[1:]} became required"
            for part in sorted(after[entry] - parts)
            if part.startswith("!")
        ]
    return changes


def render(interface: Interface) -> str:
    return "".join(
        f"{entry} |{''.join(f' {part}' for part in sorted(parts))}\n"
        for entry, parts in sorted(interface.items())
    )


def recorded_interface() -> Interface:
    entries = (
        line.split(" |", 1) for line in RECORD.read_text(encoding="utf-8").splitlines()
    )
    return {entry: set(parts.split()) for entry, parts in entries}


if __name__ == "__main__":
    interface = current_interface()
    if RECORD.exists():
        for change in breaking_changes(recorded_interface(), interface):
            print("Breaking:", change)
    RECORD.write_text(render(interface), encoding="utf-8")
    print(f"Recorded {len(interface)} entries in {RECORD}.")
