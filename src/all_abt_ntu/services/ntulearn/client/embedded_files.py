"""Blackboard Ultra Document file links and their public attachment metadata."""

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from mimetypes import guess_extension
from pathlib import PurePath
from urllib.parse import urlsplit

from ..models import Attachment, LearnError
from .browser_cookies import NTULEARN_HOST

DOCUMENT = "resource/x-bb-document"
_FILE_KEY = r"[0-9]{1,20}_[0-9]{1,20}"
EMBEDDED_ID = re.compile(rf"webdav-{_FILE_KEY}")
_FILE_PATH = re.compile(
    rf"/bbcswebdav/pid-(?P<document>[0-9]{{1,20}})-dt-content-rid-"
    rf"(?P<file>{_FILE_KEY})/xid-(?P=file)"
)


@dataclass(frozen=True, slots=True)
class EmbeddedFile:
    attachment: Attachment
    path: str = field(repr=False)


def _file_link(href: str):
    if "\\" in href or any(ord(char) <= 32 or ord(char) == 127 for char in href):
        return None
    try:
        url = urlsplit(href)
    except ValueError:
        return None
    if url.fragment or "#" in href or not url.query:
        return None
    if url.scheme or url.netloc:
        if url.scheme != "https" or url.netloc.lower() != NTULEARN_HOST:
            return None
    elif not href.startswith("/bbcswebdav/"):
        return None
    match = _FILE_PATH.fullmatch(url.path)
    if match is None:
        return None
    return match, f"{url.path}?{url.query}"


def is_embedded_download_path(path: str) -> bool:
    return path.startswith("/bbcswebdav/") and _file_link(path) is not None


def _filename(value):
    if not isinstance(value, str):
        return None
    name = value.strip()
    if (
        0 < len(name) <= 255
        and name not in {".", ".."}
        and not re.search(r"[/\\\x00-\x1f\x7f]", name)
    ):
        return name
    return None


class _FileLinks(HTMLParser):
    def __init__(self, content_id):
        super().__init__()
        self.content_id = content_id
        self.files: dict[str, EmbeddedFile] = {}
        self.link = None
        self.label: list[str] = []
        self.ignored = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored = True
        if tag != "a" or self.ignored:
            return
        self.handle_endtag("a")
        attributes = dict(attrs)
        link = _file_link(attributes.get("href") or "")
        if link is None:
            return
        match, path = link
        if not re.fullmatch(rf"_{match['document']}_[0-9]+", self.content_id):
            return
        try:
            metadata = json.loads(attributes.get("data-bbfile") or "{}")
        except (ValueError, RecursionError):
            metadata = {}
        self.link = (
            f"webdav-{match['file']}",
            path,
            metadata if isinstance(metadata, dict) else {},
        )

    def handle_data(self, data):
        if self.link is not None and not self.ignored:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = False
        if tag != "a" or self.link is None:
            return
        file_id, path, metadata = self.link
        mime = metadata.get("mimeType")
        if not isinstance(mime, str) or not re.fullmatch(
            r"[\w.+-]{1,64}/[\w.+-]{1,64}", mime, re.ASCII
        ):
            mime = None
        names = [
            name
            for value in (
                metadata.get("linkName"),
                metadata.get("displayName"),
                "".join(self.label),
            )
            if (name := _filename(value)) is not None
        ]
        name = next((name for name in names if PurePath(name).suffix), None)
        if name is None:
            extension = (guess_extension(mime) or "") if mime else ""
            name = (names[0] if names else f"attachment-{file_id}") + extension
        attachment = Attachment(id=file_id, file_name=name, mime_type=mime)
        self.files.setdefault(file_id, EmbeddedFile(attachment, path))
        self.link = None
        self.label.clear()


def embedded_files(record, content_id: str) -> list[EmbeddedFile]:
    body = record.get("body")
    if body is None:
        return []
    if not isinstance(body, str):
        raise LearnError("NTULearn returned an unexpected Ultra Document body.")
    parser = _FileLinks(content_id)
    parser.feed(body)
    parser.close()
    parser.handle_endtag("a")
    return list(parser.files.values())
