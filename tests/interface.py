"""Record the names that people's settings, scripts and MCP clients depend on.

Each line of interface.txt is an entry and its parts: a command and its options, a tool
and its parameters, or a setting and its limits. A part starting with "!" is required.
The names of result fields are left out, because they follow the pages of each NTU
service. docs/config.schema.json describes the configuration file to editors.
Run `uv run python -m tests.interface` to write both after an addition.
"""

import json
from pathlib import Path

RECORD = Path(__file__).with_name("interface.txt")
SCHEMA = Path(__file__).parents[1] / "docs" / "config.schema.json"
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
    from all_abt_ntu.cli.config import (
        ACCESS,
        BUILT_IN_PROFILES,
        CONFIG_VERSION,
        config_path,
    )
    from all_abt_ntu.cli.tools.clients import NAME, UVX_COMMAND
    from all_abt_ntu.cli.tools.commands import registered_tools
    from all_abt_ntu.shared.credentials import ACCOUNT, SERVICE
    from all_abt_ntu.shared.settings import (
        FORMER_SETTINGS,
        FORMER_VARIABLES,
        SETTINGS,
    )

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
    for former, current in FORMER_SETTINGS.items():
        interface[f"former setting {'.'.join(former)}"] = {".".join(current)}
    for variable, current in FORMER_VARIABLES.items():
        interface[f"former variable {variable}"] = {current}
    path = config_path()
    interface["saved settings"] = {
        f"{path.parent.name}/{path.name}",
        f"version={CONFIG_VERSION}",
    }
    interface["profile access"] = set(ACCESS)
    interface["built-in profiles"] = {
        f"{name}={access}" for name, access in BUILT_IN_PROFILES.items()
    }
    interface["saved credentials"] = {f"{SERVICE}/{ACCOUNT}"}
    # Setup writes both of these into the configuration of each MCP client.
    interface["client entry"] = {NAME, "_".join(UVX_COMMAND)}
    return interface


def config_schema() -> dict:
    """Describe the configuration file for the completion and checks of an editor."""
    from all_abt_ntu.cli.config import (
        ACCESS,
        CONFIG_VERSION,
        SCHEMA_URL,
        expected_value,
    )
    from all_abt_ntu.cli.tools.commands import tool_families, tool_names
    from all_abt_ntu.shared.settings import SETTINGS

    def table(properties, description, **options):
        return {
            "description": description,
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
            **options,
        }

    def setting(group, name):
        variable, kind, minimum, maximum = SETTINGS[group][name]
        types = {bool: "boolean", int: "integer", float: "number", str: "string"}
        expected = expected_value(group, name)
        value = {
            "description": f"{expected[0].upper()}{expected[1:]}. The environment "
            f"variable {variable} takes precedence.",
            "type": types[kind],
        }
        limits = {"minimum": minimum, "maximum": maximum}
        return value | {key: at for key, at in limits.items() if at is not None}

    names = tool_names("personal")
    families = tool_families(names)
    choosable = sorted({*families, *set().union(*families.values())})
    profile = table(
        {
            "access": {
                "description": "public: public tools only. read: public and personal "
                "tools that only read. full: every tool.",
                "enum": list(ACCESS),
            },
            "tools": table(
                {name: {"$ref": "#/definitions/choice"} for name in choosable},
                "Tool and family names. The choice for a tool goes before the one for "
                "its family. A tool without either is on, unless a later release added "
                "it and you have not reviewed it.",
            ),
        },
        "What one MCP server may offer.",
        required=["access"],
    )
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "$id": SCHEMA_URL,
        "title": "All About NTU configuration",
        "definitions": {"choice": {"enum": ["on", "off"]}},
        **table(
            {
                "$schema": {"type": "string"},
                "version": {
                    "description": "The layout of this file.",
                    "const": CONFIG_VERSION,
                },
                "default_profile": {
                    "description": "The profile that `ntu mcp` starts without --profile.",
                    "type": "string",
                },
                "profiles": {
                    "description": "MCP profiles by name. `ntu mcp --profile NAME` "
                    "starts one.",
                    "type": "object",
                    "additionalProperties": profile,
                },
                "settings": table(
                    {
                        group: table(
                            {name: setting(group, name) for name in settings},
                            f"Settings of {group}.",
                        )
                        for group, settings in SETTINGS.items()
                    },
                    "Service settings, shared by the CLI and the local MCP server.",
                ),
                "environment": {
                    "description": "Other environment variables. Keep credentials out.",
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                },
            },
            "Settings of the ntu command and its local MCP server.",
        ),
    }


def render_schema() -> str:
    return json.dumps(config_schema(), indent=2) + "\n"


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
    SCHEMA.write_text(render_schema(), encoding="utf-8")
    print(f"Recorded {len(interface)} entries in {RECORD}, and wrote {SCHEMA}.")
