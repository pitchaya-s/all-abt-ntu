"""Personal MCP tools for the shared Microsoft browser profile."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mcp_adapters.tools import ToolPolicy, ToolRegistrar

from .login import MicrosoftAuthStatus

if TYPE_CHECKING:
    from services.outlook.models import OutlookAuthStatus


INSTRUCTIONS = (
    "Microsoft sign-in uses a shared machine-local browser profile. "
    "Call microsoft_auth_start only when the user asks to sign in. "
    "If it returns signing_in, check microsoft_auth_status for the result. "
    "When Microsoft requires verification, report the method if available and direct "
    "the user to ntu auth microsoft login in their terminal. "
    "Keep passwords, approval numbers, and verification codes out of chat and MCP arguments. "
)


def _report(status: OutlookAuthStatus) -> MicrosoftAuthStatus:
    return MicrosoftAuthStatus(
        state=status.state,
        method=status.method,
        error=status.error,
        remembered=status.remembered,
    )


def register_tools(registrar: ToolRegistrar) -> None:
    # Outlook provides the entry point to verify the shared browser sign-in.
    session = registrar.app.outlook_session

    @registrar.tool(
        name="microsoft_auth_start",
        annotations=ToolPolicy(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    async def start(remember: bool = False) -> MicrosoftAuthStatus:
        """Start Microsoft sign-in and report the verification method if required."""
        return _report(
            await session.start_login(remember=remember, allow_interaction=False)
        )

    @registrar.tool(
        name="microsoft_auth_status",
        annotations=ToolPolicy(
            read_only_hint=True,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def status() -> MicrosoftAuthStatus:
        """Report the local Microsoft sign-in state and whether a profile is saved."""
        return _report(await session.auth_status())

    @registrar.tool(
        name="microsoft_auth_logout",
        annotations=ToolPolicy(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
            confirmation="microsoft_auth_logout",
        ),
    )
    async def logout() -> MicrosoftAuthStatus:
        """Close the local session and remove this account's saved Microsoft profile."""
        return _report(await session.forget_microsoft_login())
