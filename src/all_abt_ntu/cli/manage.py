"""MCP, authentication, and configuration commands."""

import asyncio
import sys
import warnings
from getpass import GetPassWarning, getpass
from importlib.util import find_spec
from typing import Annotated
import typer

from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.credentials import (
    CredentialError,
    credential_status,
    delete_credentials,
    read_credentials,
    require_keyring,
    save_credentials,
)
from all_abt_ntu.shared.modules import run_module
from all_abt_ntu.shared.microsoft.profile import (
    MicrosoftProfileError,
    forget_saved_profiles,
)
from .common import fail
from .config import (
    SETTINGS,
    ConfigError,
    load_config,
    read_config,
    save_config,
    service_environment,
    setting_entry,
    setting_errors,
    visible_settings,
)
from .helpers import Profile
from .output import render

mcp = typer.Typer(invoke_without_command=True, help="Run and configure the MCP server.")
auth = typer.Typer(
    no_args_is_help=True, help="Manage saved credentials and check service sign-in."
)
microsoft_auth = typer.Typer(
    no_args_is_help=True, help="Manage the shared Microsoft browser sign-in."
)
auth.add_typer(microsoft_auth, name="microsoft")
config_app = typer.Typer(
    no_args_is_help=True, help="Manage settings shared by the CLI and MCP."
)
tools_app = typer.Typer(no_args_is_help=True, help="Manage MCP tools.")
cli_setup = typer.Typer(no_args_is_help=True, help="Set up the CLI.")
mcp.add_typer(tools_app, name="tools")


@cli_setup.command("setup")
def setup_cli(ctx: typer.Context):
    """Optionally save credentials and install Chromium for personal services."""
    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        fail(ConfigError("CLI setup requires an interactive terminal."))

    import questionary

    try:
        ctx.with_resource(service_environment())
        # Both steps below belong to the personal extra.
        require_keyring()
        status = credential_status()
        if status["credential_error"]:
            print(
                f"Could not check saved NTU credentials: {status['credential_error']}",
                file=sys.stderr,
            )
        configured = status["credentials_configured"]
        save = questionary.confirm(
            "Replace the NTU credentials saved in your OS keyring?"
            if configured
            else "Save NTU account credentials in your OS keyring?",
            default=configured is False and not status["credential_error"],
        ).unsafe_ask()
        if save is None:
            raise ConfigError("CLI setup cancelled.")
        if save:
            save_auth()
        if chromium_installed():
            print("Playwright Chromium is already installed.")
            print("CLI setup complete.")
            return
        install = questionary.confirm(
            "Install Playwright Chromium for browser-based personal services?",
            default=False,
        ).unsafe_ask()
        if install is None:
            raise ConfigError("CLI setup cancelled.")
        if install:
            if find_spec("playwright") is None:
                raise ConfigError(
                    "Chromium installation requires the personal extra. "
                    "Install 'all-abt-ntu[cli,personal]' and rerun ntu cli setup."
                )
            result = run_module("playwright", "install", "chromium", check=False)
            if result.returncode or not chromium_installed():
                raise ConfigError(
                    "Chromium installation failed; rerun ntu cli setup to retry."
                )
            print("Playwright Chromium is ready.")
        print("CLI setup complete.")
    except KeyboardInterrupt:
        fail(ConfigError("CLI setup cancelled."))
    except (ConfigError, CredentialError, OSError) as error:
        fail(error)


@mcp.callback()
def mcp_main(
    ctx: typer.Context,
    profile: Profile = typer.Option(None, help="Server profile: public or personal."),
):
    if profile not in (None, "public", "personal"):
        raise typer.BadParameter("Choose public or personal.")
    try:
        ctx.with_resource(service_environment(load_config()))
    except ConfigError as error:
        fail(error)
    ctx.obj = profile
    if ctx.invoked_subcommand is None:
        from .mcp import run_server

        try:
            run_server(profile)
        except (ConfigError, ValueError, RuntimeError) as error:
            fail(error)


@mcp.command()
def setup(ctx: typer.Context):
    """Choose an MCP profile, tools, and client applications interactively."""
    from .tools.commands import setup as setup_tools
    from .tools.clients import configure_clients

    try:
        assert ctx.parent is not None
        if setup_tools(ctx.parent.obj):
            save_auth()
        configure_clients()
    except (ConfigError, RuntimeError) as error:
        fail(error)


def update(
    profile: Profile = typer.Option(
        None, help="Review tools for this profile instead of the configured one."
    ),
    no_upgrade: bool = typer.Option(
        False, "--no-upgrade", help="Review new tools without upgrading the package."
    ),
):
    """Upgrade all-abt-ntu, then choose which newly added MCP tools to enable."""
    from .update import review_with_installed_version, upgrade

    try:
        upgraded = not no_upgrade and upgrade()
        exit_code = review_with_installed_version(profile) if upgraded else None
    except (ConfigError, RuntimeError) as error:
        fail(error)
    if exit_code is not None:
        raise typer.Exit(exit_code)
    if find_spec("playwright") is not None and not chromium_installed():
        # Each Playwright version needs its own build, which an upgrade does not bring.
        print(
            "Browser-based personal services need the Chromium build for this version. "
            "Run `ntu cli setup` to install it."
        )
    if find_spec("mcp") is None:
        print("MCP support is not installed, so there are no MCP tools to review.")
        return
    try:
        from .tools.commands import review_new_tools

        review_new_tools(profile)
    except (ConfigError, RuntimeError) as error:
        fail(error)


@tools_app.command("list")
def list_tools(
    ctx: typer.Context,
    all_tools: bool = typer.Option(
        False, "--all", help="Show individual tools instead of families."
    ),
):
    """List enabled and disabled tools for the active MCP profile."""
    from .tools.commands import tools_command

    try:
        assert ctx.parent is not None and ctx.parent.parent is not None
        tools_command("list", [], ctx.parent.parent.obj, all_tools=all_tools)
    except (ConfigError, RuntimeError) as error:
        fail(error)


def change_tools(ctx, action, names):
    from .tools.commands import tools_command

    try:
        assert ctx.parent is not None and ctx.parent.parent is not None
        tools_command(action, names, ctx.parent.parent.obj)
    except (ConfigError, RuntimeError) as error:
        fail(error)


@tools_app.command("enable")
def enable_tools(
    ctx: typer.Context,
    names: list[str] = typer.Argument(
        ..., help="Tool family names or individual MCP tool names."
    ),
):
    """Enable MCP tool families or individual tools."""
    change_tools(ctx, "enable", names)


@tools_app.command("disable")
def disable_tools(
    ctx: typer.Context,
    names: list[str] = typer.Argument(
        ..., help="Tool family names or individual MCP tool names."
    ),
):
    """Disable MCP tool families or individual tools."""
    change_tools(ctx, "disable", names)


@auth.command("save")
def save_auth():
    """Save or replace your NTU account credentials in the native OS keyring."""
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise CredentialError(
                "Credential setup requires an interactive terminal; piped input is refused."
            )
        # Checked first, so nobody types a password that cannot be saved.
        require_keyring()
        username = input("NTU network username or email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("NTU password: ")
        save_credentials(username, password)
        print("Credentials saved in the OS keyring.")
        # The new account cannot use a profile saved for the previous one.
        try:
            if forget_saved_profiles():
                print("Removed the Microsoft sign-in saved for the previous account.")
        except MicrosoftProfileError as error:
            print(
                f"The previous account's Microsoft sign-in was not removed: {error} "
                "Run `ntu auth microsoft logout` to retry.",
                file=sys.stderr,
            )
    except GetPassWarning:
        fail(CredentialError("Cannot hide password input; no credentials were saved."))
    except (CredentialError, EOFError, KeyboardInterrupt) as error:
        fail(error)


@auth.command("status")
def auth_status(
    json_output: Annotated[
        bool, typer.Option("--json", "-j", help="Write JSON to stdout.")
    ] = False,
):
    """Check the local keyring without signing in to an NTU service."""
    try:
        status = credential_status()
        if json_output:
            render(status, json_output=True)
            if status["credential_error"]:
                raise typer.Exit(1)
            return
        if status["credential_error"]:
            raise CredentialError(status["credential_error"])
        print(
            "Credentials stored: "
            + ("yes" if status["credentials_configured"] else "no")
        )
    except CredentialError as error:
        fail(error)


@auth.command("login")
def auth_login(
    service: Annotated[str, typer.Argument(help="Service to check (outlook).")],
):
    """Try Microsoft sign-in with the saved NTU account and stop at verification."""
    if service != "outlook":
        raise typer.BadParameter("Choose outlook.")

    from all_abt_ntu.services.outlook.browser.session import verify_login
    from all_abt_ntu.shared.microsoft.login import MicrosoftLoginError

    try:
        with service_environment():
            asyncio.run(verify_login(read_credentials()))
    except (ConfigError, CredentialError, MicrosoftLoginError) as error:
        fail(error)
    typer.echo("Outlook sign-in verified.")


@auth.command("delete")
def auth_delete():
    """Confirm and delete the saved NTU account and its Microsoft sign-in."""
    if not sys.stdin.isatty() or not typer.confirm("Delete stored NTU credentials?"):
        fail(CredentialError("Credential deletion was not confirmed."))
    try:
        # First, so a failure keeps the credentials and the command can be retried.
        forgot = forget_saved_profiles()
    except MicrosoftProfileError as error:
        fail(MicrosoftProfileError(f"{error} The credentials were not deleted."))
    try:
        delete_credentials()
        print("Credentials deleted from the OS keyring.")
    except CredentialError as error:
        fail(error)
    if forgot:
        print("Saved Microsoft sign-in removed.")


@microsoft_auth.command("login")
def microsoft_login():
    """Sign in through Outlook and remember Microsoft sign-in for future services."""
    from .commands.outlook import sign_in_terminal
    from .execution import application_scope
    from .services import invoke

    with application_scope() as application:

        async def remember():
            return await sign_in_terminal(application.outlook_session, remember=True)

        invoke(remember, {}, False, show_result=False)
        typer.echo("Microsoft sign-in saved in the shared local browser profile.")


@microsoft_auth.command("status")
def microsoft_status(
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Report whether the account has a remembered Microsoft browser profile."""
    from .execution import application_scope
    from .services import invoke

    with application_scope() as application:
        invoke(application.outlook_session.auth_status, {}, json_output)


@microsoft_auth.command("logout")
def microsoft_logout():
    """Remove the saved Microsoft browser profile for the current account."""
    from .execution import application_scope
    from .services import invoke

    with application_scope() as application:
        invoke(
            application.outlook_session.forget_microsoft_login,
            {},
            False,
            side_effect=True,
            show_result=False,
        )
        typer.echo("Saved Microsoft browser profile removed.")


@config_app.command("list")
def config_list():
    """Show saved service settings as JSON."""
    try:
        current = read_config()
        settings = visible_settings(current["env"])
        tools = current.get("tools", {})
        if isinstance(tools, dict):
            settings["tools"] = {"write": tools.get("write", True)}
        render(settings, json_output=True)
    except ConfigError as error:
        fail(error)


@config_app.command("set")
def config_set(
    name: Annotated[
        str,
        typer.Argument(help="Setting name, such as ntulearn.headless or tools.write."),
    ],
    value: Annotated[
        str, typer.Argument(help="Value to save for this service setting.")
    ],
):
    """Set a service setting for the CLI and MCP."""
    try:
        current = read_config()
        if name == "tools.write":
            tools = current.setdefault("tools", {})
            if not isinstance(tools, dict) or value.lower() not in ("true", "false"):
                raise ConfigError(
                    "Use true or false for tools.write in the tools object."
                )
            tools["write"] = value.lower() == "true"
        else:
            section, separator, key = name.partition(".")
            if not separator or not section or not key:
                raise ConfigError("Use a setting name such as ntulearn.headless.")
            if "password" in key.lower() or "secret" in key.lower():
                raise ConfigError("Credentials cannot be stored in configuration.")
            _, rendered = setting_entry(section, key, value, parse=True)
            kind = SETTINGS[section][key][1] if section != "other" else str
            parsed = rendered == "true" if kind is bool else kind(rendered)
            current["env"].setdefault(section, {})[key] = parsed
            if error := setting_errors(current["env"]).get(name):
                raise ConfigError(error)
        path = save_config(current)
        print(f"Updated setting in {path}.")
    except ConfigError as error:
        fail(error)


@config_app.command("unset")
def config_unset(
    name: Annotated[
        str,
        typer.Argument(help="Setting name, such as ntulearn.headless or tools.write."),
    ],
):
    """Remove a saved service setting."""
    try:
        section, separator, key = name.partition(".")
        if not separator or not section or not key:
            raise ConfigError("Use a setting name such as ntulearn.headless.")
        current = read_config()
        if name == "tools.write":
            tools = current.get("tools", {})
            if not isinstance(tools, dict):
                raise ConfigError("Expected tools to be an object.")
            tools.pop("write", None)
        else:
            values = current["env"].get(section, {})
            values.pop(key, None)
            if not values:
                current["env"].pop(section, None)
        path = save_config(current)
        print(f"Updated setting in {path}.")
    except ConfigError as error:
        fail(error)
