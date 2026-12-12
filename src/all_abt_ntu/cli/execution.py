"""Run direct service calls with one application and event loop per CLI invocation."""

import asyncio
import inspect
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Iterator

import typer
from pydantic import ValidationError, validate_call

from all_abt_ntu.shared.errors import (
    OperationError,
    invalid_arguments,
    unexpected_error,
)

from .common import fail
from .config import ConfigError, service_environment

if TYPE_CHECKING:
    from all_abt_ntu.application import Application

SESSION_LOOP: ContextVar[asyncio.AbstractEventLoop | None] = ContextVar(
    "session_loop", default=None
)
SESSION_APPLICATION: ContextVar["Application | None"] = ContextVar(
    "session_application", default=None
)


@contextmanager
def application_scope() -> Iterator["Application"]:
    current = SESSION_APPLICATION.get()
    if current is not None:
        yield current
        return
    with ExitStack() as scope:
        try:
            scope.enter_context(service_environment())
        except ConfigError as error:
            fail(error)

        from all_abt_ntu.application import Application

        application = Application()
        loop = asyncio.new_event_loop()
        app_token = SESSION_APPLICATION.set(application)
        loop_token = SESSION_LOOP.set(loop)
        try:
            with application.operation():
                yield application
        except (typer.BadParameter, typer.Exit, typer.Abort):
            raise
        except OperationError as error:
            fail(error)
        except Exception as error:
            fail(unexpected_error("CLI operation", error))
        finally:
            try:
                loop.run_until_complete(application.close())
            finally:
                try:
                    loop.run_until_complete(loop.shutdown_asyncgens())
                    loop.run_until_complete(loop.shutdown_default_executor())
                finally:
                    loop.close()
                    SESSION_LOOP.reset(loop_token)
                    SESSION_APPLICATION.reset(app_token)


async def execute(function, arguments, *, side_effect=False):
    from all_abt_ntu.shared.http import request_budget

    validated = validate_call(function)
    try:
        with request_budget():
            result = validated(**arguments)
            if inspect.isawaitable(result):
                result = await result
            return result
    except OperationError:
        raise
    except ValidationError as error:
        # Pydantic titles errors in this call's own arguments with the wrapper's
        # name; any other validation error comes from inside the operation.
        if error.title == validated.__qualname__:
            fields = inspect.signature(function).parameters
            raise OperationError(invalid_arguments(error, fields)) from None
        raise unexpected_error("CLI operation", error) from None
    except Exception as error:
        message = (
            "The action may have completed; check its outcome before retrying."
            if side_effect
            else None
        )
        raise unexpected_error("CLI operation", error, message=message) from None


def run(function, arguments, *, side_effect=False):
    loop = SESSION_LOOP.get()
    if loop is None:
        raise RuntimeError("Service calls require an application scope.")
    return loop.run_until_complete(
        execute(function, arguments, side_effect=side_effect)
    )
