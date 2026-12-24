"""Extract text from documents in a short-lived worker with time and memory limits."""

import json
import re
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from .errors import OperationError
from .modules import run_module


class DocumentError(OperationError):
    """A document that cannot be read, with a message safe to show."""


class _EncryptedPDF(ValueError):
    """An encrypted PDF detected inside the extractor worker."""


_ENCRYPTED_PDF_EXIT = 2


TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".xml",
    ".py",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".r",
    ".sql",
    ".log",
    ".tex",
}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf", ".docx", ".pptx", ".xlsx"}


class _NoDTD(ElementTree.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("Office document contains unsupported XML declarations.")


def _name(node):
    return node.tag.rsplit("}", 1)[-1]


def _paragraphs(node, parts):
    """Collect text in reading order, one line for each paragraph."""
    name = _name(node)
    if name == "t":
        parts.append(node.text or "")
    elif name == "tab":
        parts.append("\t")
    elif name in {"br", "cr"}:
        parts.append("\n")
    elif name not in {"pPr", "Fallback"}:
        # pPr holds tab stops, and Fallback repeats a drawing's text for old readers.
        if name == "p":
            _end_line(parts)
        for child in node:
            _paragraphs(child, parts)
        if name == "p":
            _end_line(parts)


def _end_line(parts):
    if parts and not parts[-1].endswith("\n"):
        parts.append("\n")


def _cell_text(cell, shared):
    value = "".join(
        "".join(child.itertext()) for child in cell if _name(child) in {"v", "is"}
    )
    if cell.get("t") == "s" and value:
        index = int(value)
        if not 0 <= index < len(shared):
            raise ValueError("Invalid spreadsheet string index.")
        return shared[index]
    if not value:
        # A workbook saved without calculating it has formulas and no results.
        formula = next((child.text for child in cell if _name(child) == "f"), None)
        return "=" + formula if formula else ""
    return value


def _row_text(row, shared):
    """Join a row's cells with tabs, leaving a gap for each cell the file omits."""
    cells: list[str] = []
    for cell in row:
        value = _cell_text(cell, shared)
        if not value:
            continue
        reference = re.fullmatch(r"([A-Z]{1,3})[0-9]+", cell.get("r") or "")
        if reference:
            column = 0
            for letter in reference[1]:
                column = column * 26 + ord(letter) - ord("A") + 1
            cells.extend([""] * (column - 1 - len(cells)))
        cells.append(value)
    return "\t".join(cells)


def _office_text(path, max_chars):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if (
            len(entries) > 10000
            or sum(entry.file_size for entry in entries) > 40_000_000
        ):
            raise ValueError("Office document exceeds the extraction limit.")

        def order(entry):
            return [
                int(part) if part.isdigit() else part
                for part in re.split(r"(\d+)", entry.filename)
            ]

        selected = (
            entry
            for entry in entries
            if (
                entry.filename == "word/document.xml"
                or entry.filename.startswith(
                    (
                        "ppt/slides/slide",
                        "ppt/notesSlides/notesSlide",
                        "xl/sharedStrings",
                        "xl/worksheets/sheet",
                    )
                )
                and entry.filename.endswith(".xml")
            )
        )
        shared = []
        parts: list[str] = []
        size = 0
        for entry in sorted(selected, key=order):
            root = ElementTree.fromstring(
                archive.read(entry), parser=ElementTree.XMLParser(target=_NoDTD())
            )
            if entry.filename.startswith("xl/sharedStrings"):
                shared = ["".join(node.itertext()) for node in root]
                continue
            if entry.filename.startswith("xl/worksheets/"):
                for row in (node for node in root.iter() if _name(node) == "row"):
                    line = _row_text(row, shared)
                    if line:
                        parts.extend((line, "\n"))
                        size += len(line) + 1
                    # Gaps between cells can make a sheet's text far longer than its file.
                    if size > max_chars + 1:
                        break
            else:
                _paragraphs(root, parts)
                _end_line(parts)
            if size > max_chars + 1:
                break
        return "".join(parts).removesuffix("\n")


def _extract(path, max_chars, max_pages):
    extension = path.suffix.lower()
    pages_read = total_pages = None
    truncated = False
    if extension == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        if reader.is_encrypted:
            raise _EncryptedPDF
        total_pages = len(reader.pages)
        parts: list[str] = []
        size = 0
        pages_read = 0
        for page in reader.pages[:max_pages]:
            stream = page.get_contents()
            if stream is not None and len(stream.get_data()) > 10_000_000:
                raise ValueError("PDF page is too large to extract safely.")
            part = page.extract_text() or ""
            size += len(part) + (1 if parts else 0)
            parts.append(part)
            pages_read += 1
            if size > max_chars:
                break
        value = "\n".join(parts)
        truncated = pages_read < total_pages
    elif extension in {".docx", ".pptx", ".xlsx"}:
        value = _office_text(path, max_chars)
    else:
        raw = path.read_bytes()
        if b"\0" in raw and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValueError("The attachment is not a supported text document.")
        value = raw.decode(
            "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        )
    return dict(
        text=value[:max_chars],
        truncated=truncated or len(value) > max_chars,
        pages_read=pages_read,
        total_pages=total_pages,
    )


def extract(path, max_chars=20000, max_pages=20):
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise DocumentError(
            "Unsupported inline format. Use PDF, DOCX, PPTX, XLSX, or a UTF-8/UTF-16 text file; otherwise download the file."
        )
    if (
        type(max_chars) is not int
        or not 1 <= max_chars <= 100000
        or type(max_pages) is not int
        or not 1 <= max_pages <= 50
    ):
        raise DocumentError("max_chars must be 1–100000 and max_pages must be 1–50.")
    if path.suffix.lower() == ".pdf" and find_spec("pypdf") is None:
        raise DocumentError(
            "Reading PDFs needs the personal extra. Install 'all-abt-ntu[cli,personal]', or 'all-abt-ntu[mcp,personal]' for the MCP server, or download the file instead."
        )
    try:
        result = run_module(
            "all_abt_ntu.shared.documents",
            str(path),
            str(max_chars),
            str(max_pages),
            capture_output=True,
            timeout=30,
        )
        if result.returncode == _ENCRYPTED_PDF_EXIT:
            raise DocumentError(
                "This PDF is encrypted. Download the original file and open it in a PDF viewer."
            )
        result.check_returncode()
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise DocumentError(
            "The document could not be extracted within the format, memory, or 30-second time limit. Download it to read locally."
        ) from None


def extract_bytes(body: bytes, extension: str, max_chars: int, max_pages: int):
    """Stage an in-memory response privately for the document worker."""
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError("The file type is unsupported for inline reading.")
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / ("document" + extension)
        source.write_bytes(body)
        return extract(source, max_chars, max_pages)


if __name__ == "__main__":
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512_000_000, 512_000_000))
    except (ImportError, OSError, ValueError):
        # Windows has no such limit, and a system can refuse this one. The time
        # limit still applies.
        pass
    try:
        print(
            json.dumps(_extract(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))
        )
    except _EncryptedPDF:
        sys.exit(_ENCRYPTED_PDF_EXIT)
    except Exception:
        sys.exit(1)
