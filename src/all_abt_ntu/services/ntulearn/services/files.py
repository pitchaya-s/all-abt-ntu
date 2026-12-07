"""Inline document reads and bounded course downloads without overwrites."""

from typing import Annotated
from pydantic import Field
from ..contracts import CourseReference, Depth, LearnID, Nodes, RequestBudget


import asyncio
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from all_abt_ntu.shared.local_files import download_path

from ..client.client import identifier, model
from ..client.embedded_files import DOCUMENT, EMBEDDED_ID
from ..models import CourseDownload, CourseDownloadFile, FileContent, LearnError
from ..parser.documents import SUPPORTED_EXTENSIONS, extract
from .content import bounds, walk
from .scan import LimitReached, Scan, pages, resolve_course_ids

MAX_INLINE_FILE_BYTES = 20_000_000


async def read_file_content(
    client,
    course_id: CourseReference,
    content_id: LearnID,
    attachment_id: LearnID,
    max_chars: Annotated[int, Field(ge=1, le=100000, strict=True)] = 20000,
    max_pages: Annotated[int, Field(ge=1, le=50, strict=True)] = 20,
) -> FileContent:
    "Read an attachment inline as text: PDF, DOCX, PPTX, XLSX and UTF text/code. Get attachment_id from ntulearn_get_content_attachments. Reports truncation; no OCR, image interpretation or external LTI downloads. Temporary files are removed."
    async with client.session.operation():
        content_id, attachment_id = identifier(content_id), identifier(attachment_id)
        if (
            type(max_chars) is not int
            or not 1 <= max_chars <= 100000
            or type(max_pages) is not int
            or not 1 <= max_pages <= 50
        ):
            raise LearnError("max_chars must be 1–100000 and max_pages must be 1–50.")
        scan = Scan(20)
        course_id = (await resolve_course_ids(client, scan, [course_id]))[0]
        attachment = None
        async for item in pages(
            scan, client.get_content_attachments, "attachments", course_id, content_id
        ):
            if item.id == attachment_id:
                attachment = item
                break
        if attachment is None:
            raise LearnError("Attachment not found on this content item.")
        extension = Path(attachment.file_name).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise LearnError(
                "Unsupported inline file format; use ntulearn_download_file for this attachment."
            )
        with TemporaryDirectory(prefix="ntulearn-read-") as directory:
            path = Path(directory) / ("attachment" + extension)
            download = await client.download_file(
                course_id,
                content_id,
                attachment_id,
                str(path),
                max_bytes=MAX_INLINE_FILE_BYTES,
            )
            extraction = asyncio.create_task(
                asyncio.to_thread(extract, path, max_chars, max_pages)
            )
            try:
                result = await asyncio.shield(extraction)
            except asyncio.CancelledError:
                await extraction
                raise
        return model(
            FileContent,
            course_id=course_id,
            content_id=content_id,
            attachment_id=attachment_id,
            file_name=attachment.file_name,
            retrieved_at=download.downloaded_at,
            **result,
        )


def _component(value):
    return re.sub(r"[^\w. -]", "_", value).strip(" .")[:70] or "item"


def _directory(path, base):
    """Create path below base, refusing symbolic links inside the download."""
    for part in (path, *path.parents):
        if part == base:
            break
        if part.is_symlink():
            raise LearnError("Download directories must not contain symbolic links.")
    path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise LearnError("Choose a directory for course downloads.")


async def download_course(
    client,
    course_id: CourseReference,
    destination: str,
    max_depth: Depth = 5,
    max_nodes: Nodes = 1000,
    max_files: Annotated[int, Field(ge=1, le=500, strict=True)] = 100,
    max_total_mb: Annotated[int, Field(ge=1, le=500, strict=True)] = 200,
    max_requests: RequestBudget = 200,
    refresh: bool = False,
) -> CourseDownload:
    "Recursively save readable Blackboard attachments under destination/course_id with content folder names and stable file IDs. Creates local directories, skips existing regular files, rejects symlinks and never overwrites. Batch limits and denied/external content are reported in issues. NTULearn is never modified."
    async with client.session.operation():
        bounds(max_depth, max_nodes)
        if (
            type(max_files) is not int
            or not 1 <= max_files <= 500
            or type(max_total_mb) is not int
            or not 1 <= max_total_mb <= 500
        ):
            raise LearnError("max_files and max_total_mb must be between 1 and 500.")
        scan = Scan(max_requests)
        course_id = (await resolve_course_ids(client, scan, [course_id], refresh))[0]
        base = download_path(destination)
        root = base / course_id
        try:
            _directory(root, base)
        except OSError:
            raise LearnError(
                "Could not create the course download directory."
            ) from None
        files: list[CourseDownloadFile] = []
        written = 0
        try:
            async for node, breadcrumb in walk(
                client, scan, course_id, max_depth, max_nodes, refresh
            ):
                if node.has_children:
                    continue
                try:
                    async for attachment in pages(
                        scan,
                        client.get_content_attachments,
                        "attachments",
                        course_id,
                        node.id,
                        refresh=refresh,
                        cost=2 if node.type == DOCUMENT else 1,
                    ):
                        identifier(node.id)
                        identifier(attachment.id)
                        if (
                            len(files) >= max_files
                            or written >= max_total_mb * 1_000_000
                        ):
                            raise LimitReached(
                                "Course file or batch byte limit reached; remaining files were not downloaded."
                            )
                        directory = root.joinpath(
                            *(_component(title) for title in breadcrumb[:-1])
                        )
                        filename = f"{node.id}-{attachment.id}-{_component(attachment.file_name)}"
                        path = directory / filename
                        try:
                            _directory(directory, base)
                            if path.is_symlink():
                                raise LearnError(
                                    "A download destination is a symbolic link."
                                )
                            if path.exists():
                                if not path.is_file():
                                    raise LearnError(
                                        "A download destination is not a regular file."
                                    )
                                files.append(
                                    CourseDownloadFile(
                                        content_id=node.id,
                                        attachment_id=attachment.id,
                                        path=str(path),
                                        status="skipped_existing",
                                    )
                                )
                                continue
                            result = await scan.call(
                                client.download_file,
                                course_id,
                                node.id,
                                attachment.id,
                                str(path),
                                cost=6 if EMBEDDED_ID.fullmatch(attachment.id) else 5,
                                max_bytes=max_total_mb * 1_000_000 - written,
                            )
                            written += result.bytes_written
                            files.append(
                                CourseDownloadFile(
                                    content_id=node.id,
                                    attachment_id=attachment.id,
                                    path=str(path),
                                    status="downloaded",
                                    bytes_written=result.bytes_written,
                                )
                            )
                        except OSError:
                            raise LearnError(
                                "Could not write a course attachment; check the destination permissions and disk space."
                            ) from None
                        except LearnError as error:
                            scan.issue("download", error, course_id, node.id)
                            files.append(
                                CourseDownloadFile(
                                    content_id=node.id,
                                    attachment_id=attachment.id,
                                    path=str(path),
                                    status="failed",
                                )
                            )
                            if isinstance(error, LimitReached):
                                raise
                except LearnError as error:
                    scan.issue("attachments", error, course_id, node.id)
                    if isinstance(error, LimitReached):
                        break
        except LearnError as error:
            scan.issue("download", error, course_id)
        return model(
            CourseDownload,
            course_id=course_id,
            destination=str(root),
            files=files,
            bytes_written=written,
            **scan.metadata(),
        )
