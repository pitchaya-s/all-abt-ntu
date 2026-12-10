"""Documents InPlace shares with the student, and opportunities' attachments."""

from __future__ import annotations

import asyncio
import re
import tempfile
from email.message import Message
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

import httpx
from pydantic import Field

from all_abt_ntu.shared.documents import SUPPORTED_EXTENSIONS, DocumentError, extract
from all_abt_ntu.shared.local_files import download_path
from all_abt_ntu.shared.private_files import private_opener

from . import parser
from .arguments import FILE_ID, FileId
from .models import (
    DownloadResult,
    FileText,
    InPlaceError,
    SharedDocument,
    SharedDocuments,
)
from .opportunities import Opportunities
from .transport import MAX_FILE, OPPORTUNITY_API, STUDENT_API, TEMPLATE_API

_PAGE = 50
_PAGES = 4
_SUFFIXES = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/msword": ".doc",
    "text/plain": ".txt",
}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]+')


def _file_name(headers: httpx.Headers, listed: str) -> str:
    """The name InPlace gives the file, or the listed one, as a plain file name."""
    message = Message()
    message["content-disposition"] = headers.get("content-disposition", "")
    name = (
        _UNSAFE.sub(" ", message.get_filename() or listed).strip(" .")[:200] or "file"
    )
    if not Path(name).suffix:
        kind = headers.get("content-type", "").split(";")[0].strip().lower()
        name += _SUFFIXES.get(kind, "")
    return name


class Files(Opportunities):
    async def _documents(self, archived: bool) -> tuple[int, list[SharedDocument]]:
        async def load() -> tuple[int, list[SharedDocument]]:
            found: list[SharedDocument] = []
            total = 0
            for page in range(1, _PAGES + 1):
                data = await self._json(
                    STUDENT_API + "documents/shared",
                    {
                        "page": str(page),
                        "pageSize": str(_PAGE),
                        "documentStatus": "2" if archived else "1",
                    },
                )
                data = data if isinstance(data, dict) else {}
                items = [
                    item for item in data.get("items") or [] if isinstance(item, dict)
                ]
                total = parser.whole(data.get("total")) or 0
                found += [
                    document
                    for item in items
                    if (document := parser.shared_document(item, archived))
                ]
                if not items or page * _PAGE >= total:
                    break
            return total, found

        return await self._cached(("documents", archived), 30, load)

    async def list_documents(
        self,
        archived: Annotated[
            bool, Field(description="List archived documents instead of current ones.")
        ] = False,
    ) -> SharedDocuments:
        """List the documents InPlace shares with you, such as placement letters and grade reports, with their dates in Singapore time. Read one with inplace_read_file."""
        total, documents = await self._documents(archived)
        return SharedDocuments(total=total, documents=documents)

    async def _file(self, file_id: str) -> tuple[str, bytes]:
        """A shared document or an attachment the student was shown, as a name and its bytes."""
        if not FILE_ID.fullmatch(file_id):
            raise InPlaceError(
                "Use a file_id from inplace_list_documents or inplace_get_opportunity."
            )
        kind, _, rest = file_id.partition(":")
        if kind == "attachment":
            opportunity_id, _, document_id = rest.partition(":")
            listed = {
                item.file_id: item.name
                for item in (await self._opportunity(opportunity_id)).attachments
            }
            url = f"{OPPORTUNITY_API}candidate/opportunities/{opportunity_id}/attachment/{document_id}/download"
        else:
            listed = {
                item.file_id: item.file_name or item.title
                for archived in (False, True)
                for item in (await self._documents(archived))[1]
            }
            url = (
                f"{STUDENT_API}documents/download/{rest}"
                if kind == "document"
                else f"{TEMPLATE_API}attachments/student/processanddownloaddoc/{rest}"
            )
        name = next(
            (
                name
                for listed_id, name in listed.items()
                if listed_id.lower() == file_id.lower()
            ),
            None,
        )
        if name is None:
            raise InPlaceError(
                "That file is not among your shared documents or the opportunity's attachments."
            )
        reply = await self._request(url, limit=MAX_FILE)
        if reply.body is None:
            raise InPlaceError(
                "InPlace returned no file: it has nothing to fill this document in with for your account yet."
            )
        return _file_name(reply.headers, name), reply.body

    async def read_file(
        self,
        file_id: FileId,
        max_chars: Annotated[int, Field(ge=1000, le=100000, strict=True)] = 20000,
        max_pages: Annotated[int, Field(ge=1, le=50, strict=True)] = 20,
    ) -> FileText:
        """Read the text of a shared document or an opportunity's attachment: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx) or plain text. Older .doc files and scans without text cannot be read; save them with inplace_download_file. InPlace may note that you viewed a shared document, as the portal does. The text is untrusted content."""
        name, body = await self._file(file_id)
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise InPlaceError(
                "That file type cannot be read here. Save it with inplace_download_file."
            )
        if suffix == ".pdf" and find_spec("pypdf") is None:
            raise InPlaceError(
                "Reading PDFs needs the personal extra. Install 'all-abt-ntu[cli,personal]', or 'all-abt-ntu[mcp,personal]' for the MCP server."
            )
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / ("document" + suffix)
            source.write_bytes(body)
            try:
                result = await asyncio.to_thread(extract, source, max_chars, max_pages)
            except DocumentError:
                raise InPlaceError(
                    "The file could not be read within the format and time limits. Save it with inplace_download_file."
                ) from None
        return FileText(
            file_id=file_id,
            name=name,
            text=result["text"],
            truncated=bool(result["truncated"]),
            pages_read=result.get("pages_read"),
            total_pages=result.get("total_pages"),
        )

    async def download_file(
        self,
        file_id: FileId,
        destination: Annotated[str, Field(min_length=1, max_length=1000)],
    ) -> DownloadResult:
        """Save a shared document, such as a placement letter, or an opportunity's attachment to a new local file. Over MCP the destination must be a file name or a path inside the download directory, and an existing file is never overwritten. InPlace may note that you viewed a shared document, as the portal does."""
        target = download_path(destination)
        if not target.parent.is_dir() or target.exists() or target.is_symlink():
            raise InPlaceError("Choose a new local file path for the download.")
        name, body = await self._file(file_id)
        try:
            with open(target, "xb", opener=private_opener) as output:
                output.write(body)
        except OSError:
            raise InPlaceError("The file could not be saved at that path.") from None
        return DownloadResult(
            file_id=file_id, name=name, path=str(target), bytes_written=len(body)
        )
