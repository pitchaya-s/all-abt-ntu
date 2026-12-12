"""Shared command-line error reporting."""

import typer
from rich.console import Console
from typing import NoReturn


def fail(error: BaseException) -> NoReturn:
    Console(stderr=True).print(f"Error: {error}", markup=False)
    raise typer.Exit(1)
