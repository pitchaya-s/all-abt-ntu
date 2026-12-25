"""Download destinations and uploads chosen through MCP stay in approved directories."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from all_abt_ntu.mcp_adapters.tools import translate_errors
from all_abt_ntu.services.library.facilities.session import FacilitySession
from all_abt_ntu.services.outlook.browser.session import OutlookError
from all_abt_ntu.shared.errors import OperationError
from all_abt_ntu.shared.local_files import (
    confined_downloads,
    download_path,
    open_download,
    read_upload,
    upload_directory,
    write_download,
)
from tests.shared.microsoft.fake_session import FakeMicrosoftSession


class DownloadPathTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.outside = Path(directory.name).resolve() / "outside"
        self.root = Path(directory.name).resolve() / "downloads"
        self.outside.mkdir()
        environment = patch.dict(os.environ, {"NTU_DOWNLOAD_DIR": str(self.root)})
        environment.start()
        self.addCleanup(environment.stop)

    def test_cli_destinations_are_not_confined(self):
        self.assertEqual(
            download_path(str(self.outside / "file.txt")), self.outside / "file.txt"
        )
        self.assertFalse(self.root.exists())

    def test_destination_reached_through_a_link_is_resolved(self):
        link = self.outside.parent / "link"
        link.symlink_to(self.outside, target_is_directory=True)
        self.assertEqual(
            download_path(str(link / "file.txt")), self.outside / "file.txt"
        )
        # A final link stays visible so the caller can refuse to write through it.
        (self.outside / "pointer").symlink_to(self.outside / "missing")
        self.assertTrue(download_path(str(link / "pointer")).is_symlink())

    def test_mcp_destinations_stay_inside_the_download_directory(self):
        with confined_downloads():
            self.assertEqual(download_path("notes.pdf"), self.root / "notes.pdf")
            self.assertEqual(download_path("."), self.root)
            self.assertEqual(
                download_path(str(self.root / "course" / "a.txt")),
                self.root / "course" / "a.txt",
            )
            (self.root / "escape").symlink_to(self.outside, target_is_directory=True)
            for destination in (
                str(self.outside / "file.txt"),
                "../outside/file.txt",
                "escape/file.txt",
                "~/.config/autostart/run.desktop",
            ):
                with self.subTest(destination=destination):
                    with self.assertRaisesRegex(OperationError, "downloads.dir"):
                        download_path(destination)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)

    def test_missing_folders_are_created_only_for_mcp_downloads(self):
        with confined_downloads():
            target = download_path("SC1007/week 1/notes.txt")
            write_download(target, b"notes")
            self.assertEqual(target.read_bytes(), b"notes")
            with self.assertRaisesRegex(OperationError, "folder for this download"):
                download_path("SC1007/week 1/notes.txt/inner.txt")
            with self.assertRaisesRegex(OperationError, "downloads.dir"):
                download_path("../elsewhere/notes.txt")
        self.assertFalse((self.root.parent / "elsewhere").exists())
        typed = self.outside / "typed" / "notes.txt"
        self.assertEqual(download_path(str(typed)), typed)
        self.assertFalse(typed.parent.exists())

    def test_empty_destination_is_rejected(self):
        with self.assertRaisesRegex(OperationError, "destination"):
            download_path("")

    def test_browser_worker_inherits_mcp_download_scope(self):
        session = FacilitySession(FakeMicrosoftSession())
        self.addCleanup(session.close)
        with confined_downloads():
            self.assertEqual(
                session._run(download_path, "ok.txt"), self.root / "ok.txt"
            )
            with self.assertRaisesRegex(OperationError, "downloads.dir"):
                session._run(download_path, str(self.outside / "file.txt"))

    def test_writer_removes_partial_output_without_replacing_files(self):
        with confined_downloads():
            target = download_path("notes.txt")
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with open_download(target) as file:
                    file.write(b"partial data")
                    raise RuntimeError("interrupted")
            self.assertFalse(target.exists())
            target.write_bytes(b"complete")
            with self.assertRaises(FileExistsError):
                with open_download(target):
                    self.fail("An existing file was opened for writing.")
            self.assertEqual(target.read_bytes(), b"complete")

    def test_writer_closes_descriptor_and_removes_file_if_stream_open_fails(self):
        with confined_downloads():
            target = download_path("notes.txt")
            with patch(
                "os.fdopen", side_effect=OSError("stream unavailable")
            ) as open_stream:
                with self.assertRaisesRegex(OSError, "stream unavailable"):
                    with open_download(target):
                        self.fail("A failed stream was opened.")
            self.assertFalse(target.exists())
            with self.assertRaises(OSError):
                os.fstat(open_stream.call_args.args[0])

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "Requires POSIX symlink checks")
    def test_destination_parent_is_rechecked_at_file_creation(self):
        with confined_downloads():
            target = download_path("course/notes.txt")
            target.parent.rename(self.root / "old-course")
            target.parent.symlink_to(self.outside, target_is_directory=True)
            with self.assertRaises(OSError):
                with open_download(target):
                    self.fail("A replaced destination directory was opened.")
        self.assertFalse((self.outside / target.name).exists())

    def test_every_mcp_tool_call_is_confined(self):
        def tool(destination: str) -> str:
            return str(download_path(destination))

        call = translate_errors(tool, "fixture_download")
        self.assertEqual(call("notes.pdf"), str(self.root / "notes.pdf"))
        with self.assertRaisesRegex(ToolError, "downloads.dir"):
            call(str(self.outside / "file.txt"))
        # The restriction ends with the call.
        self.assertEqual(
            download_path(str(self.outside / "file.txt")), self.outside / "file.txt"
        )


@unittest.skipUnless(
    hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd,
    "Upload directory enforcement needs O_NOFOLLOW and dir_fd",
)
class OutlookUploadTests(unittest.TestCase):
    def test_only_files_in_the_approved_directory_can_be_attached(self):
        with TemporaryDirectory() as directory:
            approved = Path(directory) / "uploads"
            approved.mkdir()
            (approved / "report.txt").write_bytes(b"report")
            secret = Path(directory) / "id_ed25519"
            secret.write_bytes(b"private key")
            (approved / "link").symlink_to(secret)
            with patch.dict(os.environ, {"NTU_OUTLOOK_UPLOAD_DIR": str(approved)}):
                folder = upload_directory(
                    "NTU_OUTLOOK_UPLOAD_DIR", "outlook-uploads", OutlookError
                )
                self.assertEqual(
                    read_upload(
                        str(approved / "report.txt"), folder, 100, OutlookError
                    ),
                    ("report.txt", b"report"),
                )
                for path in (str(secret), str(approved / "link"), "report.txt"):
                    with self.subTest(path=path):
                        with self.assertRaises(OutlookError):
                            read_upload(path, folder, 100, OutlookError)
                with self.assertRaisesRegex(OutlookError, "size limit"):
                    read_upload(str(approved / "report.txt"), folder, 3, OutlookError)

    def test_directory_is_rejected_before_opening_a_file_stream(self):
        with TemporaryDirectory() as directory:
            approved = Path(directory)
            child = approved / "folder"
            child.mkdir()
            with patch("os.fdopen", wraps=os.fdopen) as open_stream:
                with self.assertRaisesRegex(OperationError, "not a regular file"):
                    read_upload(str(child), approved, 100)
            open_stream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
