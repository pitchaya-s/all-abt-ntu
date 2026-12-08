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

from all_abt_ntu.services.outlook.models import (
    MailRecipients,
    OutlookAction,
    OutlookEvent,
)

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
    invoke_without_command=True, help="View and manage Outlook appointments."
)
people_app = typer.Typer(
    invoke_without_command=True, help="View and manage Outlook contacts."
)
tasks_app = typer.Typer(
    invoke_without_command=True, help="View and manage Microsoft To Do tasks."
)
app.add_typer(calendar_app, name="calendar")
app.add_typer(people_app, name="people")
app.add_typer(tasks_app, name="tasks")

JsonOutput = Annotated[bool, typer.Option("--json", "-j")]


class Pinned(str, Enum):
    INCLUDE = "include"
    EXCLUDE = "exclude"
    ONLY = "only"


PinnedOption = Annotated[
    Pinned,
    typer.Option(
        "--pinned", help="Include pinned rows, exclude them, or list only them."
    ),
]


class Shown(str, Enum):
    ALL = "all"
    UNREAD = "unread"
    FLAGGED = "flagged"
    TO_ME = "to_me"
    HAS_FILES = "has_files"
    MENTIONS_ME = "mentions_me"


class InboxView(str, Enum):
    FOCUSED = "focused"
    OTHER = "other"


FilterOption = Annotated[
    Shown, typer.Option("--filter", help="Apply one of Outlook's own list filters.")
]
CursorOption = Annotated[
    str | None,
    typer.Option("--cursor", help="Continue a listing from the cursor it printed."),
]
ListLimit = Annotated[int, typer.Option("--limit", "-l", min=1, max=25)]


def _listing(arguments: dict, cursor: str | None) -> dict:
    return {**arguments, "cursor": cursor} if cursor is not None else arguments


class Area(str, Enum):
    MAIL = "mail"
    CALENDAR = "calendar"
    PEOPLE = "people"
    TASKS = "tasks"
    SETTINGS = "settings"


async def sign_in_terminal(session, *, remember=False):
    from all_abt_ntu.services.outlook.browser.session import OutlookError

    status = await session.start_login(remember=remember)
    while status.state == "signing_in":
        await asyncio.sleep(0.5)
        status = await session.auth_status()
    if status.prompt is not None:
        typer.echo(status.prompt, err=True)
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
    total = data["total_in_view"]
    count = f"{len(rows)} of {total} rows" if total is not None else f"{len(rows)} rows"
    coverage = "complete" if data["complete"] else "partial"
    unread = data["inbox_unread_count"]
    if unread is not None:
        coverage += f", {unread} unread in Inbox"
    view = data["view"]
    if data.get("filter", "all") != "all":
        view += f", {data['filter']} only"
    if data.get("next_cursor"):
        console.print(
            f"More rows follow. Continue with --cursor '{data['next_cursor']}'"
        )
    table(
        console,
        f"Outlook mail ({view}, {count}, {coverage})",
        rows,
        (
            "message_id",
            "sender",
            "recipients",
            "subject",
            "received",
            "unread",
            "pinned",
            "preview",
            "visible_summary",
        ),
    )


@app.command("inbox")
def inbox(
    limit: ListLimit = 10,
    pinned: PinnedOption = Pinned.INCLUDE,
    shown: FilterOption = Shown.ALL,
    view: Annotated[
        InboxView, typer.Option("--view", help="The Inbox tab to list.")
    ] = InboxView.FOCUSED,
    cursor: CursorOption = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Sign in and list the messages in your Outlook inbox."""
    arguments = {"limit": limit, "pinned": pinned.value}
    if shown is not Shown.ALL:
        arguments["filter"] = shown.value
    if view is not InboxView.FOCUSED:
        arguments["view"] = view.value
    return _call(
        "list_inbox",
        _listing(arguments, cursor),
        json_output,
        presenter=_inbox_table,
    )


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
        if operation in ("send_message", "create_draft"):
            recipients = ", ".join(arguments["to"])
            preview = " ".join(arguments["body"].split())[:160]
            subject = " ".join(arguments["subject"].split())[:120]
            verb = (
                "Send Outlook mail"
                if operation == "send_message"
                else "Save an Outlook draft"
            )
            execute.__doc__ = (
                f"{verb} to {recipients}, subject {subject}, body preview {preview}"
            )
        elif side_effect and "message_id" in arguments:
            target = arguments["message_id"]
            if operation in ("reply_message", "forward_message"):
                target += " with " + " ".join(arguments["body"].split())[:160]
            if arguments.get("reply_all"):
                target += " to all recipients"
            if arguments.get("to"):
                target += " to " + ", ".join(arguments["to"])[:240]
            if arguments.get("folder"):
                target += " to " + arguments["folder"]
            if operation == "download_attachment":
                target += f" attachment {arguments['attachment_name']} to {arguments['destination']}"
            execute.__doc__ = f"{method.__doc__.rstrip('.')} ({target})"
        elif side_effect and arguments:
            detail = " ".join(
                str(value) for value in arguments.values() if value is not None
            )
            execute.__doc__ = (
                f"{method.__doc__.rstrip('.')} ({' '.join(detail.split())[:360]})"
            )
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
    folder: Annotated[
        str, typer.Argument(help="Folder name or path from outlook folders.")
    ],
    limit: ListLimit = 10,
    pinned: PinnedOption = Pinned.INCLUDE,
    shown: FilterOption = Shown.ALL,
    cursor: CursorOption = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """List the messages in an Outlook folder."""
    arguments = {"folder": folder, "limit": limit, "pinned": pinned.value}
    if shown is not Shown.ALL:
        arguments["filter"] = shown.value
    _call(
        "list_messages",
        _listing(arguments, cursor),
        json_output,
        presenter=_inbox_table,
    )


@app.command("search")
def search(
    query: Annotated[str, typer.Argument(help="Outlook search query.")],
    limit: ListLimit = 10,
    folder: Annotated[
        str | None,
        typer.Option(
            "--folder",
            help="Search this folder only. All folders are searched without it.",
        ),
    ] = None,
    cursor: CursorOption = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Search Outlook mail."""
    arguments = {"query": query, "limit": limit}
    if folder is not None:
        arguments["folder"] = folder
    _call(
        "search_messages",
        _listing(arguments, cursor),
        json_output,
        presenter=_inbox_table,
    )


@app.command("read")
def read_message(
    message_id: Annotated[
        str, typer.Argument(help="Message ID from an Outlook listing.")
    ],
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
    message_offset: Annotated[int, typer.Option(min=0)] = 0,
    message_limit: Annotated[int, typer.Option(min=1, max=30)] = 10,
    body_offset: Annotated[int, typer.Option(min=0)] = 0,
    body_limit: Annotated[int, typer.Option(min=1, max=30_000)] = 30_000,
    mark_read: Annotated[
        bool,
        typer.Option(
            "--mark-read",
            help="Mark the message as read. It stays unread without this.",
        ),
    ] = False,
):
    """Read email bodies. Follow the continuation offsets for long conversations."""
    arguments = {
        "message_id": message_id,
        "message_offset": message_offset,
        "message_limit": message_limit,
        "body_offset": body_offset,
        "body_limit": body_limit,
    }
    if mark_read:
        _call(
            "read_message",
            {**arguments, "mark_read": True},
            json_output,
            side_effect=True,
        )
    else:
        _call("read_message", arguments, json_output)


@app.command("workspace")
def workspace(
    area: Annotated[Area | None, typer.Argument()] = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
    controls_offset: Annotated[int, typer.Option(min=0)] = 0,
    controls_limit: Annotated[int, typer.Option(min=1, max=300)] = 300,
):
    """Show the current Outlook workspace and its available controls."""
    _call(
        "workspace",
        {
            "area": area.value if area is not None else None,
            "controls_offset": controls_offset,
            "controls_limit": controls_limit,
        },
        json_output,
    )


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


def _read_body(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise typer.BadParameter("Choose a readable UTF-8 message body file.") from None


def _register_message_action(command: str, operation: str, help_text: str) -> None:
    @app.command(command, help=help_text)
    def act(
        message_id: Annotated[
            str, typer.Argument(help="Message ID from an Outlook listing.")
        ],
        json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
    ):
        _call(operation, {"message_id": message_id}, json_output, side_effect=True)


_register_message_action(
    "mark-read", "mark_as_read", "Mark a selected message as read."
)
_register_message_action(
    "mark-unread", "mark_as_unread", "Mark a selected message as unread."
)
_register_message_action(
    "pin", "pin_message", "Pin a selected message to the top of its folder."
)
_register_message_action("unpin", "unpin_message", "Unpin a selected message.")
_register_message_action(
    "archive", "archive_message", "Move a selected message to Archive."
)
_register_message_action(
    "delete", "delete_message", "Move a selected message to Deleted Items."
)


@app.command("reply")
def reply(
    message_id: Annotated[
        str, typer.Argument(help="Message ID from an Outlook listing.")
    ],
    body_file: Annotated[
        Path | None,
        typer.Option("--body-file", help="Local UTF-8 file containing the reply."),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
    reply_all: Annotated[
        bool, typer.Option("--reply-all", help="Reply to all recipients.")
    ] = False,
):
    """Review and send a plain-text reply to a selected Outlook message."""
    body = _prompt_body() if body_file is None else _read_body(body_file)
    arguments: dict[str, str | bool] = {"message_id": message_id, "body": body}
    if reply_all:
        arguments["reply_all"] = True
    _call("reply_message", arguments, json_output, side_effect=True)


@app.command("move")
def move_message(message_id: str, folder: str, json_output: JsonOutput = False):
    """Move a selected message to a named Outlook folder."""
    _call(
        "move_message",
        {"message_id": message_id, "folder": folder},
        json_output,
        side_effect=True,
    )


@app.command("forward")
def forward_message(
    message_id: str,
    to: Annotated[
        list[str],
        typer.Option("--to", help="Recipient address. Repeat for more recipients."),
    ],
    body_file: Annotated[
        Path | None, typer.Option("--body-file", help="Optional plain-text note.")
    ] = None,
    json_output: JsonOutput = False,
):
    """Review and forward a selected Outlook message."""
    _call(
        "forward_message",
        {
            "message_id": message_id,
            "to": to,
            "body": _read_body(body_file) if body_file else "",
        },
        json_output,
        side_effect=True,
    )


@app.command("draft")
def draft(
    to: Annotated[
        list[str],
        typer.Option(
            "--to", help="Recipient address. Repeat for additional recipients."
        ),
    ],
    subject: Annotated[str, typer.Option("--subject")],
    body_file: Annotated[
        Path, typer.Option("--body-file", help="Local UTF-8 file containing the draft.")
    ],
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Save a new plain-text message to Outlook Drafts."""
    _call(
        "create_draft",
        {"to": to, "subject": subject, "body": _read_body(body_file)},
        json_output,
        side_effect=True,
    )


@app.command("download-attachment")
def download_attachment(
    message_id: Annotated[
        str, typer.Argument(help="Message ID from an Outlook listing.")
    ],
    attachment_name: Annotated[
        str, typer.Argument(help="Exact filename shown in Outlook.")
    ],
    destination: Annotated[Path, typer.Argument(help="New local file path.")],
    message_offset: Annotated[
        int | None,
        typer.Option(
            "--message-offset",
            min=0,
            help="Message of the conversation that carries the file, counted from 0. "
            "Needed when several messages carry a file of that name.",
        ),
    ] = None,
    item_id: Annotated[
        str | None,
        typer.Option(
            "--item-id",
            help="The item_id that read gives for the message that carries the file. "
            "Use it in place of --message-offset.",
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    """Download a named attachment from a selected Outlook message."""
    _call(
        "download_attachment",
        {
            "message_id": message_id,
            "attachment_name": attachment_name,
            "destination": str(destination),
            "message_offset": message_offset,
            "item_id": item_id,
        },
        json_output,
        side_effect=True,
    )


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


_register_area(Area.SETTINGS)


@calendar_app.callback()
def calendar(
    ctx: typer.Context,
    json_output: Annotated[bool, typer.Option("--json", "-j")] = False,
):
    if ctx.invoked_subcommand is None:
        _call("calendar_view", {}, json_output)


@calendar_app.command("list")
def calendar_list(json_output: JsonOutput = False):
    """List visible events and controls in the current calendar view."""
    _call("calendar_view", {}, json_output)


@calendar_app.command("show")
def calendar_show(
    label: Annotated[
        str, typer.Argument(help="Exact event label from the calendar view.")
    ],
    title: Annotated[str, typer.Option("--title", help="Current appointment title.")],
    json_output: JsonOutput = False,
):
    """Read the selected appointment's current times and zones."""
    _call(
        "read_calendar_event", {"target": {"label": label, "title": title}}, json_output
    )


@calendar_app.command("update")
def calendar_update(
    label: Annotated[
        str, typer.Argument(help="Exact event label from the calendar view.")
    ],
    current_title: Annotated[str, typer.Option("--current-title")],
    title: Annotated[str, typer.Option("--title")],
    start: Annotated[
        str, typer.Option("--start", help="Local date and time (YYYY-MM-DD HH:MM).")
    ],
    end: Annotated[
        str, typer.Option("--end", help="Local date and time (YYYY-MM-DD HH:MM).")
    ],
    json_output: JsonOutput = False,
):
    """Update a personal Outlook appointment."""
    _call(
        "update_calendar_event",
        {
            "target": {"label": label, "title": current_title},
            "event": {"title": title, "start": start, "end": end},
        },
        json_output,
        side_effect=True,
    )


@calendar_app.command("delete")
def calendar_delete(
    label: Annotated[
        str, typer.Argument(help="Exact event label from the calendar view.")
    ],
    title: Annotated[str, typer.Option("--title", help="Current appointment title.")],
    json_output: JsonOutput = False,
):
    """Delete a selected personal Outlook appointment."""
    _call(
        "delete_calendar_event",
        {"target": {"label": label, "title": title}},
        json_output,
        side_effect=True,
    )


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


@people_app.callback()
def people_workspace(ctx: typer.Context, json_output: JsonOutput = False):
    if ctx.invoked_subcommand is None:
        _call("workspace", {"area": Area.PEOPLE.value}, json_output)


@people_app.command("list")
def contacts_list(json_output: JsonOutput = False):
    """List visible personal contacts."""
    _call("list_contacts", {}, json_output)


def _contact_fields(first_name: str, last_name: str | None, email: str | None) -> dict:
    return {
        key: value
        for key, value in {
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
        }.items()
        if value is not None
    }


@people_app.command("create")
def contact_create(
    first_name: Annotated[str, typer.Option("--first-name")],
    last_name: Annotated[str | None, typer.Option("--last-name")] = None,
    email: Annotated[str | None, typer.Option("--email")] = None,
    json_output: JsonOutput = False,
):
    """Create a personal Outlook contact."""
    _call(
        "create_contact",
        {"contact": _contact_fields(first_name, last_name, email)},
        json_output,
        side_effect=True,
    )


@people_app.command("update")
def contact_update(
    target: Annotated[str, typer.Argument(help="Exact contact name from people list.")],
    first_name: Annotated[str, typer.Option("--first-name")],
    last_name: Annotated[str | None, typer.Option("--last-name")] = None,
    email: Annotated[str | None, typer.Option("--email")] = None,
    json_output: JsonOutput = False,
):
    """Update the supplied fields on a personal contact."""
    _call(
        "update_contact",
        {"target": target, "contact": _contact_fields(first_name, last_name, email)},
        json_output,
        side_effect=True,
    )


@people_app.command("delete")
def contact_delete(target: str, json_output: JsonOutput = False):
    """Delete an exact personal contact from the contact list."""
    _call("delete_contact", {"target": target}, json_output, side_effect=True)


@tasks_app.callback()
def tasks_workspace(ctx: typer.Context, json_output: JsonOutput = False):
    if ctx.invoked_subcommand is None:
        _call("workspace", {"area": Area.TASKS.value}, json_output)


TaskList = Annotated[
    str | None, typer.Option("--list", help="Exact name of a visible To Do list.")
]


@tasks_app.command("list")
def tasks_list(list_name: TaskList = None, json_output: JsonOutput = False):
    """Show a To Do list and its visible task controls."""
    _call("list_tasks", {"list_name": list_name}, json_output)


@tasks_app.command("add")
def task_add(title: str, list_name: TaskList = None, json_output: JsonOutput = False):
    """Add a task to a To Do list."""
    _call(
        "create_task",
        {"title": title, "list_name": list_name},
        json_output,
        side_effect=True,
    )


@tasks_app.command("rename")
def task_rename(
    title: str,
    new_title: str,
    list_name: TaskList = None,
    json_output: JsonOutput = False,
):
    """Rename an existing To Do task."""
    _call(
        "rename_task",
        {"title": title, "new_title": new_title, "list_name": list_name},
        json_output,
        side_effect=True,
    )


def _register_task_completion(command: str, completed: bool) -> None:
    @tasks_app.command(
        command, help="Complete a task." if completed else "Reopen a completed task."
    )
    def change(title: str, list_name: TaskList = None, json_output: JsonOutput = False):
        _call(
            "set_task_completion",
            {"title": title, "completed": completed, "list_name": list_name},
            json_output,
            side_effect=True,
        )


_register_task_completion("complete", True)
_register_task_completion("reopen", False)


@tasks_app.command("delete")
def task_delete(
    title: str, list_name: TaskList = None, json_output: JsonOutput = False
):
    """Delete a selected To Do task."""
    _call(
        "delete_task",
        {"title": title, "list_name": list_name},
        json_output,
        side_effect=True,
    )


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
