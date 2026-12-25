"""Start a configured MCP server without requiring the CLI interface."""

import sys

from .config import ConfigError, load_config, service_environment


def run_server(profile=None):
    try:
        current = load_config()
        from .tools.commands import (
            effective_disabled,
            unreviewed_tools,
            waiting_message,
        )
        from all_abt_ntu.server import main

        selected = profile or current["profile"]

        def disabled_tools(registered):
            waiting = unreviewed_tools(
                current, selected, [tool.name for tool in registered]
            )
            if waiting:
                print(waiting_message(current, selected, waiting), file=sys.stderr)
            return effective_disabled(current, selected, registered)

        with service_environment(current):
            main(selected, select_disabled_tools=disabled_tools)
    except ConfigError as error:
        raise ValueError(str(error)) from None
