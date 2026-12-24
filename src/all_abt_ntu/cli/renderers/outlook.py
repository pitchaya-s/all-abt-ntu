"""Terminal views for Outlook commands."""

from shlex import quote

from .common import entry, table, text

_WHO = (("sender", "From"), ("to", "To"), ("cc", "Cc"), ("received", "Received"))


_MARKS = (
    ("unread", "Unread"),
    ("draft", "Draft"),
    ("pinned", "Pinned"),
    ("flagged", "Flagged"),
    ("has_attachments", "Has attachments"),
)


def messages(console, data):
    rows = data["messages"]
    total = data["total_in_view"]
    count = f"{len(rows)} of {total} rows" if total is not None else f"{len(rows)} rows"
    coverage = "complete" if data["complete"] else "partial"
    unread = data["inbox_unread_count"]
    if unread is not None:
        coverage += f", {unread} unread in Inbox"
    view = data["view"]
    if data.get("filter", "all") != "all":
        view += f", {data['filter']} only"
    console.print(f"Outlook mail ({view}, {count}, {coverage})")
    for row in rows:
        who = row.get("sender") or (
            f"To: {row['recipients']}" if row.get("recipients") else None
        )
        # Outlook does not always say which part of a row is which.
        known = who or row.get("subject")
        entry(
            console,
            row.get("subject") or who or "Message",
            " · ".join(
                part
                for part in (
                    who if row.get("subject") else None,
                    row.get("received"),
                    *(name for key, name in _MARKS if row.get(key)),
                )
                if part
            ),
            row.get("preview")
            if known
            else "\n".join(row.get("display_lines") or [])
            or row.get("accessible_label"),
        )
        if row.get("message_id"):
            console.print(f"  ID: {row['message_id']}", soft_wrap=True)
    if data.get("next_cursor"):
        console.print(
            f"More rows follow. Continue with --cursor {quote(data['next_cursor'])}",
            soft_wrap=True,
        )


def folders(console, data):
    table(
        console,
        "Outlook folders",
        data.get("folders"),
        ("path", "item_count", "unread_count", "selected"),
    )


def conversation(console, data):
    console.rule(text(data.get("subject") or "Conversation"), style="bold")
    first = data.get("message_offset") or 0
    messages = data.get("messages") or []
    total = data.get("message_count")
    for number, message in enumerate(messages, first):
        if total != 1 or len(messages) > 1:
            of = f" of {total}" if total is not None else ""
            console.rule(f"Message {number + 1}{of}")
        for key, name in _WHO:
            if message.get(key):
                console.print(f"{name}: {text(message[key])}")
        if message.get("automatic_reply"):
            console.print("This is an automatic reply.")
        console.print()
        console.print(message.get("body") or "No text was shown.")
        if message.get("next_body_offset") is not None:
            console.print(
                "This message continues: "
                f"--message-offset {number} --body-offset {message['next_body_offset']}"
            )
        for file in message.get("attachments") or []:
            size = f" ({file['size']})" if file.get("size") else ""
            console.print(f"Attachment: {file['name']}{size}")
        for link in message.get("links") or []:
            console.print(
                f"Link: {link.get('text') or ''} {link['url']}", soft_wrap=True
            )
        if message.get("item_id") and message.get("attachments"):
            console.print(f"Item ID: {message['item_id']}", soft_wrap=True)
    if data.get("undisplayed_messages"):
        console.print(
            f"Notice: Outlook did not show {data['undisplayed_messages']} more message(s); read the conversation again."
        )
    if data.get("next_message_offset") is not None:
        console.print(f"More messages: --message-offset {data['next_message_offset']}")
    if data.get("time_zone"):
        console.print(f"Times: {data['time_zone']}")


def workspace(console, data):
    console.rule(f"Outlook {data.get('area')}", style="bold")
    if data.get("text"):
        console.print(data["text"])
    if data.get("file_saved"):
        console.print(f"Saved: {data['file_saved']}", soft_wrap=True)
    controls = data.get("controls") or []
    if controls:
        table(console, "Controls", controls, ("role", "name", "occurrence"))
    if data.get("next_controls_offset") is not None:
        console.print(
            f"More controls: --controls-offset {data['next_controls_offset']}"
        )


def event(console, data):
    appointment = data.get("event") or {}
    entry(
        console,
        appointment.get("title"),
        f"Starts: {text(appointment.get('start'))} {data.get('start_zone')}",
        f"Ends: {text(appointment.get('end'))} {data.get('end_zone')}",
    )


def contacts(console, data):
    names = data.get("contacts") or []
    if not names:
        console.print("Contacts: No results.")
    for name in names:
        console.print(name)
