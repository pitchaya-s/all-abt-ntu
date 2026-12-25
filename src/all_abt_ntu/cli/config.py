"""The saved configuration: service settings, and the profiles that choose MCP tools."""

import json
import math
import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import re
import sys
import tempfile
from typing import NamedTuple

from all_abt_ntu.shared.paths import config_dir
from all_abt_ntu.shared.settings import (
    FORMER_SETTINGS,
    FORMER_VARIABLES,
    SETTINGS,
    resolved_settings,
    settings_scope,
)

# The layout of the file; one without a version has layout 1. Adding to a profile needs no
# new version, because a copy that does not know the addition offers only public tools.
# Raise this, and convert older files in read_config, only for a change elsewhere that is
# not safe to ignore: earlier releases then refuse the file.
CONFIG_VERSION = 1
SCHEMA_URL = "https://pitchaya-s.github.io/all-abt-ntu/config.schema.json"
UPGRADE_GUIDE = (
    "https://pitchaya-s.github.io/all-abt-ntu/mcp/configuration/#move-from-toolsjson"
)
_LAYOUT = (
    "$schema",
    "version",
    "default_profile",
    "profiles",
    "settings",
    "environment",
)

# What a profile may offer, strictest first.
ACCESS = ("public", "read", "full")
# The profiles that exist without being saved, and their access until they are.
BUILT_IN_PROFILES = {"public": "public", "personal": "full"}
_PROFILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_SECRET_NAME = re.compile(
    r"(?:^|_)(?:password|passwd|secret|token|cookies?|credentials?|api_key|private_key)(?:_|$)",
    re.IGNORECASE,
)
_CONFIG_LOCATION_VARS = {"XDG_CONFIG_HOME", "APPDATA", "HOME", "USERPROFILE"}
# Directory settings must be absolute so they do not depend on where a client starts the server.
_DIRECTORY_SETTINGS = {
    ("onestop", "upload_dir"),
    ("outlook", "upload_dir"),
    ("downloads", "dir"),
}


class ConfigError(Exception):
    pass


@lru_cache(maxsize=None)
def notice(message: str) -> None:
    """Tell the person once per process, away from JSON output and the MCP stream."""
    print(message, file=sys.stderr)


def config_path() -> Path:
    return config_dir() / "config.json"


def former_config_path() -> Path:
    """The file of releases up to 0.1.0-beta.8, which later ones leave alone."""
    return config_dir() / "tools.json"


# Service settings and environment variables


def secret_setting(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


def expected_value(group: str, name: str) -> str:
    _, kind, minimum, maximum = SETTINGS[group][name]
    if kind is bool:
        return "true or false"
    if kind is str:
        return "an absolute path" if (group, name) in _DIRECTORY_SETTINGS else "text"
    limits = f"at least {minimum}" if maximum is None else f"{minimum} to {maximum}"
    return f"a {'whole ' if kind is int else ''}number, {limits}"


def setting_entry(group: str, name: str, value, *, parse: bool = False):
    """The environment variable of a setting and its value there, once checked."""
    setting = SETTINGS.get(group, {}).get(name)
    if setting is None:
        raise ConfigError(f"Unknown setting {group}.{name}.")
    variable, kind, minimum, maximum = setting
    invalid = ConfigError(
        f"Invalid value for {group}.{name}. Use {expected_value(group, name)}."
    )
    if parse:
        try:
            if kind is bool:
                if value.lower() not in ("true", "false"):
                    raise ValueError
                value = value.lower() == "true"
            else:
                value = kind(value)
        except (ValueError, TypeError):
            raise invalid from None
    valid = type(value) is kind or (kind is float and type(value) is int)
    if valid and kind in (int, float):
        valid = (
            (minimum is None or value >= minimum)
            and (maximum is None or value <= maximum)
            and (kind is int or math.isfinite(value))
        )
    if valid and kind is str:
        valid = "\0" not in value
        if (group, name) in _DIRECTORY_SETTINGS and value:
            try:
                valid = valid and Path(value).expanduser().is_absolute()
            except RuntimeError:
                valid = False
    if not valid:
        raise invalid
    return variable, str(value).lower() if kind is bool else str(value)


def check_environment(name: str, value) -> None:
    if (
        not _ENV_NAME.fullmatch(name)
        or (name.upper() if os.name == "nt" else name) in _CONFIG_LOCATION_VARS
        or not isinstance(value, str)
        or "\0" in value
    ):
        raise ConfigError(
            "Invalid environment name or value; configuration-location variables must be set outside this file."
        )


def setting_errors(config: dict) -> dict[str, str]:
    """Describe the saved settings that cannot be used, by their dotted name.

    Settings this version does not have are not errors: another version saved them.
    """
    errors = {}
    for group, values in config["settings"].items():
        for name, value in values.items():
            if name in SETTINGS.get(group, {}):
                try:
                    setting_entry(group, name, value)
                except ConfigError as error:
                    errors[f"{group}.{name}"] = str(error)
    for name, value in config["environment"].items():
        try:
            check_environment(name, value)
        except ConfigError as error:
            errors[f"environment.{name}"] = str(error)
    return errors


def visible_config(config: dict) -> dict:
    """The file as `ntu config list` shows it, without values that may be secrets."""

    def visible(values: dict, known=()) -> dict:
        return {
            name: "[hidden]" if name not in known and secret_setting(name) else value
            for name, value in values.items()
        }

    return {
        "default_profile": config.get("default_profile", "public"),
        "profiles": config["profiles"],
        "settings": {
            group: visible(values, SETTINGS.get(group, {}))
            for group, values in config["settings"].items()
        },
        "environment": visible(config["environment"]),
    }


def configured_environment(config: dict) -> dict[str, str]:
    values = {
        name: value
        for name, value in config["environment"].items()
        if not secret_setting(name)
    }
    for group, settings in config["settings"].items():
        for name, value in settings.items():
            if name in SETTINGS.get(group, {}):
                variable, rendered = setting_entry(group, name, value)
                values[variable] = rendered
    return values


@contextmanager
def service_environment(config: dict | None = None):
    """Resolve once, forwarding environment-only settings to child processes."""
    if config is None:
        config = load_config()
    defaults = configured_environment(config)
    settings = resolved_settings(defaults)
    forwarded = {
        name: value
        for name, value in defaults.items()
        if name not in os.environ
        and (name not in settings or name == "PLAYWRIGHT_BROWSERS_PATH")
    }
    os.environ.update(forwarded)
    try:
        with settings_scope(settings):
            yield settings
    finally:
        for variable in forwarded:
            os.environ.pop(variable, None)


# Profiles


class ToolProfile(NamedTuple):
    """What an MCP server may offer: its access, and each choice for a tool or family."""

    name: str
    access: str
    tools: dict[str, str]

    @property
    def catalogue(self) -> str:
        return "public" if self.access == "public" else "personal"


def tool_profile(
    config: dict, name: str | None = None, *, create: bool = False
) -> ToolProfile:
    """The named profile, or the default one; `create` allows one that is not saved.

    Whatever this version does not understand counts as the strictest choice.
    """
    path = config_path()
    if name is None:
        name = config.get("default_profile", "public")
        if not isinstance(name, str):
            raise ConfigError(f"Invalid default_profile in {path}.")
    if name not in config["profiles"]:
        if create:
            check_profile_name(name)
        elif name not in BUILT_IN_PROFILES:
            raise missing_profile(name)
        elif name != "public" and former_config_path().exists():
            # Its tools were chosen, and starting with the defaults would turn all on.
            raise ConfigError(
                f"The tool choices in {former_config_path()} are no longer read. Choose "
                f"again with `ntu mcp --profile {name} setup`, or give it full access with "
                f"`ntu config set profiles.{name}.access full`. See {UPGRADE_GUIDE}"
            )
        return ToolProfile(name, BUILT_IN_PROFILES.get(name, "public"), {})
    saved = config["profiles"][name]
    label = f"profiles.{name}"
    if not isinstance(saved, dict):
        raise ConfigError(f"Invalid {label} in {path}; it must be an object.")
    access = str(saved.get("access", "public" if name == "public" else ""))
    problem = None
    if unknown := sorted(saved.keys() - {"access", "tools"}):
        # A mistyped name, or a choice this version cannot follow, such as an account.
        problem = f"This version does not have {label}.{unknown[0]}, saved in {path}"
    elif name == "public" and access != "public":
        problem = f'{label}.access in {path} is not "public"'
    elif access not in ACCESS:
        problem = f'{label}.access in {path} is not "public", "read" or "full"'
    if problem is not None:
        notice(f"{problem}, so this profile offers only public tools.")
        access = "public"
    tools = saved.get("tools", {})
    if not isinstance(tools, dict) or not all(
        isinstance(choice, str) for choice in tools.values()
    ):
        raise ConfigError(
            f'Invalid {label}.tools in {path}. Give each tool or family "on" or "off".'
        )
    for tool, choice in tools.items():
        if choice not in ("on", "off"):
            notice(
                f'{label}.tools.{tool} in {path} is not "on" or "off", so it is off.'
            )
    return ToolProfile(name, access, dict(tools))


def missing_profile(name: str) -> ConfigError:
    return ConfigError(
        f"There is no profile named {name}. Create it with `ntu mcp --profile {name} setup`."
    )


def check_profile_name(name: str) -> None:
    if not _PROFILE_NAME.fullmatch(name):
        raise ConfigError(
            "Use letters, digits, hyphens and underscores for a profile name."
        )


# The file


def _is_table(value) -> bool:
    return isinstance(value, dict) and all(
        isinstance(entry, dict) for entry in value.values()
    )


def read_config() -> dict:
    """Read the saved file without checking its values, so that they can be corrected."""
    path = config_path()
    try:
        # Some Windows editors put a byte order mark first.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        data = {"$schema": SCHEMA_URL, "version": CONFIG_VERSION}
        if former_config_path().exists():
            notice(
                f"Settings are now saved in {path}, and {former_config_path()} is no "
                f"longer read. To set them again, see {UPGRADE_GUIDE}"
            )
    except (OSError, ValueError) as error:
        raise ConfigError(f"Cannot read configuration at {path}: {error}") from error
    if not isinstance(data, dict):
        raise ConfigError(f"Invalid configuration at {path}; fix or remove the file.")
    version = data.get("version", CONFIG_VERSION)
    if type(version) is not int or version < 1:
        raise ConfigError(f"Invalid version in {path}.")
    if version > CONFIG_VERSION:
        raise ConfigError(
            f"A newer version of all-abt-ntu saved {path}. Upgrade this copy to use it."
        )
    if former := sorted(data.keys() & {"profile", "tools", "env"}):
        # A renamed tools.json: ignoring these would turn on tools that were off.
        raise ConfigError(
            f"{path} has the layout of an earlier version ({', '.join(former)}). "
            f"See {UPGRADE_GUIDE}"
        )
    settings = data.setdefault("settings", {})
    if not _is_table(settings):
        raise ConfigError(f"Invalid settings in {path}; use groups of settings.")
    for section in ("profiles", "environment"):
        if not isinstance(data.setdefault(section, {}), dict):
            raise ConfigError(f"Invalid {section} in {path}; it must be an object.")
    for (group, name), (new_group, new_name) in FORMER_SETTINGS.items():
        if name in settings.get(group, {}):
            value = settings[group].pop(name)
            settings.setdefault(new_group, {}).setdefault(new_name, value)
            if not settings[group]:
                del settings[group]
    return data


def load_config() -> dict:
    data = read_config()
    path = config_path()
    for key in sorted(data.keys() - set(_LAYOUT)):
        notice(f"Ignoring {key} in {path}, which this version does not have.")
    for group, values in data["settings"].items():
        for name in values:
            if name not in SETTINGS.get(group, {}):
                notice(
                    f"Ignoring the saved setting {group}.{name}, which this version does not "
                    f"have. Remove it with `ntu config unset {group}.{name}`."
                )
    for name, message in setting_errors(data).items():
        raise ConfigError(
            f"{message} Correct it with `ntu config set {name} VALUE`, or remove it with "
            f"`ntu config unset {name}`."
        )
    return data


def write_json(path: Path, data: dict) -> None:
    """Replace a file in one step, following a link to where it is really kept."""
    path = path.resolve()
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def save_config(config: dict) -> Path:
    path = config_path()
    ordered = {key: config[key] for key in _LAYOUT if key in config} | config
    try:
        write_json(path, {key: value for key, value in ordered.items() if value != {}})
    except OSError as error:
        raise ConfigError(f"Cannot save configuration at {path}: {error}") from error
    return path


# Names in `ntu config`


def config_location(name: str) -> tuple[str, ...]:
    """Where a dotted name is in the file. Names from earlier releases still work."""
    if name == "default_profile":
        return (name,)
    if name == "tools.write":
        return "profiles", "personal", "access"
    group, _, key = name.partition(".")
    if group and key:
        if group == "profiles":
            return group, *key.split(".")
        if group in ("environment", "other"):
            return "environment", key
        return "settings", *FORMER_SETTINGS.get((group, key), (group, key))
    raise ConfigError(
        "Use a setting name such as ntulearn.timeout_seconds or profiles.personal.access."
    )


def set_value(config: dict, name: str, value: str) -> None:
    """Check and store what was typed for a dotted name."""
    location = config_location(name)
    if location[0] == "settings":
        _, group, key = location
        if "password" in key.lower() or "secret" in key.lower():
            raise ConfigError("Credentials cannot be stored in configuration.")
        _, rendered = setting_entry(group, key, value, parse=True)
        kind = SETTINGS[group][key][1]
        config["settings"].setdefault(group, {})[key] = (
            rendered == "true" if kind is bool else kind(rendered)
        )
    elif location[0] == "environment":
        key = location[1]
        if secret_setting(key):
            raise ConfigError(
                "This setting can contain a secret. Use the keyring or the documented process environment option."
            )
        check_environment(key, value)
        variable = FORMER_VARIABLES.get(key, key)
        for group, settings in SETTINGS.items():
            for setting, entry in settings.items():
                if entry[0] == variable:
                    raise ConfigError(f"Save {key} as {group}.{setting} instead.")
        config["environment"][key] = value
    elif location == ("default_profile",):
        if value not in config["profiles"] and value not in BUILT_IN_PROFILES:
            raise missing_profile(value)
        config["default_profile"] = value
    elif len(location) == 3 and location[2] == "access":
        _, profile, key = location
        if name == "tools.write":
            value = {"true": "full", "false": "read"}.get(value.lower(), value)
        value = value.lower()
        allowed = ("public",) if profile == "public" else ACCESS
        if value not in allowed:
            raise ConfigError(
                "Use true or false for tools.write."
                if name == "tools.write"
                else f"Use {' or '.join(allowed)} for {name}."
            )
        if profile not in config["profiles"]:
            check_profile_name(profile)
        saved = config["profiles"].setdefault(profile, {})
        if not isinstance(saved, dict):
            raise ConfigError(f"Invalid profiles.{profile} in {config_path()}.")
        saved[key] = value
    else:
        profile = location[1]
        raise ConfigError(
            f"Set profiles.{profile}.access, or choose tools with `ntu mcp --profile "
            f"{profile} tools`."
        )


def unset_value(config: dict, name: str) -> None:
    location = config_location(name)
    if name == "tools.write":
        # Its default was true, while a profile without access is a public one.
        set_value(config, name, "true")
        return
    if (
        location == ("profiles", config.get("default_profile"))
        and location[1] not in BUILT_IN_PROFILES
    ):
        raise ConfigError(
            f"{location[1]} is the default profile. Choose another first with "
            "`ntu config set default_profile NAME`."
        )
    *parents, key = location
    values = config
    for parent in parents:
        values = values.get(parent, {})
        if not isinstance(values, dict):
            raise ConfigError(f"Invalid {'.'.join(parents)} in {config_path()}.")
    values.pop(key, None)
    if location[0] == "settings" and not values:
        config["settings"].pop(location[1], None)
