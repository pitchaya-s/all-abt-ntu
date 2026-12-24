"""Terminal views for Student Intranet commands."""

from shlex import quote

from rich.tree import Tree

from .common import (
    clock,
    entry,
    file_size,
    file_text,
    notices,
    pagination,
    span,
    table,
    text,
)
from .common import download as download

read = file_text


def _joined(*parts):
    return " · ".join(part for part in parts if part)


def _changed(item):
    return f"changed {clock(item['modified'])[:10]}" if item.get("modified") else None


def search(console, data):
    rows = data.get("results") or []
    if not rows:
        console.print("Intranet search: No results.")
    for row in rows:
        entry(
            console,
            row.get("title"),
            _joined(row.get("kind"), row.get("site"), _changed(row)),
            row.get("snippet"),
            url=row.get("url"),
        )
    console.print(f"Total: {data.get('total', 0)}")
    if data.get("next_start") is not None:
        console.print(f"More results: --start {data['next_start']}")


def filters(console, data):
    table(console, "Sites", data.get("sites"), ("title", "path"))
    table(console, "File types", data.get("file_types"), ("value", "count"))
    for key, name in (
        ("kinds", "Kinds"),
        ("eservice_categories", "E-Services categories"),
        ("eservice_schools", "E-Services schools"),
        ("eservice_offices", "E-Services offices"),
    ):
        console.print(f"{name}: {text(data.get(key))}")


def sites(console, data):
    table(console, "Sites", data.get("sites"), ("title", "path"))
    console.print(f"Total: {data.get('total', 0)}")


def eservices(console, data):
    rows = data.get("services") or []
    if not rows:
        console.print("E-Services: No results.")
    for row in rows:
        entry(
            console,
            row.get("name"),
            row.get("description"),
            _joined(
                text(row.get("categories")),
                text(row.get("schools")),
                text(row.get("offices")),
            ),
            url=row.get("url"),
        )
    console.print(f"Matches: {data.get('matched', 0)} of {data.get('total', 0)}")
    pagination(console, data)


def navigation(console, data):
    def add(parent, items):
        for item in items:
            label = text(item.get("title"))
            if item.get("url"):
                label += f" — {item['url']}"
            add(parent.add(label), item.get("children") or [])

    for key in ("top", "side"):
        tree = Tree(f"{key.capitalize()} menu")
        add(tree, data.get(key) or [])
        console.print(tree)


def pages(console, data):
    rows = data.get("pages") or []
    if not rows:
        console.print("Pages: No results.")
    for row in rows:
        kind = "folder" if row.get("kind") == "folder" else None
        entry(
            console,
            row.get("title"),
            _joined(kind, _changed(row)),
            url=row.get("url"),
        )
    if data.get("next_cursor"):
        console.print(
            f"More results: --cursor {quote(data['next_cursor'])}", soft_wrap=True
        )


def documents(console, data):
    rows = [*(data.get("folders") or []), *(data.get("files") or [])]
    if data.get("folder"):
        console.print(f"Folder: {data['folder']}", soft_wrap=True)
    if not rows:
        console.print("Documents: No results.")
    for row in rows:
        count = row.get("item_count")
        entry(
            console,
            row.get("name"),
            _joined(
                "folder" if row.get("kind") == "folder" else None,
                f"{count} item{'' if count == 1 else 's'}"
                if count is not None
                else None,
                file_size(row.get("size_bytes")),
                _changed(row),
            ),
            url=row.get("url"),
        )
    console.print(f"Total: {data.get('total', 0)}")
    notices(console, data)


def page(console, data):
    entry(console, data.get("title"), _changed(data), url=data.get("url"))
    console.print(data.get("text") or "The page has no text.")
    if data.get("links"):
        console.rule("Links")
        for link in data["links"]:
            console.print(f"{link.get('title')}: {link.get('url')}", soft_wrap=True)
    if data.get("truncated"):
        console.print("The text or the links were limited.")


def events(console, data):
    rows = data.get("events") or []
    if not rows:
        console.print("Events: No results.")
    for row in rows:
        entry(
            console,
            row.get("title"),
            span(row.get("start"), row.get("end"))
            + (" (all day)" if row.get("all_day") else ""),
            _joined(row.get("site"), row.get("location")),
            row.get("description"),
            url=row.get("url"),
        )
    if data.get("truncated"):
        console.print("More events match; raise --limit or choose a later start date.")
    if data.get("sites_failed"):
        console.print(
            f"Notice: {data['sites_failed']} site(s) could not be read, so events may be missing."
        )
