"""Shared command-line error reporting and safe terminal text."""

import re
from collections.abc import Mapping
from typing import Any, NoReturn

import typer
from rich.console import Console

# An email subject or a file name can hold escape sequences that make a terminal
# move its cursor, change its title or write to the clipboard. Rich keeps them.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(value: Any) -> Any:
    """Remove control characters, except tabs and line breaks, from all text in a value."""
    if isinstance(value, str):
        return _CONTROL.sub("", value)
    if isinstance(value, Mapping):
        return {printable(key): printable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(printable(item) for item in value)
    if isinstance(value, list):
        return [printable(item) for item in value]
    return value


def fail(error: BaseException) -> NoReturn:
    Console(stderr=True, emoji=False).print(
        f"Error: {printable(str(error))}", markup=False
    )
    raise typer.Exit(1)
