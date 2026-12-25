"""Application-scoped NTU service settings."""

import os
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TypeVar

from .errors import OperationError

# Each entry maps a friendly key to its existing environment variable, type and limits.
SETTINGS: dict[
    str, dict[str, tuple[str, type, int | float | None, int | float | None]]
] = {
    "stars": {
        "cache_ttl_seconds": ("NTU_CACHE_TTL_SECONDS", int, 0, None),
        "personal_cache_ttl_seconds": ("NTU_PERSONAL_CACHE_TTL_SECONDS", int, 0, 86400),
    },
    "ntulearn": {
        "cache_ttl_seconds": ("NTULEARN_CACHE_TTL_SECONDS", int, 0, 86400),
        "browser_cookies": ("NTULEARN_BROWSER_COOKIES", bool, None, None),
        "request_concurrency": ("NTULEARN_REQUEST_CONCURRENCY", int, 1, 8),
        "request_interval_seconds": ("NTULEARN_REQUEST_INTERVAL_SECONDS", float, 0, 5),
        "timeout_seconds": ("NTULEARN_TIMEOUT_SECONDS", float, 1, 120),
    },
    "careeraxis": {
        "cache_ttl_seconds": ("CAREERAXIS_CACHE_TTL_SECONDS", int, 0, 3600),
    },
    "onestop": {"upload_dir": ("NTU_ONESTOP_UPLOAD_DIR", str, None, None)},
    "outlook": {"upload_dir": ("NTU_OUTLOOK_UPLOAD_DIR", str, None, None)},
    "downloads": {"dir": ("NTU_DOWNLOAD_DIR", str, None, None)},
    "public_http": {
        "concurrency": ("NTU_PUBLIC_HTTP_CONCURRENCY", int, 1, 8),
        "interval_seconds": ("NTU_PUBLIC_HTTP_INTERVAL_SECONDS", float, 0, 10),
        "timeout_seconds": ("NTU_PUBLIC_HTTP_TIMEOUT_SECONDS", float, 1, 120),
        "max_retry_delay_seconds": (
            "NTU_PUBLIC_HTTP_MAX_RETRY_DELAY_SECONDS",
            float,
            0,
            30,
        ),
    },
    "browser": {
        "headless": ("NTU_BROWSER_HEADLESS", bool, None, None),
        "browsers_path": ("PLAYWRIGHT_BROWSERS_PATH", str, None, None),
        "idle_seconds": ("NTU_BROWSER_IDLE_SECONDS", int, 60, 86400),
    },
}

# Renamed settings. The former name keeps working in the file, in `ntu config` and in
# the environment, so never reuse one or remove it from here.
FORMER_SETTINGS = {
    ("ntulearn", "headless"): ("browser", "headless"),
    ("careeraxis", "headless"): ("browser", "headless"),
}
FORMER_VARIABLES = {
    "NTULEARN_HEADLESS": "NTU_BROWSER_HEADLESS",
    "CAREERAXIS_HEADLESS": "NTU_BROWSER_HEADLESS",
}

_NAMES = frozenset(
    entry[0] for section in SETTINGS.values() for entry in section.values()
)
_SETTINGS: ContextVar[Mapping[str, str] | None] = ContextVar(
    "ntu_settings", default=None
)


class SettingsError(OperationError):
    """A service setting has an invalid value."""


def _settings_in(variables: Mapping[str, str]) -> dict[str, str]:
    """The settings among `variables`, with a former name read as the current one."""
    settings = {name: variables[name] for name in _NAMES if name in variables}
    for former, name in FORMER_VARIABLES.items():
        if former not in variables or name in variables:
            continue
        # Two switches became one: either of them alone showed the shared browser.
        if name not in settings or variables[former].lower() == "false":
            settings[name] = variables[former]
    return settings


def resolved_settings(defaults: Mapping[str, str] | None = None) -> dict[str, str]:
    current = _SETTINGS.get()
    if current is not None and defaults is None:
        return dict(current)
    return {**_settings_in(defaults or {}), **_settings_in(os.environ)}


@contextmanager
def settings_scope(settings: Mapping[str, str]):
    token = _SETTINGS.set(settings)
    try:
        yield
    finally:
        _SETTINGS.reset(token)


_Default = TypeVar("_Default", str, None)


def setting_value(name: str, default: _Default) -> str | _Default:
    settings = _SETTINGS.get()
    return (_settings_in(os.environ) if settings is None else settings).get(
        name, default
    )
