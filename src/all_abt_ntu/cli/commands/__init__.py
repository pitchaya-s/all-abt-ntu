"""Register each service's explicit CLI commands."""

from importlib import import_module

SERVICE_COMMANDS = (
    "stars",
    "learn",
    "career",
    "map",
    "research",
    "library",
    "faculty",
    "news",
    "services",
    "bus",
    "onestop",
    "outlook",
    "intranet",
    "inplace",
)


def register(app, commands=SERVICE_COMMANDS):
    for name in commands:
        module = import_module(f".{name}", __name__)
        app.add_typer(module.app, name=name)
