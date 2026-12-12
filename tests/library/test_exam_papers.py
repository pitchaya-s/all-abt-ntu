import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from mcp import Client
from typer.testing import CliRunner

from all_abt_ntu.application import Application
from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.server import create_server
from all_abt_ntu.services.library.exam_papers import ExamPaperError, ExamPapersClient
from all_abt_ntu.shared.documents import DocumentError
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile
from tests.shared.credential_fixtures import stored_credentials

from .exam_fixtures import COOKIES, HOST, ROOT, file_row, mocked_http, pdf_fixture


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_alias_filters_by_filename_and_pages_only_inside_the_library(
        self,
    ):
        old = file_row(
            11,
            "SC1004 CZ1104 2022-2023 Semester 1.pdf",
            "Undergraduates/2023-2024 Semester 1",
        )
        appendix = file_row(
            12,
            "CZ1104 2025-2026 Semester 2 Appendix.pdf",
            "Graduates/2025-2026 Semester 2",
        )
        special = file_row(
            13,
            "CZ1104 2025-2026 Special Term.pdf",
            "Undergraduates/2025-2026 Special Term",
        )
        substring = file_row(
            14,
            "CZ1104A 2025-2026 Semester 2.pdf",
            "Undergraduates/2025-2026 Semester 2",
        )
        cursor = "https://outside.example/path?$skiptoken=Paged%3DTRUE%26p_ID%3D11&$filter=irrelevant"

        def handler(request):
            self.assertEqual(request.url.host, HOST)
            self.assertIn(f"GetList('{ROOT}')/items", request.url.path)
            self.assertEqual(
                request.url.params["$filter"],
                "FSObjType eq 0 and substringof('CZ1104',FileLeafRef)",
            )
            if "$skiptoken" in request.url.params:
                self.assertEqual(request.url.params["$skiptoken"], "Paged=TRUE&p_ID=11")
                return httpx.Response(200, json={"value": [special, appendix, old]})
            return httpx.Response(
                200, json={"value": [old, substring], "odata.nextLink": cursor}
            )

        session = AsyncMock(account_revision=AsyncMock(return_value="revision"))
        session.site_cookies.return_value = COOKIES
        client = ExamPapersClient(session)
        self.addAsyncCleanup(client.close)
        with mocked_http(handler):
            first = await client.search("cz1104", limit=2)
            self.assertEqual(first.total, 3)
            self.assertEqual(first.next_offset, 2)
            self.assertEqual([paper.paper_id for paper in first.papers], [13, 12])
            self.assertEqual(first.papers[0].semester, "S")
            self.assertEqual(first.papers[1].variant, "Appendix")
            second = await client.search("CZ1104", offset=first.next_offset)
            self.assertIsNone(second.next_offset)
            self.assertEqual(second.papers[0].course_codes, ["SC1004", "CZ1104"])
            self.assertTrue(second.papers[0].term_mismatch)
            exact = await client.search(
                "CZ1104", level="undergraduate", academic_year=2022, semester=1
            )
            self.assertEqual([paper.paper_id for paper in exact.papers], [11])
        session.site_cookies.assert_awaited_once()
        self.assertTrue(
            session.site_cookies.call_args.args[0].endswith(
                "/Shared%20Documents/Forms/AllItems.aspx"
            )
        )

    async def test_repeating_upstream_cursor_fails_instead_of_reporting_an_empty_search(
        self,
    ):
        session = AsyncMock(account_revision=AsyncMock(return_value="revision"))
        session.site_cookies.return_value = COOKIES
        client = ExamPapersClient(session)
        self.addAsyncCleanup(client.close)
        repeated = {
            "value": [],
            "odata.nextLink": "?$skiptoken=Paged%3DTRUE%26p_ID%3D11",
        }
        with mocked_http(lambda request: httpx.Response(200, json=repeated)):
            with self.assertRaisesRegex(ExamPaperError, "did not advance"):
                await client.search("CZ1104")

    async def test_unsafe_file_resolution_stops_after_list_item_lookup(self):
        session = AsyncMock(account_revision=AsyncMock(return_value="revision"))
        session.site_cookies.return_value = COOKIES
        client = ExamPapersClient(session)
        self.addAsyncCleanup(client.close)
        forged = file_row(
            13, "CZ1104 2025-2026 Semester 1.pdf", "Undergraduates/2025-2026 Semester 1"
        )
        forged["FileRef"] = "/sites/Student/Shared Documents/Unrelated.pdf"

        def handler(request):
            self.assertTrue(request.url.path.endswith("/items(13)"))
            return httpx.Response(200, json=forged)

        with (
            mocked_http(handler),
            self.assertRaisesRegex(ExamPaperError, "does not identify"),
        ):
            await client.read(13)

    async def test_encrypted_pdf_returns_the_viewer_guidance(self):
        row = file_row(
            21, "MH1234 2025-2026 Semester 1.pdf", "Graduates/2025-2026 Semester 1"
        )
        body = pdf_fixture(encrypted=True)

        def handler(request):
            if request.url.path.endswith("/items(21)"):
                return httpx.Response(200, json=row)
            return httpx.Response(200, content=body)

        session = AsyncMock(account_revision=AsyncMock(return_value="revision"))
        session.site_cookies.return_value = COOKIES
        client = ExamPapersClient(session)
        self.addAsyncCleanup(client.close)
        with (
            mocked_http(handler),
            self.assertRaisesRegex(DocumentError, "This PDF is encrypted"),
        ):
            await client.read(21, max_pages=1)


class InterfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_personal_tools_read_pdf_and_confine_the_download(self):
        body = pdf_fixture()
        row = file_row(
            21,
            "MH1234 2025-2026 Semester 1 Appendix #1.pdf",
            "Graduates/2025-2026 Semester 1",
        )
        requests = []

        def handler(request):
            requests.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, HOST)
            if request.url.path.endswith("/items"):
                return httpx.Response(200, json={"value": [row]})
            if request.url.path.endswith("/items(21)"):
                return httpx.Response(200, json=row)
            self.assertIn(f"decodedUrl='{row['FileRef']}'", request.url.path)
            self.assertIn("Appendix%20%231.pdf", str(request.url))
            return httpx.Response(200, content=body)

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"NTU_DOWNLOAD_DIR": directory}),
        ):
            app = Application()
            self.addAsyncCleanup(app.close)
            server = create_server("personal", application=app)
            with (
                mocked_http(handler),
                stored_credentials(),
                patch.object(MicrosoftProfile, "remembered", return_value=True),
                patch.object(
                    app.outlook_session, "site_cookies", AsyncMock(return_value=COOKIES)
                ),
            ):
                async with Client(server) as client:
                    tools = {
                        tool.name: tool for tool in (await client.list_tools()).tools
                    }
                    self.assertTrue(
                        tools["library_search_exam_papers"].annotations.read_only_hint
                    )
                    self.assertFalse(
                        tools["library_download_exam_paper"].annotations.read_only_hint
                    )
                    matches = await client.call_tool(
                        "library_search_exam_papers", {"course_code": "MH1234"}
                    )
                    self.assertFalse(matches.is_error, matches.content)
                    paper_id = matches.structured_content["papers"][0]["paper_id"]
                    read = await client.call_tool(
                        "library_read_exam_paper",
                        {"paper_id": paper_id, "max_pages": 1, "max_chars": 7},
                    )
                    self.assertFalse(read.is_error, read.content)
                    self.assertEqual(read.structured_content["text"], "Fixture")
                    self.assertEqual(read.structured_content["total_pages"], 2)
                    self.assertTrue(read.structured_content["truncated"])
                    target = Path(directory) / "paper.pdf"
                    saved = await client.call_tool(
                        "library_download_exam_paper",
                        {"paper_id": paper_id, "destination": target.name},
                    )
                    self.assertFalse(saved.is_error, saved.content)
                    self.assertEqual(
                        saved.structured_content["bytes_written"], len(body)
                    )
                    self.assertEqual(target.read_bytes(), body)
                    if os.name != "nt":
                        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
                    before = len(requests)
                    for destination in (target.name, "../outside.pdf"):
                        refused = await client.call_tool(
                            "library_download_exam_paper",
                            {"paper_id": paper_id, "destination": destination},
                        )
                        self.assertTrue(refused.is_error, refused.content)
                    self.assertEqual(len(requests), before)

    def test_cli_search_uses_the_same_filters(self):
        row = file_row(
            23, "CZ1104 2025-2026 Semester 1.pdf", "Undergraduates/2025-2026 Semester 1"
        )
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                os.environ, {"XDG_CONFIG_HOME": directory, "APPDATA": directory}
            ),
            mocked_http(lambda request: httpx.Response(200, json={"value": [row]})),
            stored_credentials(),
            patch.object(MicrosoftProfile, "remembered", return_value=True),
            patch(
                "all_abt_ntu.services.outlook.browser.session.OutlookSession.site_cookies",
                AsyncMock(return_value=COOKIES),
            ),
        ):
            result = CliRunner().invoke(
                create_app(),
                [
                    "library",
                    "exam-papers",
                    "search",
                    "cz1104",
                    "--academic-year",
                    "2025",
                    "--semester",
                    "1",
                    "--json",
                ],
            )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(json.loads(result.output)["papers"][0]["paper_id"], 23)
