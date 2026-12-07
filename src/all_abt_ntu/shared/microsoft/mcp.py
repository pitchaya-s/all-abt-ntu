"""Personal MCP tools for the shared Microsoft browser profile."""

from __future__ import annotations

from all_abt_ntu.mcp_adapters.tools import ToolPolicy, ToolRegistrar

from .login import MicrosoftAuthStatus

INSTRUCTIONS = (
    "Microsoft sign-in uses a shared machine-local browser profile. "
    "Call microsoft_auth_start only when the user asks to sign in. "
    "If it returns approval_required, give the user its prompt, including approval_number "
    "when present, so they can approve in Microsoft Authenticator on their phone. "
    "Then call microsoft_auth_status, which waits briefly for the result. "
    "If it returns signing_in, call microsoft_auth_status for the prompt. "
    "Other verification methods cannot be completed here; report the method and error. "
    "Never ask for a password or verification code, and keep them out of chat and MCP arguments. "
)
# How long a status call waits for a sign-in that is still in progress.
_STATUS_WAIT = 20.0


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
        """Start Microsoft sign-in. An Authenticator approval is returned as a prompt and number for the user."""
        return await session.start_login(remember=remember)

    @registrar.tool(
        name="microsoft_auth_status",
        annotations=ToolPolicy(
            read_only_hint=True,
            idempotent_hint=True,
            open_world_hint=True,
        ),
    )
    async def status() -> MicrosoftAuthStatus:
        """Report the Microsoft sign-in state and any approval prompt, waiting briefly while sign-in is in progress."""
        await session.wait_for_progress(_STATUS_WAIT)
        return await session.auth_status()

    @registrar.tool(
        name="microsoft_auth_logout",
        annotations=ToolPolicy(
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    async def logout() -> MicrosoftAuthStatus:
        """Close the local session and remove this account's saved Microsoft profile."""
        return await session.forget_microsoft_login()
