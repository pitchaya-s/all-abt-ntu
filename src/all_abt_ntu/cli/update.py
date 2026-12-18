"""Upgrade the installed package before reviewing the tools a release adds."""

from importlib import metadata
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from .config import ConfigError
from .tools.clients import PERSONAL_PYTHON, mcp_launch_command, runs_from_uvx_cache

PACKAGE = "all-abt-ntu"
RELEASES = f"https://pypi.org/pypi/{PACKAGE}/json"
# Receipt keys of a requirement that `uv tool upgrade` keeps on its own source.
_SOURCES = {
    "git": "Git",
    "url": "a URL",
    "path": "a local file",
    "directory": "a local directory",
    "editable": "a local directory",
}


def latest_release():
    """The newest release on PyPI, preferring final releases, or None if unknown."""
    import httpx
    from packaging.version import InvalidVersion, Version

    try:
        response = httpx.get(RELEASES, timeout=5, follow_redirects=True)
        response.raise_for_status()
        releases = response.json()["releases"]
        versions = []
        for text, files in releases.items():
            try:
                version = Version(text)
            except InvalidVersion:
                continue
            if any(not file.get("yanked") for file in files):
                versions.append(version)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return None
    final = [version for version in versions if not version.is_prerelease]
    return max(final or versions, default=None)


def installed_requirement(prefix: Path) -> dict:
    """How `uv tool install` recorded this package, or {} if the receipt is unreadable."""
    import tomlkit

    try:
        receipt = tomlkit.parse(
            (prefix / "uv-receipt.toml").read_text(encoding="utf-8")
        ).unwrap()
        return next(
            requirement
            for requirement in receipt["tool"]["requirements"]
            if requirement.get("name") == PACKAGE
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return {}


def kept_source(requirement: dict, latest) -> str | None:
    """Where the copy came from, when `uv tool upgrade` cannot reach `latest`."""
    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    for key, source in _SOURCES.items():
        if key in requirement:
            return source
    specifier = requirement.get("specifier")
    if specifier and latest is not None:
        try:
            if not SpecifierSet(specifier).contains(latest, prereleases=True):
                return f"the pinned version {specifier}"
        except InvalidSpecifier:
            return f"the version {specifier}"
    return None


def upgrade() -> bool:
    """Upgrade a `uv tool install` copy; True means newer code is installed."""
    from packaging.version import Version

    if runs_from_uvx_cache():
        print(
            f"Running through uvx, which uses the newest release when started with {PACKAGE}[...]@latest."
        )
        return False
    prefix = Path(sys.prefix).resolve()
    if not (prefix / "uv-receipt.toml").is_file():
        print(
            "This copy was not installed with `uv tool install`, so it is not upgraded here. "
            "Upgrade it with the tool that installed it, then run `ntu update` again."
        )
        return False
    installed = Version(metadata.version(PACKAGE))
    latest = latest_release()
    if latest is not None and installed >= latest:
        print(
            f"{PACKAGE} {installed} is up to date."
            if installed == latest
            else f"{PACKAGE} {installed} is newer than the latest release, {latest}."
        )
        return False
    requirement = installed_requirement(prefix)
    source = kept_source(requirement, latest)
    if source is not None:
        selected = requirement.get("extras", [])
        extras = ",".join(selected)
        command = shlex.join(
            [
                "uv",
                "tool",
                "install",
                "--force",
                *(["--python", PERSONAL_PYTHON] if "personal" in selected else []),
                f"{PACKAGE}{f'[{extras}]' if extras else ''}@latest",
            ]
        )
        if latest is None:
            print(
                f"Could not check PyPI for a new release. This copy was installed from {source}; "
                f"to install the latest release instead, run `{command}`."
            )
        else:
            print(
                f"Release {latest} is available; {installed} is installed. This copy was installed "
                f"from {source}, which `uv tool upgrade` keeps. To install the release, run `{command}`, "
                "then `ntu update`."
            )
        return False
    uv = shutil.which("uv")
    if uv is None:
        raise ConfigError(
            f"uv was not found. Run `uv tool upgrade {PACKAGE}`, then `ntu update --no-upgrade`."
        )
    if latest is not None:
        print(f"Upgrading {PACKAGE} {installed} to {latest}.", flush=True)
    if subprocess.run([uv, "tool", "upgrade", PACKAGE], check=False).returncode:
        raise ConfigError(
            f"uv could not upgrade {PACKAGE}; see its message above. Tool settings were not changed."
        )
    return True


def review_with_installed_version(profile: str | None = None) -> int:
    """Run the review in a new process, which loads the upgraded code."""
    launcher = mcp_launch_command()[0]
    command = [launcher, "update", "--no-upgrade"]
    if profile is not None:
        command.extend(["--profile", profile])
    try:
        return subprocess.run(command, check=False).returncode
    except OSError as error:
        raise ConfigError(
            "Could not start the updated CLI. Run `ntu update --no-upgrade` to review the tools."
        ) from error
