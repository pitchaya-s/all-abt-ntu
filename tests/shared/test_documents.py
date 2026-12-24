"""Document text, and the worker process that extracts it."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

from all_abt_ntu.shared.documents import extract, extract_bytes
from all_abt_ntu.shared.modules import run_module

WORD = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DRAWING = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
SHEET = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


class DocumentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def office(self, name, **entries):
        path = self.directory / name
        with ZipFile(path, "w") as archive:
            for entry, xml in entries.items():
                archive.writestr(entry.replace("__", "/") + ".xml", xml)
        return path

    def sheet(self, rows, strings=""):
        return self.office(
            "sheet.xlsx",
            xl__sharedStrings=f"<sst {SHEET}>{strings}</sst>",
            xl__worksheets__sheet1=(
                f"<worksheet {SHEET}><sheetData>{rows}</sheetData></worksheet>"
            ),
        )

    def test_word_runs_join_into_paragraphs(self):
        path = self.office(
            "notes.docx",
            word__document=f"""<w:document {WORD}><w:body>
            <w:p><w:pPr><w:tabs><w:tab w:val="left"/></w:tabs></w:pPr>
              <w:r><w:t>Assign</w:t></w:r><w:r><w:t xml:space="preserve">ment 1 is </w:t></w:r>
              <w:r><w:t>due</w:t></w:r></w:p>
            <w:p/>
            <w:p><w:r><w:t>Name</w:t><w:tab/><w:t>Mark</w:t><w:br/><w:t>Tan</w:t></w:r></w:p>
            </w:body></w:document>""",
        )
        self.assertEqual(extract(path)["text"], "Assignment 1 is due\nName\tMark\nTan")

    def test_word_text_box_is_read_once_on_its_own_line(self):
        box = "<w:txbxContent><w:p><w:r><w:t>Box</w:t></w:r></w:p></w:txbxContent>"
        path = self.office(
            "box.docx",
            word__document=f"""<w:document {WORD} xmlns:mc="urn:mc"><w:body><w:p>
            <w:r><w:t>Before</w:t></w:r><w:r><mc:AlternateContent>
            <mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback>
            </mc:AlternateContent></w:r><w:r><w:t>After</w:t></w:r></w:p>
            </w:body></w:document>""",
        )
        self.assertEqual(extract(path)["text"], "Before\nBox\nAfter")

    def test_slides_keep_their_order_and_lines(self):
        def slide(*lines):
            paragraphs = "".join(
                "<a:p>"
                + "".join(f"<a:r><a:t>{run}</a:t></a:r>" for run in line)
                + "</a:p>"
                for line in lines
            )
            return f"<a:sld {DRAWING}>{paragraphs}</a:sld>"

        path = self.office(
            "deck.pptx",
            ppt__slides__slide10=slide(["Last"]),
            ppt__slides__slide2=slide(["Sec", "ond"], ["Point"]),
        )
        self.assertEqual(extract(path)["text"], "Second\nPoint\nLast")

    def test_spreadsheet_cells_stay_in_their_columns(self):
        path = self.sheet(
            """<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>
            <row r="2"><c r="A2" s="1"/><c r="XFD2" s="1"/></row>
            <row r="3"><c r="A3" t="inlineStr"><is><t>Tan</t></is></c><c r="B3"><v>7</v></c>
            <c r="C3"><f>SUM(B3:B3)</f><v>7</v></c></row>
            <row r="4"><c r="B4"><f>SUM(B3:B3)</f></c></row>""",
            strings="<si><t>Name</t></si><si><r><t>To</t></r><r><t>tal</t></r></si>",
        )
        self.assertEqual(
            extract(path)["text"], "Name\t\tTotal\nTan\t7\t7\n\t=SUM(B3:B3)"
        )

    def test_spreadsheet_gaps_do_not_outgrow_the_text_limit(self):
        rows = "".join(
            f'<row r="{row}"><c r="XFD{row}"><v>1</v></c></row>'
            for row in range(1, 40_001)
        )
        result = extract(self.sheet(rows), max_chars=100_000)
        self.assertEqual(len(result["text"]), 100_000)
        self.assertTrue(result["truncated"])

    def test_text_at_the_limit_is_not_truncated(self):
        path = self.sheet(
            '<row><c><v>12</v></c></row><row r="2"><c><v>34</v></c></row>'
        )
        for limit, text, truncated in ((5, "12\n34", False), (4, "12\n3", True)):
            with self.subTest(limit=limit):
                result = extract(path, max_chars=limit)
                self.assertEqual(
                    (result["text"], result["truncated"]), (text, truncated)
                )


class WorkerTests(unittest.TestCase):
    def test_modules_in_the_working_directory_are_not_imported(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "imported"
            for name in ("json", "runpy", "zipfile", "pypdf"):
                (Path(directory) / f"{name}.py").write_text(
                    f"open({str(marker)!r}, 'w').close()\nraise ImportError\n"
                )
            previous = os.getcwd()
            os.chdir(directory)
            try:
                result = extract_bytes(b"Example text", ".txt", 100, 1)
            finally:
                os.chdir(previous)
            self.assertEqual(result["text"], "Example text")
            self.assertFalse(marker.exists())

    def test_module_receives_its_arguments_and_reports_its_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / "missing.txt")
            result = run_module(
                "all_abt_ntu.shared.documents", missing, "10", "1", capture_output=True
            )
            self.assertEqual((result.returncode, result.stdout), (1, b""))

    @unittest.skipUnless(sys.platform == "linux", "Lowers a Linux process limit")
    def test_document_is_read_when_the_memory_limit_is_refused(self):
        import resource

        lower = 400_000_000

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.txt"
            path.write_text("Example text")
            result = run_module(
                "all_abt_ntu.shared.documents",
                str(path),
                "100",
                "1",
                capture_output=True,
                # The worker cannot raise a hard limit that is already below its own.
                preexec_fn=lambda: resource.setrlimit(
                    resource.RLIMIT_AS, (lower, lower)
                ),
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"Example text", result.stdout)


if __name__ == "__main__":
    unittest.main()
