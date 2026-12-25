"""Helpers for opt-in MCP checks against real services."""

import os
import sys
from pathlib import Path

from mcp.client.stdio import StdioServerParameters

from tests import SAVED_STATE


def personal_environment():
    """What a personal server needs, including any state directory set for the probe."""
    names = (
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR",
        "PLAYWRIGHT_BROWSERS_PATH",
        "NTU_PERSONAL_CACHE_TTL_SECONDS",
    )
    # The SDK does not pass XDG_STATE_HOME on, so a probe pointed at a copy of the
    # Microsoft profile would open the real one.
    values = {name: os.environ.get(name) for name in names} | SAVED_STATE
    return {name: value for name, value in values.items() if value is not None}


def local_stdio(profile="public"):
    """Use the project interpreter and an explicit profile for live requests."""
    return StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "import sys; from all_abt_ntu.server import main; main(sys.argv[1])",
            profile,
        ],
        env=personal_environment() if profile == "personal" else {},
        cwd=str(Path(__file__).resolve().parents[1]),
    )


def failure_kind(result):
    # Tool errors can contain upstream text. Classify them without emitting it.
    message = " ".join(getattr(item, "text", "") for item in result.content).lower()
    if any(word in message for word in ("mfa", "captcha", "interactive")):
        return "interactive authentication or upstream challenge"
    if any(
        word in message
        for word in ("login", "sign in", "keyring", "credentials", "sso")
    ):
        return "authentication or session failure"
    if any(word in message for word in ("timed out", "connection", "http ")):
        return "upstream or network failure"
    return "tool failure"
