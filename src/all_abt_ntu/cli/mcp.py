"""Start a configured MCP server without requiring the CLI interface."""

import sys

from .config import ConfigError, load_config, service_environment, tool_profile


def run_server(profile=None):
    try:
        current = load_config()
        selected = tool_profile(current, profile)
        from .tools.commands import (
            effective_disabled,
            name_unused_choices,
            unreviewed_tools,
            waiting_message,
        )
        from all_abt_ntu.server import main

        def disabled_tools(registered):
            names = [tool.name for tool in registered]
            name_unused_choices(selected, names)
            waiting = unreviewed_tools(selected, names)
            if waiting:
                print(waiting_message(current, selected, waiting), file=sys.stderr)
            return effective_disabled(selected, registered)

        with service_environment(current):
            main(selected.catalogue, select_disabled_tools=disabled_tools)
    except ConfigError as error:
        raise ValueError(str(error)) from None
