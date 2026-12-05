"""Read Outlook from a headless session owned by the CLI invocation."""

import asyncio
from enum import Enum
from pathlib import Path
import shlex
from typing import Annotated

import click
from pydantic import TypeAdapter, ValidationError
from rich.console import Console
import typer

from services.outlook.models import MailRecipients, OutlookAction, OutlookEvent

from ..common import fail
from ..execution import application_scope, execute as call_operation, run
from ..session import session_scope
from ..services import invoke
from ..renderers.common import table

app = typer.Typer(
    no_args_is_help=True,
    help="Work with Outlook mail, calendar, people, tasks, and settings.",
)
calendar_app = typer.Typer(
    invoke_without_command=True, help="View the Outlook calendar or create an event."
)
app.add_typer(calendar_app, name="calendar")


class Area(str, Enum):
    MAIL = "mail"
    CALENDAR = "calendar"
    PEOPLE = "people"
    TASKS = "tasks"
    SETTINGS = "settings"


async def sign_in_terminal(session, *, remember=False):
    from services.outlook.session import OutlookError

    status = await session.start_login(remember=remember)
    while status.state == "signing_in":
        await asyncio.sleep(0.5)
        status = await session.auth_status()
    if status.approval_number is not None:
        typer.echo(
            f"Enter {status.approval_number} in Microsoft Authenticator.", err=True
        )
    await session.wait_for_login()
    status = await session.auth_status()
    if status.state != "signed_in":
        raise OutlookError(status.error or "Microsoft sign-in did not finish.")
    return status


def _inbox_table(console, data):
    rows = [
        {
            **message,
            "visible_summary": "\n".join(message["display_lines"])
            or message["accessible_label"],
        }
        for message in data["messages"]
    ]
    table(
        console,
        f"Outlook inbox ({data['view']})",
        rows,
        (
            "message_id",
            "sender",
            "subject",
            "received",
            "unread",
            "preview",
            "visible_summary",
        ),
    )


@app.command("inbox")
def inbox(
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, max=25)] = 10,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Sign in and list the messages loaded in your Outlook inbox."""
    return _call("list_inbox", {"limit": limit}, json_output, presenter=_inbox_table)


def _call(
    operation,
    arguments,
    json_output,
    *,
    presenter=None,
    side_effect=False,
    show_result=True,
):
    with application_scope() as application:
        method = getattr(application.outlook, operation)

        async def execute():
            await sign_in_terminal(application.outlook_session)
            return await call_operation(method, arguments)

        execute.__doc__ = method.__doc__
        action = arguments.get("action")
        if isinstance(action, OutlookAction):
            target = f"{action.kind} {action.role} {action.name}"
            if action.value:
                target += f" with {action.value[:160]}"
            execute.__doc__ = " ".join(target.split())
        if operation == "send_message":
            recipients = ", ".join(arguments["to"])
            preview = " ".join(arguments["body"].split())[:160]
            subject = " ".join(arguments["subject"].split())[:120]
            execute.__doc__ = f"Send Outlook mail to {recipients}, subject {subject}, body preview {preview}"
        return invoke(
            execute,
            {},
            json_output,
            presenter=presenter,
            side_effect=side_effect,
            show_result=show_result,
        )


@app.command("folders")
def folders(json_output: Annotated[bool, typer.Option("--json", "-j")] = False):
    """List the available Outlook folders."""
    _call("list_folders", {}, json_output)


@app.command("messages")
def messages(
    folder: Annotated[str, typer.Argument(help="Folder name from outlook folders.")],
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, max=25)] = 10,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """List the loaded messages in an Outlook folder."""
    _call(
        "list_messages",
        {"folder": folder, "limit": limit},
        json_output,
        presenter=_inbox_table,
    )


@app.command("search")
def search(
    query: Annotated[str, typer.Argument(help="Outlook search query.")],
    limit: Annotated[int, typer.Option("--limit", "-l", min=1, max=25)] = 10,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Search Outlook mail."""
    _call(
        "search_messages",
        {"query": query, "limit": limit},
        json_output,
        presenter=_inbox_table,
    )


@app.command("read")
def read_message(
    message_id: Annotated[
        str, typer.Argument(help="Message ID from an Outlook listing.")
    ],
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Read a conversation. Opening it may mark it as read."""
    _call("read_message", {"message_id": message_id}, json_output, side_effect=True)


@app.command("workspace")
def workspace(
    area: Annotated[Area | None, typer.Argument()] = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Show the current Outlook workspace and its available controls."""
    _call("workspace", {"area": area.value if area is not None else None}, json_output)


@app.command("send")
def send(
    to: Annotated[
        list[str],
        typer.Option(
            "--to", help="Recipient address. Repeat for additional recipients."
        ),
    ],
    subject: Annotated[str, typer.Option("--subject")],
    body_file: Annotated[
        Path,
        typer.Option(
            "--body-file", help="Local UTF-8 text file with the message body."
        ),
    ],
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Send a reviewed plain-text Outlook email."""
    try:
        body = body_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        fail(ValueError("Choose a readable UTF-8 message body file."))
        return
    _call(
        "send_message",
        {"to": to, "subject": subject, "body": body},
        json_output,
        side_effect=True,
    )


def _prompt_body() -> str:
    typer.echo(
        "Enter the message body. Finish with a line containing only a period.", err=True
    )
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            raise typer.Abort() from None
        if line == ".":
            return "\n".join(lines)
        lines.append(line)


@app.command("compose")
def compose(
    body_file: Annotated[
        Path | None,
        typer.Option("--body-file", help="Optional UTF-8 message body file."),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Collect, review and send an Outlook email in one guided command."""
    with session_scope():
        addresses = typer.prompt("To (separate addresses with commas)", err=True)
        try:
            recipients = TypeAdapter(MailRecipients).validate_python(
                [part.strip() for part in addresses.split(",")]
            )
        except ValidationError:
            raise typer.BadParameter("Enter valid recipient email addresses.") from None
        subject = typer.prompt("Subject", default="", show_default=False, err=True)
        if body_file is None:
            body = _prompt_body()
        else:
            try:
                body = body_file.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                raise typer.BadParameter(
                    "Choose a readable UTF-8 message body file."
                ) from None
        preview = Console(stderr=True, markup=False)
        preview.print("Review Outlook message")
        preview.print("To", ", ".join(recipients))
        preview.print("Subject", subject)
        preview.print("Message")
        preview.print(body)
        return _call(
            "send_message",
            {"to": recipients, "subject": subject, "body": body},
            json_output,
            side_effect=True,
        )


def _register_area(area: Area):
    @app.command(area.value)
    def open_area(json_output: Annotated[bool, typer.Option("--json", "-j")] = False):
        _call("workspace", {"area": area.value}, json_output)


for _area in (Area.PEOPLE, Area.TASKS, Area.SETTINGS):
    _register_area(_area)


@calendar_app.callback()
def calendar(
    ctx: typer.Context,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    if ctx.invoked_subcommand is None:
        _call("workspace", {"area": Area.CALENDAR.value}, json_output)


@calendar_app.command("create")
def create_event(json_output: Annotated[bool, typer.Option("--json", "-j")] = False):
    """Prepare, review and save a personal Outlook event in one command."""
    with session_scope() as application:
        typer.echo(
            "Enter dates and times in your Outlook calendar's time zone.", err=True
        )
        values = {
            "title": typer.prompt("Event title", err=True),
            "start": typer.prompt("Start (YYYY-MM-DD HH:MM)", err=True),
            "end": typer.prompt("End (YYYY-MM-DD HH:MM)", err=True),
        }
        try:
            event = OutlookEvent.model_validate(values)
        except ValidationError:
            raise typer.BadParameter(
                "Enter a title and valid local start and end times, with the end after the start."
            ) from None

        try:
            review = _call("prepare_event", {"event": event}, False, show_result=False)
            preview = Console(stderr=True, markup=False)
            preview.print("Review Outlook calendar event")
            preview.print("Title", review.event.title)
            preview.print(
                "Starts",
                review.event.start.strftime("%Y-%m-%d %H:%M"),
                review.start_zone,
            )
            preview.print(
                "Ends", review.event.end.strftime("%Y-%m-%d %H:%M"), review.end_zone
            )
            return invoke(
                application.outlook.save_prepared_event,
                {},
                json_output,
                side_effect=True,
            )
        finally:
            run(application.outlook_session.discard_prepared_event, {})


@app.command("interact")
def interact(
    action_file: Annotated[
        Path,
        typer.Argument(
            help="JSON file describing the reviewed Outlook control action."
        ),
    ],
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Use a control in Outlook's current workspace. Use the shell for multi-step actions."""
    try:
        action = OutlookAction.model_validate_json(
            action_file.read_text(encoding="utf-8")
        )
    except (OSError, ValidationError):
        fail(ValueError("Choose a readable file containing one valid Outlook action."))
        return
    _call("workspace_action", {"action": action}, json_output, side_effect=True)


@app.command("shell")
def shell():
    """Keep one Outlook browser open while running several Outlook commands."""
    with session_scope():
        typer.echo("Run an Outlook command, --help, or exit.")
        while True:
            try:
                arguments = shlex.split(input("outlook> "))
            except (EOFError, KeyboardInterrupt):
                break
            except ValueError as error:
                typer.echo(str(error), err=True)
                continue
            if not arguments:
                continue
            if arguments in (["exit"], ["quit"]):
                break
            if arguments[0] == "shell":
                typer.echo("The Outlook shell is already open.", err=True)
                continue
            try:
                app(args=arguments, prog_name="outlook", standalone_mode=False)
            except click.ClickException as error:
                error.show()
            except (click.Abort, KeyboardInterrupt):
                pass
