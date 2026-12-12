"""Unified local command line for NTU services and the MCP server."""

import typer

from all_abt_ntu.shared.version import VERSION

from .commands import SERVICE_COMMANDS, register


def create_app(*, command: str | None = None):
    """Load a selected command group or build the full tree for discovery."""
    app = typer.Typer(
        invoke_without_command=True,
        help="NTU services, local configuration, and MCP server.",
        context_settings={"help_option_names": ["-h", "--help"]},
    )
    if command is not None and command in SERVICE_COMMANDS:
        register(app, (command,))
    else:
        from .manage import auth, cli_setup, config_app, mcp, update

        app.add_typer(mcp, name="mcp")
        app.add_typer(auth, name="auth")
        app.add_typer(cli_setup, name="cli")
        app.add_typer(config_app, name="config")
        app.command("update")(update)
        if command not in {"mcp", "auth", "cli", "config", "update"}:
            register(app)

    @app.callback()
    def root(
        ctx: typer.Context,
        version: bool = typer.Option(
            False, "--version", is_eager=True, help="Show the installed version."
        ),
    ):
        if version:
            typer.echo(VERSION)
            raise typer.Exit()
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())
            raise typer.Exit()

    return app


def main(*, command: str | None = None):
    create_app(command=command)()
