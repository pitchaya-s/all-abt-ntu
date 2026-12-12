import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from all_abt_ntu.services.ntulearn.client.client import LearnClient
from all_abt_ntu.services.ntulearn.models import Download, LearnError
from all_abt_ntu.services.ntulearn.services import files
from all_abt_ntu.shared.documents import DocumentError, _extract, extract
from all_abt_ntu.shared.errors import OperationError
from all_abt_ntu.shared.local_files import confined_downloads

from .fixtures import COURSE, NOW, PREFIX, RESPONSES, FixtureSession


class FileTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = FixtureSession()
        self.client = LearnClient(self.session)

    async def test_office_xml_rejects_dtd_in_utf8_and_utf16(self):
        xml = '<?xml version="1.0"?><!DOCTYPE document [<!ENTITY value "secret">]><document><t>&value;</t></document>'
        with tempfile.TemporaryDirectory() as directory:
            for encoding in ("utf-8", "utf-16"):
                office = Path(directory) / f"{encoding}.docx"
                with ZipFile(office, "w") as archive:
                    archive.writestr("word/document.xml", xml.encode(encoding))
                with (
                    self.subTest(encoding=encoding),
                    self.assertRaisesRegex(ValueError, "unsupported XML"),
                ):
                    _extract(office, 100, 1)
                with self.assertRaises(DocumentError):
                    extract(office)

    async def test_inline_text_and_pdf_extraction_bounds_and_office(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.txt"
            path.write_text("Example text")
            result = extract(path, max_chars=7)
            self.assertEqual(result["text"], "Example")
            self.assertTrue(result["truncated"])
            pdf = Path(directory) / "example.pdf"
            writer = PdfWriter()
            page = writer.add_blank_page(200, 200)
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 10 100 Td (Example PDF) Tj ET")
            page[NameObject("/Contents")] = stream
            writer.write(pdf)
            exact = extract(pdf, max_chars=len("Example PDF"))
            self.assertEqual(exact["text"], "Example PDF")
            self.assertFalse(exact["truncated"])
            writer.add_blank_page(200, 200)
            writer.write(pdf)
            result = extract(pdf, max_pages=1)
            self.assertIn("Example PDF", result["text"])
            self.assertEqual(result["pages_read"], 1)
            self.assertTrue(result["truncated"])
            for suffix, name, xml in (
                (
                    "docx",
                    "word/document.xml",
                    '<w:document xmlns:w="urn:test"><w:t>Example doc</w:t></w:document>',
                ),
                (
                    "pptx",
                    "ppt/slides/slide1.xml",
                    '<a:slide xmlns:a="urn:test"><a:t>Example slide</a:t></a:slide>',
                ),
                (
                    "xlsx",
                    "xl/worksheets/sheet1.xml",
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><row><c><v>42</v></c></row></worksheet>',
                ),
            ):
                office = Path(directory) / ("example." + suffix)
                with ZipFile(office, "w") as archive:
                    archive.writestr(name, xml)
                self.assertTrue(extract(office)["text"])
            with self.assertRaises(DocumentError):
                extract(Path(directory) / "unknown.zip")
            path.write_bytes(b"\x00not text")
            with self.assertRaises(DocumentError):
                extract(path)

    async def test_pdf_without_the_personal_extra_names_it(self):
        module = "all_abt_ntu.shared.documents"
        with (
            patch(f"{module}.find_spec", return_value=None),
            patch(f"{module}.subprocess.run") as run,
        ):
            with self.assertRaisesRegex(DocumentError, "personal extra"):
                extract(Path("notes.pdf"))
            run.assert_not_called()

    async def test_inline_read_uses_attachment_metadata_and_cleans_temporary_files(
        self,
    ):
        path = f"{PREFIX}/courses/{COURSE}/contents/_202_1/attachments"
        seen = []
        fixture_download = self.session.download

        async def download(path, destination, **kwargs):
            seen.append(destination)
            return await fixture_download(path, destination, **kwargs)

        with (
            tempfile.TemporaryDirectory() as directory,
            patch(
                "all_abt_ntu.shared.local_files.download_directory",
                return_value=Path(directory) / "allowed",
            ),
            patch.dict(
                RESPONSES,
                {
                    path: {
                        "results": [{"id": "_500_1", "fileName": "../../example.txt"}]
                    }
                },
            ),
            patch.object(self.session, "download", side_effect=download),
            confined_downloads(),
        ):
            result = await files.read_file_content(
                self.client, COURSE, "_202_1", "_500_1"
            )
            with self.assertRaisesRegex(OperationError, "saved inside"):
                await self.client.download_file(
                    COURSE, "_202_1", "_500_1", str(Path(directory) / "outside.txt")
                )
        self.assertEqual(result.text, "Example attachment")
        self.assertEqual(len(seen), 1)
        self.assertFalse(seen[0].exists())

    async def test_course_download_preserves_folders_skips_existing_and_bounds_files(
        self,
    ):
        def download(course, content_id, attachment, destination, **kwargs):
            Path(destination).write_bytes(b"example")
            return Download(path=destination, bytes_written=7, downloaded_at=NOW)

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(self.client, "download_file", side_effect=download) as get,
        ):
            result = await files.download_course(self.client, COURSE, directory)
            self.assertTrue(result.complete)
            self.assertEqual(result.bytes_written, 7)
            self.assertTrue(Path(result.files[0].path).is_relative_to(Path(directory)))
            self.assertIn("Week 1", result.files[0].path)
            result = await files.download_course(self.client, COURSE, directory)
            self.assertEqual(result.files[0].status, "skipped_existing")
            self.assertEqual(get.call_count, 1)
            other = Path(directory) / "bounded"
            result = await files.download_course(
                self.client, COURSE, str(other), max_requests=3
            )
            self.assertFalse(result.complete)
            self.assertLessEqual(result.requests_used, 3)
            streamed = await files.download_course(
                self.client, COURSE, str(Path(directory) / "streamed"), max_requests=8
            )
            self.assertEqual(streamed.bytes_written, 7)
            self.assertFalse(streamed.complete)
            self.assertLessEqual(streamed.requests_used, 8)

    async def test_download_rejects_symlink_directory_and_reports_failed_attachment(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            real = Path(directory) / "real"
            real.mkdir()
            link = Path(directory) / "link"
            link.symlink_to(real, target_is_directory=True)
            with patch.object(
                self.client,
                "download_file",
                side_effect=LearnError("Download denied (HTTP 403)."),
            ):
                # A destination reached through a link is the person's own choice.
                result = await files.download_course(self.client, COURSE, str(link))
                self.assertFalse(result.complete)
                self.assertEqual(result.files[0].status, "failed")
                self.assertEqual(result.bytes_written, 0)
                course = real / Path(result.destination).name
                self.assertTrue(course.is_dir())
                # A link inside the download must not send files elsewhere.
                shutil.rmtree(course)
                course.symlink_to(directory, target_is_directory=True)
                with self.assertRaisesRegex(LearnError, "symbolic"):
                    await files.download_course(self.client, COURSE, str(link))
