"""Turn SharePoint REST and page-body responses into the intranet models."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

from . import scope
from .models import (
    CountedValue,
    IntranetError,
    DocumentEntry,
    EService,
    IntranetEvent,
    IntranetSite,
    Link,
    NavigationItem,
    PageEntry,
    ResultKind,
    SearchHit,
)

SINGAPORE = timezone(timedelta(hours=8))
KINDS: dict[ResultKind, str] = {
    "page": "STS_ListItem_WebPageLibrary",
    "document": "STS_ListItem_DocumentLibrary",
    "event": "STS_ListItem_Events",
    "site": "STS_Web",
}
_KIND_OF: dict[str, ResultKind] = {value: key for key, value in KINDS.items()}
_HIGHLIGHT = re.compile(r"</?c\d+>|<ddd/>")
_SPACE = re.compile("[ \t\u00a0\u200b]+")
_BLANKS = re.compile(r"\n{3,}")


def clean(value: Any) -> str:
    """Plain text of a field that may hold markup, a zero-width space or None."""
    if not isinstance(value, str):
        return ""
    return _SPACE.sub(" ", html_text(value)[0] if "<" in value else value).strip()


def public_url(value: str | None, *, base: str = scope.SITE_PATH) -> str | None:
    """An absolute https address for an intranet path, or the text as listed."""
    if not value or not isinstance(value, str):
        return None
    value = value.strip()
    if value.startswith("http://linkless.header"):
        return None
    if value.startswith("/") and not value.startswith("//"):
        try:
            return scope.absolute(scope.server_path(value, relative_to=base))
        except IntranetError:  # a path outside the intranet stays as text
            return "https://" + scope.HOST + value
    return value


# ---- HTML to text -----------------------------------------------------------

_BLOCKS = {
    "p", "div", "section", "article", "ul", "ol", "table", "tr", "br", "h1", "h2",
    "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "hr",
}  # fmt: skip
# Their start already begins a new line; ending one too would leave a blank line.
_OPENS_ONLY = {"li", "tr", "br", "hr"}
_SKIP = {"script", "style", "noscript", "svg", "template"}


class _Text(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.parts: list[str] = []
        self.links: list[Link] = []
        self._skip = 0
        self._href: str | None = None
        self._label: list[str] = []
        self.web_parts: list[dict] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        data = attributes.get("data-sp-webpartdata")
        if data:
            try:
                self.web_parts.append(json.loads(data))
            except ValueError:
                pass
        if tag in _SKIP:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in _BLOCKS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")
        if re.fullmatch(r"h[1-6]", tag):
            self.parts.append("#" * int(tag[1]) + " ")
        if tag in ("td", "th"):
            self.parts.append(" | ")
        if tag == "a" and attributes.get("href"):
            self._href = attributes["href"]
            self._label = []

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip:
            self._skip -= 1
            return
        if self._skip:
            return
        if tag == "a" and self._href is not None:
            label = _SPACE.sub(" ", "".join(self._label)).strip()
            url = _link(self._href, self.base)
            if url and label:
                self.links.append(Link(title=label, url=url))
            self._href = None
        if tag in _BLOCKS and tag not in _OPENS_ONLY:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        self.parts.append(data)
        if self._href is not None:
            self._label.append(data)


def _link(href: str, base: str) -> str | None:
    href = href.strip()
    if not href or href.startswith(("#", "javascript:", "data:")):
        return None
    if href.startswith("//"):
        return None
    if href.startswith("/"):
        return public_url(href, base=base)
    if urlsplit(href).scheme in ("http", "https", "mailto", "tel"):
        return href
    return None


def html_text(
    markup: str, *, base: str = scope.SITE_PATH
) -> tuple[str, list[Link], list[dict]]:
    parser = _Text(base)
    parser.feed(markup)
    parser.close()
    text = "".join(parser.parts)
    text = "\n".join(_SPACE.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANKS.sub("\n\n", text).strip(), parser.links, parser.web_parts


# ---- page bodies ------------------------------------------------------------


def _items(
    processed: dict,
) -> tuple[str | None, list[tuple[str, str | None]], list[str]]:
    """Title, (label, address) items and loose text of one web part's content."""
    texts = processed.get("searchablePlainTexts") or {}
    links = processed.get("links") or {}
    title = texts.get("title")
    indexes = sorted(
        {
            int(m.group(1))
            for key in (*texts, *links)
            if (m := re.match(r"items\[(\d+)]", key))
        }
    )
    pairs = []
    for index in indexes:
        label = texts.get(f"items[{index}].title") or texts.get(
            f"items[{index}].description"
        )
        address = links.get(f"items[{index}].sourceItem.url") or links.get(
            f"items[{index}].url"
        )
        pairs.append((label or "", address))
    loose = [
        value
        for key, value in texts.items()
        if key != "title" and not key.startswith("items[") and isinstance(value, str)
    ]
    loose += [
        v for v in (processed.get("htmlStrings") or {}).values() if isinstance(v, str)
    ]
    return title, pairs, loose


def _web_part(data: dict, base: str, text: list[str], links: list[Link]) -> None:
    title, pairs, loose = _items(data.get("serverProcessedContent") or {})
    lines = [f"## {clean(title)}"] if clean(title) else []
    for value in loose:
        body, found, _ = (
            html_text(value, base=base) if "<" in value else (clean(value), [], [])
        )
        if body:
            lines.append(body)
        links.extend(found)
    for label, address in pairs:
        url = _link(address, base) if address else None
        label = clean(label)
        if label and url:
            lines.append(f"- [{label}]({url})")
            links.append(Link(title=label, url=url))
        elif label:
            lines.append(f"- {label}")
    if lines:
        text.append("\n".join(lines))


def page_body(
    canvas: str | None, wiki: str | None, *, base: str
) -> tuple[str, list[Link]]:
    """The readable text and the links of a page, from either of its two formats."""
    text: list[str] = []
    links: list[Link] = []
    if canvas and canvas.lstrip().startswith("["):
        try:
            controls = json.loads(canvas)
        except ValueError:
            controls = []
        for control in controls:
            if not isinstance(control, dict):
                continue
            if control.get("controlType") == 4 and control.get("innerHTML"):
                body, found, _ = html_text(control["innerHTML"], base=base)
                if body:
                    text.append(body)
                links.extend(found)
            elif isinstance(control.get("webPartData"), dict):
                _web_part(control["webPartData"], base, text, links)
    else:
        markup = canvas or wiki or ""
        body, found, web_parts = html_text(markup, base=base)
        if body:
            text.append(body)
        links.extend(found)
        for data in web_parts:
            # Quick links keep their addresses in the web part's data, not in the page.
            _, pairs, _ = _items(data.get("serverProcessedContent") or {})
            for label, address in pairs:
                url = _link(address, base) if address else None
                if url and clean(label):
                    links.append(Link(title=clean(label), url=url))
    seen: set[str] = set()
    unique = []
    for link in links:
        if link.url not in seen:
            seen.add(link.url)
            unique.append(link)
    return "\n\n".join(text).strip(), unique


# ---- search -----------------------------------------------------------------


def _row(row: dict) -> dict:
    return {cell["Key"]: cell["Value"] for cell in row["Cells"]}


def search_table(data: dict) -> tuple[list[dict], int]:
    result = data["PrimaryQueryResult"]["RelevantResults"]
    rows = [_row(row) for row in result["Table"]["Rows"]]
    return rows, int(result.get("TotalRowsIncludingDuplicates") or result["TotalRows"])


def search_hit(cell: dict) -> SearchHit | None:
    """One result, or None when its address is not part of the Student Intranet."""
    try:
        path = scope.server_path(cell.get("Path") or "")
    except IntranetError:
        return None
    kind = _KIND_OF.get(cell.get("contentclass") or "", "other")
    summary = cell.get("HitHighlightedSummary") or cell.get("Description") or ""
    return SearchHit(
        title=clean(cell.get("Title")) or path.rsplit("/", 1)[-1],
        url=_with_query(cell["Path"], path),
        kind=kind,
        file_type=(cell.get("FileType") or None),
        site=clean(cell.get("SiteTitle")) or None,
        modified=utc(cell.get("LastModifiedTime")),
        snippet=clean(_HIGHLIGHT.sub("", summary))[:400],
    )


def _with_query(original: str, path: str) -> str:
    # A list item's address needs its ?ID=... to open the right item.
    query = urlsplit(original).query
    base = scope.absolute(path)
    return base + "?" + query if query else base


def site_of(cell: dict) -> IntranetSite | None:
    try:
        path = scope.server_path(cell.get("Path") or "")
    except IntranetError:
        return None
    return IntranetSite(
        title=clean(cell.get("Title")) or path, url=scope.absolute(path), path=path
    )


def refiner_counts(data: dict, name: str) -> list[CountedValue]:
    refiners = (data["PrimaryQueryResult"].get("RefinementResults") or {}).get(
        "Refiners"
    ) or []
    for refiner in refiners:
        if refiner["Name"] == name:
            return [
                CountedValue(
                    value=entry["RefinementName"], count=int(entry["RefinementCount"])
                )
                for entry in refiner["Entries"]
            ]
    return []


# ---- lists ------------------------------------------------------------------


def _choices(value: Any) -> list[str]:
    if isinstance(value, list):
        return [clean(item) for item in value if clean(item)]
    return [clean(value)] if clean(value) else []


def _text_or_none(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def eservice(item: dict) -> EService:
    return EService(
        id=int(item["ID"]),
        name=clean(item.get("field_2")),
        description=clean(item.get("field_3")),
        url=_text_or_none(item.get("field_4")),
        categories=_choices(item.get("field_1")),
        schools=_choices(item.get("field_5")),
        offices=_choices(item.get("field_6")),
    )


def navigation(nodes: list[dict]) -> list[NavigationItem]:
    return [
        NavigationItem(
            title=clean(node.get("Title")),
            url=public_url(node.get("Url")),
            children=navigation(node.get("Children") or []),
        )
        for node in nodes
        if clean(node.get("Title")) and not node.get("IsDeleted")
    ]


def _timestamp(value: str | None, naive_zone: timezone) -> datetime | None:
    if not isinstance(value, str) or len(value) < 19:
        return None
    try:
        # Search timestamps can have seven fractional digits, which Python 3.10
        # does not accept. The output uses whole seconds or minutes.
        whole_seconds = re.sub(r"(?<=:\d{2})[.,]\d+", "", value, count=1)
        parsed = datetime.fromisoformat(whole_seconds.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=naive_zone)


def utc(value: str | None) -> str | None:
    """Convert a SharePoint modification time to UTC."""
    # List items can omit the offset and use the site's Singapore time.
    parsed = _timestamp(value, SINGAPORE)
    if parsed is None:
        return None
    return (
        parsed.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def page_entry(item: dict) -> PageEntry | None:
    reference = item.get("FileRef")
    if not reference:
        return None
    folder = item.get("FileSystemObjectType") == 1
    path = unquote(reference)
    if not scope.within(path):
        return None
    return PageEntry(
        title=clean(item.get("Title")) or None,
        url=scope.absolute(path),
        kind="folder" if folder else "page",
        modified=utc(item.get("Modified")),
    )


def folder_entries(data: dict) -> tuple[list[DocumentEntry], list[DocumentEntry]]:
    folders = [
        DocumentEntry(
            name=entry["Name"],
            url=scope.absolute(entry["ServerRelativeUrl"]),
            kind="folder",
            size_bytes=None,
            modified=utc(entry.get("TimeLastModified")),
            item_count=entry.get("ItemCount"),
        )
        for entry in data.get("Folders") or []
        if entry.get("Name") != "Forms"
        and scope.within(entry.get("ServerRelativeUrl", ""))
    ]
    files = [
        DocumentEntry(
            name=entry["Name"],
            url=scope.absolute(entry["ServerRelativeUrl"]),
            kind="file",
            size_bytes=int(entry["Length"])
            if str(entry.get("Length", "")).isdigit()
            else None,
            modified=utc(entry.get("TimeLastModified")),
            item_count=None,
        )
        for entry in data.get("Files") or []
        if scope.within(entry.get("ServerRelativeUrl", ""))
    ]
    return folders, files


def singapore(value: str | None) -> str | None:
    moment = _timestamp(value, timezone.utc)
    return (
        moment.astimezone(SINGAPORE).isoformat(timespec="minutes") if moment else None
    )


def event(item: dict, site_title: str, list_path: str) -> IntranetEvent | None:
    start = singapore(item.get("EventDate"))
    if start is None or not clean(item.get("Title")):
        return None
    identifier = item.get("ID") or item.get("Id")
    address = scope.absolute(f"{list_path}/DispForm.aspx")
    return IntranetEvent(
        title=clean(item["Title"]),
        start=start,
        end=singapore(item.get("EndDate")),
        all_day=bool(item.get("fAllDayEvent")),
        location=clean(item.get("Location")) or None,
        description=clean(item.get("Description"))[:600],
        site=site_title,
        url=f"{address}?ID={identifier}" if identifier else address,
    )
