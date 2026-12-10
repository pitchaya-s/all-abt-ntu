import unittest

from all_abt_ntu.services.inplace import parser


class ParserTests(unittest.TestCase):
    def test_times_are_singapore_time_and_placeholders_are_dropped(self):
        self.assertEqual(
            parser.moment("2026-12-10T19:39:30.3481"), "2026-12-10T19:39:30+08:00"
        )
        for missing in (
            "0001-01-01T00:00:00",
            "0001-01-01T08:00:00",
            "",
            "soon",
            None,
            5,
        ):
            self.assertIsNone(parser.moment(missing), missing)

    def test_durations_read_any_spelling_of_the_unit(self):
        self.assertEqual(
            parser.durations(
                [
                    {"durationType": "Hour", "duration": 40.0},
                    {"durationType": "HOURS", "duration": 1.5},
                    {"durationType": "DAY", "duration": 1},
                    {"durationType": None, "duration": 3},
                    {"durationType": "Day", "duration": True},
                    "not a duration",
                ]
            ),
            ["40 hours", "1.5 hours", "1 day"],
        )

    def test_text_comes_from_markup_or_plain_text(self):
        self.assertEqual(parser.text("  Two  spaces\n"), "Two spaces")
        self.assertEqual(parser.text("<p>A <b>b</b></p><p>c</p>"), "A b c")
        self.assertIsNone(parser.text("   "))
        self.assertEqual(parser.block("a\r\n\r\n\r\n\r\nb  c"), "a\n\nb c")
        self.assertEqual(parser.block("<ul><li>one</li><li>two</li></ul>"), "one\ntwo")
        self.assertEqual(parser.text("x < y and y > z"), "x < y and y > z")

    def test_shared_documents_get_a_file_id_only_from_real_ids(self):
        self.assertEqual(parser.shared_document_id({"documentId": 7}), "document:7")
        self.assertEqual(
            parser.shared_document_id({"documentId": None, "documentTemplateId": 22}),
            "template:22",
        )
        for item in ({"documentTemplateId": True}, {"documentId": ""}, {}):
            self.assertIsNone(parser.shared_document_id(item), item)

    def test_application_status_numbers_are_named(self):
        self.assertEqual(parser._status_name(1), "Viewed")
        self.assertEqual(parser._status_name(14), "PendingAcademicApproval")
        for unknown in (0, 15, None, "3", True):
            self.assertIsNone(parser._status_name(unknown), unknown)


if __name__ == "__main__":
    unittest.main()
