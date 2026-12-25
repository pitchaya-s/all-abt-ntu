"""Machine-local tool selection and service settings."""

import json
import math
import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import re
import sys
import tempfile

from all_abt_ntu.shared.paths import config_dir
from all_abt_ntu.shared.settings import SETTINGS, resolved_settings, settings_scope

PROFILES = ("public", "personal")
# The layout of the file; one without a version has layout 1. Raise this, and convert
# older files in read_config, only for a change that earlier releases would misread,
# such as a new restriction on tools. They then refuse the file instead of ignoring it.
CONFIG_VERSION = 1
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
    return config_dir() / "tools.json"


def secret_setting(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


def known_setting(section: str, name: str) -> bool:
    return section == "other" or name in SETTINGS.get(section, {})


def visible_settings(settings: dict) -> dict:
    return {
        section: {
            name: "[hidden]"
            if name not in SETTINGS.get(section, {}) and secret_setting(name)
            else value
            for name, value in values.items()
        }
        for section, values in settings.items()
    }


def expected_value(section: str, name: str) -> str:
    _, kind, minimum, maximum = SETTINGS[section][name]
    if kind is bool:
        return "true or false"
    if kind is str:
        return "an absolute path" if (section, name) in _DIRECTORY_SETTINGS else "text"
    limits = f"at least {minimum}" if maximum is None else f"{minimum} to {maximum}"
    return f"a {'whole ' if kind is int else ''}number, {limits}"


def setting_entry(section: str, name: str, value, *, parse: bool = False):
    if section == "other":
        environment_name = name.upper() if os.name == "nt" else name
        if parse and secret_setting(name):
            raise ConfigError(
                "This setting can contain a secret. Use the keyring or the documented process environment option."
            )
        if (
            not _ENV_NAME.fullmatch(name)
            or environment_name in _CONFIG_LOCATION_VARS
            or not isinstance(value, str)
            or "\0" in value
        ):
            raise ConfigError(
                "Invalid environment name or value; configuration-location variables must be set outside this file."
            )
        return name, value
    setting = SETTINGS.get(section, {}).get(name)
    if setting is None:
        raise ConfigError(f"Unknown setting {section}.{name}.")
    variable, kind, minimum, maximum = setting
    invalid = ConfigError(
        f"Invalid value for {section}.{name}. Use {expected_value(section, name)}."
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
        if (section, name) in _DIRECTORY_SETTINGS and value:
            try:
                valid = valid and Path(value).expanduser().is_absolute()
            except RuntimeError:
                valid = False
    if not valid:
        raise invalid
    return variable, str(value).lower() if kind is bool else str(value)


def setting_errors(env: dict) -> dict[str, str]:
    """Describe the saved settings that cannot be used, by their dotted name.

    Settings this version does not have are not errors: another version saved them.
    """
    errors: dict[str, str] = {}
    owners: dict[str, str] = {}
    for section, values in env.items():
        for name, value in values.items():
            if not known_setting(section, name):
                continue
            label = f"{section}.{name}"
            try:
                variable, _ = setting_entry(section, name, value)
            except ConfigError as error:
                errors[label] = str(error)
                continue
            other = owners.setdefault(variable, label)
            if other != label:
                errors[label] = errors[other] = (
                    f"{other} and {label} both set {variable}."
                )
    return errors


def _names(value) -> bool:
    return isinstance(value, list) and all(
        isinstance(name, str) and name for name in value
    )


def _invalid_selection(data: dict) -> str | None:
    """Add the defaults of the tool selection and name the first key that is invalid.

    An invalid selection is refused, because a guess could turn on a tool that the
    person turned off.
    """
    if data.setdefault("profile", "public") not in PROFILES:
        return "profile"
    tools = data.setdefault("tools", {})
    if not isinstance(tools, dict):
        return "tools"
    if type(tools.setdefault("write", True)) is not bool:
        return "tools.write"
    for key in ("enabled", "disabled"):
        if not _names(tools.setdefault(key, [])):
            return f"tools.{key}"
    if set(tools["enabled"]) & set(tools["disabled"]):
        return "tools.enabled, which shares a name with tools.disabled"
    families = tools.setdefault("families", {})
    if not isinstance(families, dict):
        return "tools.families"
    # Releases up to 0.1.0-beta.8 also listed the families left on, to no effect.
    families.pop("enabled", None)
    if not _names(families.setdefault("disabled", [])):
        return "tools.families.disabled"
    # Absent until the catalogue is first reviewed in setup or `ntu update`.
    if "known" in tools and not _names(tools["known"]):
        return "tools.known"
    return None


def read_config() -> dict:
    """Read the saved file without checking its values, so that they can be corrected."""
    path = config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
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
    env = data.setdefault("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(values, dict) for values in env.values()
    ):
        raise ConfigError(f"Invalid service settings at {path}; check the env section.")
    return data


def load_config(*, validate_mcp: bool = True) -> dict:
    data = read_config()
    env = data["env"]
    for section, values in env.items():
        for name in values:
            if not known_setting(section, name):
                notice(
                    f"Ignoring the saved setting {section}.{name}, which this version does not "
                    f"have. Remove it with `ntu config unset {section}.{name}`."
                )
    for name, message in setting_errors(env).items():
        raise ConfigError(
            f"{message} Correct it with `ntu config set {name} VALUE`, or remove it with "
            f"`ntu config unset {name}`."
        )
    if not validate_mcp:
        return data
    invalid = _invalid_selection(data)
    if invalid is not None:
        raise ConfigError(
            f"Invalid {invalid} in {config_path()}. Correct it there; without the file, "
            "every setting and tool choice returns to its default."
        )
    tools = data["tools"]
    for prefix, values, known in (
        ("", data, {"version", "profile", "tools", "env"}),
        ("tools.", tools, {"write", "enabled", "disabled", "families", "known"}),
        ("tools.families.", tools["families"], {"disabled"}),
    ):
        for key in sorted(values.keys() - known):
            notice(
                f"Ignoring {prefix}{key} in {config_path()}, which this version does not have."
            )
    return data


def configured_environment(config: dict) -> dict[str, str]:
    values = {}
    for section, settings in config["env"].items():
        for name, value in settings.items():
            if not known_setting(section, name):
                continue
            if section == "other" and secret_setting(name):
                continue
            variable, rendered = setting_entry(section, name, value)
            values[variable] = rendered
    return values


@contextmanager
def service_environment(config: dict | None = None):
    """Resolve once, forwarding environment-only settings to child processes."""
    if config is None:
        config = load_config(validate_mcp=False)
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


def save_config(config: dict) -> Path:
    path = config_path()
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            json.dump(config, file, indent=2, sort_keys=True)
            file.write("\n")
        os.replace(temporary, path)
    except OSError as error:
        raise ConfigError(f"Cannot save configuration at {path}: {error}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path
