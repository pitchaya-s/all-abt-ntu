"""Safe service errors shared by the CLI and MCP interfaces."""

import logging
from pathlib import Path
import traceback


class OperationError(RuntimeError):
    """A safe, user-facing operation failure."""


class InvalidInput(OperationError, ValueError):
    """Input the operation rejects, with a message that is safe to show."""


def invalid_arguments(error, known_fields) -> str:
    """Report schema fields without exposing submitted values or user-supplied keys."""
    fields = sorted(
        {
            location[0]
            for issue in error.errors(include_input=False, include_context=False)
            if (location := issue["loc"]) and location[0] in known_fields
        }
    )
    return (
        "Invalid arguments. Check: " + ", ".join(fields) + "."
        if fields
        else "Invalid arguments. Check the accepted fields and types."
    )


def describe_failure(error: BaseException) -> str:
    """Name an exception and where it was raised, without its message.

    Messages can hold page URLs, tokens or personal records, so logs carry
    only the exception type and the innermost code locations.
    """
    frames = traceback.extract_tb(error.__traceback__)[-3:]
    where = " < ".join(
        f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
        for frame in reversed(frames)
    )
    return f"{type(error).__name__} at {where}" if where else type(error).__name__


def unexpected_error(
    name: str, error: Exception, *, message: str | None = None
) -> OperationError:
    """Hide untrusted exception details while retaining service-specific guidance."""
    logging.getLogger(__name__).warning(
        "Operation %s failed with %s", name, describe_failure(error)
    )
    return OperationError(message or "The NTU operation failed unexpectedly.")
