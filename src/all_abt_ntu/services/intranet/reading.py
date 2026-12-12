"""Reading and saving pages and files of the Student Intranet."""

from __future__ import annotations

import asyncio
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

import anyio
from pydantic import Field

from all_abt_ntu.shared.documents import (
    SUPPORTED_EXTENSIONS,
    DocumentError,
    extract_bytes,
)
from all_abt_ntu.shared.local_files import download_path, write_download
from all_abt_ntu.shared.microsoft.sharepoint import MAX_FILE_BYTES as _MAX_FILE

from . import parser, scope
from .models import (
    DocumentText,
    DownloadResult,
    IntranetError,
    PageContent,
)
from .transport import SharePoint


class Reading(SharePoint):
    async def read_page(
        self,
        url: Annotated[
            str,
            Field(
                min_length=1,
                max_length=1000,
                description="A page address from search or a listing.",
            ),
        ],
        max_chars: Annotated[int, Field(ge=1000, le=60000, strict=True)] = 20000,
    ) -> PageContent:
        """Read an intranet page: its title, date, text and links. Quick-link sections appear as lists of titles with their addresses. Parts a page draws with its own scripts, such as live event lists, are not included; use intranet_list_events for those."""
        path = scope.server_path(url)
        if not path.lower().endswith(".aspx"):
            raise IntranetError(
                "That is not a page. Open files with intranet_read_document."
            )
        revision = await self._account_revision()
        data = await self._json(
            await self._web_of(path),
            f"web/GetFileByServerRelativeUrl('{scope.literal(path)}')/ListItemAllFields",
            {"$select": "Title,CanvasContent1,WikiField,Modified"},
            revision=revision,
        )
        text, links = parser.page_body(
            data.get("CanvasContent1"), data.get("WikiField"), base=scope.SITE_PATH
        )
        truncated = len(text) > max_chars
        return PageContent(
            title=parser.clean(data.get("Title")) or None,
            url=scope.absolute(path),
            modified=parser.utc(data.get("Modified")),
            text=text[:max_chars],
            links=links[:200],
            truncated=truncated or len(links) > 200,
        )

    async def _file(self, url: str, limit: int) -> tuple[str, bytes]:
        path = scope.server_path(url)
        name = path.rsplit("/", 1)[-1]
        if path.lower().endswith(".aspx") or "." not in name:
            raise IntranetError("That is a page or a folder, not a file.")
        revision = await self._account_revision()
        web = await self._web_of(path)
        body = await self._get(
            self._api_url(
                web, f"web/GetFileByServerRelativeUrl('{scope.literal(path)}')/$value"
            ),
            limit=limit,
            revision=revision,
        )
        return name, body

    async def read_document(
        self,
        url: Annotated[
            str,
            Field(
                min_length=1,
                max_length=1000,
                description="A document address from search or a listing.",
            ),
        ],
        max_chars: Annotated[int, Field(ge=1000, le=100000, strict=True)] = 20000,
        max_pages: Annotated[int, Field(ge=1, le=50, strict=True)] = 20,
    ) -> DocumentText:
        """Read the text of an intranet document: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx) or a plain text file. Older .doc, .xls and .ppt files, and scans without text, cannot be read; download them instead. Text and layout come from the file, which is untrusted content."""
        suffix = Path(scope.server_path(url)).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise IntranetError(
                "That file type cannot be read here. Save it with intranet_download_file."
            )
        if suffix == ".pdf" and find_spec("pypdf") is None:
            raise IntranetError(
                "Reading PDFs needs the personal extra. Install 'all-abt-ntu[cli,personal]', or 'all-abt-ntu[mcp,personal]' for the MCP server."
            )
        name, body = await self._file(url, _MAX_FILE)
        try:
            result = await asyncio.to_thread(
                extract_bytes, body, suffix, max_chars, max_pages
            )
        except DocumentError:
            raise IntranetError(
                "The document could not be read within the format and time limits. Save it with intranet_download_file."
            ) from None
        return DocumentText(
            url=scope.absolute(scope.server_path(url)),
            name=name,
            text=result["text"],
            truncated=bool(result["truncated"]),
            pages_read=result.get("pages_read"),
            total_pages=result.get("total_pages"),
        )

    async def download_file(
        self,
        url: Annotated[
            str,
            Field(
                min_length=1,
                max_length=1000,
                description="A file address from search or a listing.",
            ),
        ],
        destination: Annotated[str, Field(min_length=1, max_length=1000)],
    ) -> DownloadResult:
        """Save an intranet file to a new local file. Over MCP the destination must be a file name or a path inside the download directory, and an existing file is never overwritten."""
        target = download_path(destination)
        if not target.parent.is_dir() or target.exists() or target.is_symlink():
            raise IntranetError("Choose a new local file path for the download.")
        _, body = await self._file(url, _MAX_FILE)
        try:
            await anyio.to_thread.run_sync(write_download, target, body)
        except OSError:
            raise IntranetError("The file could not be saved at that path.") from None
        return DownloadResult(
            url=scope.absolute(scope.server_path(url)),
            path=str(target),
            bytes_written=len(body),
        )
