"""Upgrade the installed package before reviewing the tools a release adds."""

from pathlib import Path
import shutil
import subprocess
import sys

from .config import ConfigError
from .tools.clients import mcp_launch_command, runs_from_uvx_cache

PACKAGE = "all-abt-ntu"


def upgrade() -> bool:
    """Upgrade a `uv tool install` copy; True means newer code is installed."""
    if runs_from_uvx_cache():
        print(
            f"Running through uvx, which uses the newest release when started with {PACKAGE}[...]@latest."
        )
        return False
    if not (Path(sys.prefix).resolve() / "uv-receipt.toml").is_file():
        print(
            "This copy was not installed with `uv tool install`, so it is not upgraded here. "
            "Upgrade it with the tool that installed it, then run `ntu update` again."
        )
        return False
    uv = shutil.which("uv")
    if uv is None:
        raise ConfigError(
            f"uv was not found. Run `uv tool upgrade {PACKAGE}`, then `ntu update --no-upgrade`."
        )
    if subprocess.run([uv, "tool", "upgrade", PACKAGE], check=False).returncode:
        raise ConfigError(
            f"uv could not upgrade {PACKAGE}; see its message above. Tool settings were not changed."
        )
    return True


def review_with_installed_version() -> int:
    """Run the review in a new process, which loads the upgraded code."""
    launcher = mcp_launch_command()[0]
    return subprocess.run([launcher, "update", "--no-upgrade"], check=False).returncode
