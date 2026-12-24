"""Small presentation primitives shared by service-specific renderers."""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from shlex import quote
from typing import Any

from rich.console import Console
from rich.filesize import decimal
from rich.padding import Padding
from rich.table import Table
from rich.tree import Tree

_SINGAPORE = timezone(timedelta(hours=8))
Data = Mapping[str, Any]
Renderer = Callable[[Console, Data], None]


def label(name: str) -> str:
    words = name.replace("_", " ").split()
    abbreviations = {
        "id": "ID",
        "url": "URL",
        "au": "AU",
        "eta": "ETA",
        "poi": "POI",
        "lta": "LTA",
        "xml": "XML",
    }
    return " ".join(
        abbreviations.get(
            word.lower(), word.capitalize() if index == 0 else word.lower()
        )
        for index, word in enumerate(words)
    )


def value_at(data: Data, path: str):
    if path in data:
        return data[path]
    value: Any = data
    for part in path.split("."):
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    return value


def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(text(item) for item in value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def file_size(bytes_count: int | None) -> str | None:
    return decimal(bytes_count) if bytes_count is not None else None


# The narrowest a column of ordinary words is drawn before rows become blocks.
_NARROWEST = 14


def _whole(field: str) -> bool:
    """An identifier or address is of use only in one piece."""
    return field.split(".")[-1].split("_")[-1] in ("id", "url")


def _width(field: str, cells: Sequence[str]) -> int:
    words = [word for cell in (label(field), *cells) for word in cell.split() or [""]]
    longest = max(len(word) for word in words)
    return longest if _whole(field) else min(longest, _NARROWEST)


def table(console: Console, title: str, rows, fields: Sequence[str]) -> None:
    """Rows as a table, or as a block each where the terminal is too narrow for one."""
    rows = list(rows or [])
    if not rows:
        console.print(f"{title}: No results.")
        return
    fields = [
        field
        for field in fields
        if any(value_at(row, field) not in (None, "", [], {}) for row in rows)
    ]
    if not fields:
        console.print(f"{title}: No displayable results.")
        return
    columns = {field: [text(value_at(row, field)) for row in rows] for field in fields}
    widths = {field: _width(field, cells) for field, cells in columns.items()}
    names = {field: label(field.split(".")[-1]) for field in fields}
    if sum(widths.values()) + 3 * len(fields) + 1 > console.width:
        console.rule(title, style="bold")
        heading = next((field for field in fields if not _whole(field)), fields[0])
        for index in range(len(rows)):
            entry(console, columns[heading][index])
            for field in fields:
                cell = columns[field][index]
                if field == heading or not cell:
                    continue
                if _whole(field):
                    console.print(f"  {names[field]}: {cell}", soft_wrap=True)
                else:
                    console.print(Padding(f"{names[field]}: {cell}", (0, 0, 0, 2)))
        return
    result = Table(title=title)
    for field in fields:
        result.add_column(
            names[field],
            # Only the other columns shrink to fit.
            no_wrap=_whole(field),
            overflow="fold",
        )
    for cells in zip(*columns.values()):
        result.add_row(*cells)
    console.print(result)


def add_tree(branch: Tree, value) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if item is None or item == "" or item == [] or item == {}:
                continue
            if isinstance(item, (Mapping, list)):
                add_tree(branch.add(label(key)), item)
            else:
                branch.add(f"{label(key)}: {text(item)}")
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (Mapping, list)):
                title = next(
                    (
                        str(item[key])
                        for key in ("name", "title", "course_code", "id")
                        if isinstance(item, Mapping) and item.get(key)
                    ),
                    "•",
                )
                add_tree(branch.add(title), item)
            else:
                branch.add(text(item))
    else:
        branch.add(text(value))


def details(console: Console, title: str, data: Data, fields: Sequence[str]) -> None:
    selected = {field: value_at(data, field) for field in fields}
    selected = {
        key: value
        for key, value in selected.items()
        if value is not None and value != "" and value != [] and value != {}
    }
    if not selected:
        console.print(f"{title}: No details available.")
        return
    tree = Tree(title)
    add_tree(tree, selected)
    console.print(tree)


def notices(console: Console, data: Data) -> None:
    if data.get("complete") is False or data.get("truncated") is True:
        console.print("Results may be incomplete.")
    for issue in data.get("issues") or []:
        if isinstance(issue, Mapping):
            message = issue.get("message") or issue.get("reason") or issue.get("error")
            if message:
                console.print(f"Notice: {message}")
        elif issue:
            console.print(f"Notice: {text(issue)}")


def pagination(console: Console, data: Data) -> None:
    total = data.get("total_count")
    pagination_data = data.get("pagination")
    if total is None and isinstance(pagination_data, Mapping):
        total = pagination_data.get("total_elements")
        if total is None:
            total = pagination_data.get("complete_list_size")
    if total is not None:
        console.print(f"Total: {total}")
    next_offset = data.get("next_offset")
    if next_offset is not None:
        console.print(f"More results: --offset {next_offset}")
    elif data.get("has_more") is True:
        console.print("More results are available; use --offset.")
    elif data.get("next_page") is not None:
        console.print(f"More results: --page {data['next_page']}")
    elif data.get("has_next_page") is True:
        console.print("More results are available; use --page.")
    elif (
        isinstance(pagination_data, Mapping)
        and pagination_data.get("next_page") is not None
    ):
        console.print(f"More results: --page {pagination_data['next_page']}")
    elif (
        isinstance(pagination_data, Mapping)
        and pagination_data.get("next_offset") is not None
    ):
        console.print(f"More results: --offset {pagination_data['next_offset']}")
    elif isinstance(pagination_data, Mapping) and pagination_data.get(
        "resumption_token"
    ):
        token = quote(pagination_data["resumption_token"])
        mode = " --headers-only" if data.get("headers_only") else ""
        console.print(
            f"More results: --token {token}{mode}", markup=False, soft_wrap=True
        )
    notices(console, data)


def listing(title: str, key: str, fields: Sequence[str]) -> Renderer:
    def show(console: Console, data: Data) -> None:
        table(console, title, data.get(key), fields)
        pagination(console, data)

    return show


def detail(title: str, fields: Sequence[str], *, nested: str | None = None) -> Renderer:
    def show(console: Console, data: Data) -> None:
        record = data.get(nested) if nested else data
        details(console, title, record if isinstance(record, Mapping) else {}, fields)
        pagination(console, data)

    return show


def sections(
    title: str,
    key: str,
    *,
    heading: str = "title",
    body: str = "body",
    date: str | None = None,
) -> Renderer:
    def show(console: Console, data: Data) -> None:
        rows = data.get(key) or []
        if not rows:
            console.print(f"{title}: No results.")
        for row in rows:
            console.rule(text(row.get(heading) or title), style="bold")
            if date and row.get(date):
                console.print(f"{label(date)}: {clock(row[date])} (Singapore time)")
            if row.get(body):
                console.print(text(row[body]), markup=False)
        pagination(console, data)

    return show


def auth_status(console: Console, data: Data) -> None:
    method = data.get("authentication_method")
    methods = {
        "browser_cookie": "Browser session",
        "environment_cookie": "Supplied session cookie",
        "sso": "NTU single sign-on",
    }
    if isinstance(method, str):
        method = methods.get(method, method)
    details(
        console,
        "Authentication",
        {**data, "authentication_method": method},
        (
            "session_verified",
            "authentication_method",
            "credential_error",
            "credentials_configured",
        ),
    )


action = detail(
    "Result", ("outcome", "message", "verified", "resource_id", "references")
)


def download(console, data):
    details(
        console,
        "Download",
        {"path": data.get("path"), "size": file_size(data.get("bytes_written"))},
        ("path", "size"),
    )


def entry(console: Console, title, *lines, url: str | None = None) -> None:
    """One result as a heading with indented lines, for text too long for a table."""
    console.print(text(title) or "Untitled", style="bold")
    for line in lines:
        if line:
            console.print(Padding(text(line), (0, 0, 0, 2)))
    if url:
        # An address broken over two lines cannot be opened or copied.
        console.print("  " + url, soft_wrap=True)


def file_text(console: Console, data: Data) -> None:
    console.rule(text(data.get("name") or "File"), style="bold")
    if data.get("total_pages"):
        console.print(f"Read {data.get('pages_read')} of {data['total_pages']} pages.")
    console.print(data.get("text") or "No text was found.")
    if data.get("truncated"):
        console.print("The text was limited by the requested page or character count.")


def clock(value: str | None) -> str:
    """An ISO 8601 time as the date and time in Singapore."""
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if moment.tzinfo is not None:
        moment = moment.astimezone(_SINGAPORE)
    return moment.strftime("%Y-%m-%d %H:%M")


def span(start: str | None, end: str | None) -> str:
    return " to ".join(clock(value) for value in (start, end) if value)
