"""Ask the MCP host to confirm actions with external or local side effects."""

import inspect
import hashlib
import hmac
import json
import re
import secrets
from contextlib import nullcontext
from contextvars import ContextVar
from functools import partial, wraps
from typing import Annotated, get_type_hints

import anyio
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit, Resolve
from pydantic import BaseModel, StrictBool

from shared.action_review import ActionReview
from shared.errors import OperationError


class Confirmation(BaseModel):
    confirm: StrictBool


def _outlook_target(arguments) -> list[str]:
    entries = []
    message_id = arguments.get("message_id")
    if isinstance(message_id, str):
        entries.append("Outlook message " + message_id[:540])
    for key, label in (
        ("folder", "Folder"),
        ("title", "Task"),
        ("new_title", "New title"),
        ("list_name", "List"),
    ):
        value = arguments.get(key)
        if isinstance(value, str):
            entries.append(f"{label} {value[:180]}")
    completed = arguments.get("completed")
    if type(completed) is bool:
        entries.append("Mark complete" if completed else "Reopen task")
    if arguments.get("reply_all") is True:
        entries.append("Reply to all recipients")
    target = arguments.get("target")
    if isinstance(target, BaseModel):
        target = target.model_dump()
    if isinstance(target, dict) and isinstance(target.get("title"), str):
        entries.append("Current appointment " + target["title"][:180])
        if isinstance(target.get("label"), str):
            entries.append(target["label"][:180])
    elif isinstance(target, str):
        entries.append("Contact " + target[:180])
    for key, fields in (
        ("event", ("title", "start", "end")),
        ("contact", ("first_name", "last_name", "email")),
    ):
        details = arguments.get(key)
        if isinstance(details, BaseModel):
            details = details.model_dump(exclude_unset=True)
        if isinstance(details, dict):
            for field in fields:
                if field in details:
                    label = field.replace("_", " ")
                    value = details[field]
                    entries.append(
                        f"{label.capitalize()} {str(value)[:180]}"
                        if value
                        else f"Clear {label}"
                    )
    attachment = arguments.get("attachment_name")
    if isinstance(attachment, str):
        entries.append("Attachment " + attachment[:130])
    return [" ".join(entry.split()) for entry in entries]


def _target_summary(arguments, name) -> str:
    entries = []
    for key, label in (
        ("plan_number", "Plan"),
        ("academic_year", "Academic year"),
        ("semester", "Semester"),
        ("quantity", "Quantity"),
    ):
        value = arguments.get(key)
        if type(value) is int:
            entries.append(f"{label} {value}")
    courses = arguments.get("courses")
    if isinstance(courses, list):
        entries.append(f"{len(courses)} course selections")
    for key in ("destination", "file_path"):
        path = arguments.get(key)
        if isinstance(path, str):
            name = re.split(r"[/\\]", path)[-1]
            entries.append(
                "File " + "".join(char for char in name if char.isprintable())[:90]
            )
    action = arguments.get("action")
    if isinstance(action, BaseModel):
        action = action.model_dump()
    if isinstance(action, dict) and all(
        isinstance(action.get(key), str) for key in ("kind", "role", "name")
    ):
        target = " ".join(str(action[key]) for key in ("kind", "role", "name"))
        if action.get("occurrence"):
            target += f" (occurrence {action['occurrence']})"
        value = action.get("value")
        if isinstance(value, str) and value:
            target += " with " + value[:160]
        entries.append("".join(char for char in target if char.isprintable())[:330])
    recipients = arguments.get("to")
    outlook = name.startswith("outlook_")
    if outlook:
        entries.extend(_outlook_target(arguments))
    has_recipients = isinstance(recipients, list) and all(
        isinstance(address, str) for address in recipients
    )
    if has_recipients:
        entries.append("To " + ", ".join(recipients)[:240])
        subject = arguments.get("subject")
        if isinstance(subject, str):
            entries.append("Subject " + subject[:130])
    body = arguments.get("body")
    if isinstance(body, str) and (
        has_recipients or (outlook and arguments.get("message_id"))
    ):
        entries.append(("Body preview " if len(body) > 200 else "Body ") + body[:200])
    return ", ".join(entries)


def confirmed_tool(function, name, *, review=None, serialize=None, scope=nullcontext):
    """Require host confirmation without exposing a confirmation argument to the model."""
    signature = inspect.signature(function)
    hints = get_type_hints(function, include_extras=True)
    signature = signature.replace(
        parameters=[
            parameter.replace(
                annotation=hints.get(parameter.name, parameter.annotation)
            )
            for parameter in signature.parameters.values()
        ],
        return_annotation=hints.get("return", signature.return_annotation),
    )
    confirmation_name = "confirmation_result"
    if confirmation_name in signature.parameters:
        raise ValueError("Confirmation result conflicts with tool arguments")
    if review and not serialize:
        raise ValueError("A reviewed action must serialize verification and execution.")

    secret = secrets.token_bytes(32)
    pending: ContextVar[str | None] = ContextVar("pending_confirmation", default=None)

    def describe(arguments):
        with scope():
            details = review(**arguments) if review else ActionReview("")
        payload = json.dumps(
            [arguments, details.state], default=str, ensure_ascii=True, sort_keys=True
        ).encode()
        digest = hmac.new(secret, payload, hashlib.sha256).hexdigest()[:24]
        summary = " ".join(
            "".join(
                char for char in details.summary if char.isprintable() or char.isspace()
            ).split()
        )[:420]
        if not summary:
            doc = inspect.getdoc(function) or ""
            summary = " ".join(doc.split(". ", 1)[0].split())[:240]
            target = _target_summary(arguments, name)
            if target:
                summary = f"{summary}\n{target}"
        return digest, summary

    async def ask(**arguments) -> Elicit[Confirmation]:
        try:
            digest, summary = await anyio.to_thread.run_sync(describe, arguments)
        except OperationError as error:
            raise ToolError(str(error)) from None
        pending.set(digest)
        return Elicit(
            f"Confirm this action: {name.replace('_', ' ')}\n"
            f"{summary}\nReview reference: {digest}",
            Confirmation,
        )

    ask.__signature__ = signature.replace(return_annotation=Elicit[Confirmation])
    ask.__annotations__ = {
        **hints,
        "return": Elicit[Confirmation],
    }
    confirmation_type = Annotated[Confirmation, Resolve(ask)]

    @wraps(function)
    async def guarded(*args, **kwargs):
        confirmation = kwargs.pop(confirmation_name)
        approved = pending.get()
        pending.set(None)
        if confirmation.confirm is not True or not approved:
            raise ToolError("The action was not confirmed; nothing was changed.")
        if review:
            arguments = signature.bind(*args, **kwargs)
            arguments.apply_defaults()

            def checked():
                if describe(arguments.arguments)[0] != approved:
                    raise OperationError(
                        "The reviewed action changed. Review it again before confirming."
                    )
                return function(*args, **kwargs)

            return await anyio.to_thread.run_sync(serialize, checked)
        if inspect.iscoroutinefunction(function):
            return await function(*args, **kwargs)
        return await anyio.to_thread.run_sync(partial(function, *args, **kwargs))

    guarded.__annotations__ = {
        **hints,
        confirmation_name: confirmation_type,
    }
    guarded.__signature__ = signature.replace(
        parameters=[
            *signature.parameters.values(),
            inspect.Parameter(
                confirmation_name,
                inspect.Parameter.KEYWORD_ONLY,
                annotation=confirmation_type,
            ),
        ]
    )
    return guarded
