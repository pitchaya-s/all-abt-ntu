import unittest

from all_abt_ntu.services.intranet import parser

from .fixtures import CANVAS_HTML, CANVAS_JSON, ESERVICES, hit, search_response


class PageBodyTests(unittest.TestCase):
    def test_a_json_page_keeps_text_and_pairs_each_quick_link_with_its_address(self):
        text, links = parser.page_body(CANVAS_JSON, None, base="/sites/Student")
        self.assertIn("## Popular Shortcuts", text)
        self.assertIn("- [Degree Audit](https://wish.example.edu/degree-audit)", text)
        self.assertIn(
            "- [Course Registration](https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas/SitePages/Course%20Registration/main.aspx)",
            text,
        )
        self.assertIn("- Titled but unlinked", text)
        self.assertIn("## Key services", text)
        self.assertIn("- First\n- Second", text)
        self.assertNotIn("alert", text)
        self.assertEqual(
            [link.title for link in links],
            ["Degree Audit", "Course Registration", "library"],
        )

    def test_an_html_page_reads_headings_tables_and_web_part_addresses(self):
        text, links = parser.page_body(CANVAS_HTML, None, base="/sites/Student")
        self.assertIn("# Course Registration", text)
        self.assertIn("Register in the period below.", text)
        self.assertIn("Who | When", text)
        self.assertEqual(
            [(link.title, link.url) for link in links],
            [
                (
                    "Registration Schedule",
                    "https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas/SitePages/schedule.aspx",
                )
            ],
        )

    def test_broken_or_empty_bodies_give_empty_text(self):
        for canvas, wiki in (
            ("[not json", None),
            (None, None),
            ("", "<p>Wiki body</p>"),
        ):
            with self.subTest(canvas=canvas):
                text, links = parser.page_body(canvas, wiki, base="/sites/Student")
                self.assertEqual(links, [])
                self.assertEqual(text, "Wiki body" if wiki else "")

    def test_unsafe_link_schemes_are_dropped(self):
        text, links = parser.html_text(
            '<a href="javascript:alert(1)">x</a><a href="data:text/html,x">y</a>'
            '<a href="//evil.example/z">z</a><a href="mailto:a@b.sg">mail</a>'
        )[:2]
        self.assertEqual([link.url for link in links], ["mailto:a@b.sg"])


class SearchTests(unittest.TestCase):
    def test_a_hit_has_a_kind_a_clean_snippet_and_an_absolute_address(self):
        rows, total = parser.search_table(
            search_response(
                [
                    hit(
                        "/sites/Student/dept/sasd/oas/SitePages/Course Registration/main.aspx"
                    )
                ],
                total=9,
            )
        )
        result = parser.search_hit(rows[0])
        self.assertEqual(total, 9)
        self.assertEqual(result.kind, "page")
        self.assertEqual(result.snippet, "Register for courses now")
        self.assertEqual(result.modified, "2026-11-27T01:47:25Z")
        self.assertEqual(
            result.url,
            "https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas/SitePages/Course%20Registration/main.aspx",
        )

    def test_a_list_item_keeps_its_id(self):
        rows, _ = parser.search_table(
            search_response(
                [
                    hit(
                        "/sites/Student/cs/mse/Events/DispForm.aspx?ID=24",
                        contentclass="STS_ListItem_Events",
                    )
                ]
            )
        )
        self.assertTrue(parser.search_hit(rows[0]).url.endswith("/DispForm.aspx?ID=24"))
        self.assertEqual(parser.search_hit(rows[0]).kind, "event")

    def test_a_result_outside_the_intranet_is_dropped(self):
        rows, _ = parser.search_table(
            search_response(
                [
                    hit("/sites/PolicyPortal/SitePages/a.aspx"),
                    hit("/personal/x/Documents/y.docx"),
                ]
            )
        )
        self.assertEqual([parser.search_hit(row) for row in rows], [None, None])

    def test_refiner_counts(self):
        counts = parser.refiner_counts(search_response([]), "FileType")
        self.assertEqual(
            [(c.value, c.count) for c in counts], [("pdf", 40), ("aspx", 12)]
        )
        self.assertEqual(parser.refiner_counts(search_response([]), "Other"), [])


class ListTests(unittest.TestCase):
    def test_catalogue_entries_are_cleaned(self):
        first, second, third = (parser.eservice(item) for item in ESERVICES["value"])
        self.assertEqual(first.description, "Academic record")
        self.assertEqual(first.url, "https://wish.example.edu/audit")
        self.assertEqual(first.schools, ["CCDS", "EEE"])
        self.assertIsNone(second.url)
        self.assertEqual((second.description, second.schools), ("", ["CCDS"]))
        self.assertEqual((third.name, third.categories, third.offices), ("", [], []))

    def test_times_are_shown_in_singapore(self):
        self.assertEqual(
            parser.singapore("2026-12-07T02:30:00Z"), "2026-12-07T10:30+08:00"
        )
        self.assertEqual(
            parser.singapore("2026-12-31T20:00:00Z"), "2027-01-01T04:00+08:00"
        )
        self.assertIsNone(parser.singapore(None))
        self.assertIsNone(parser.singapore("soon"))

    def test_navigation_skips_linkless_headers_but_keeps_children(self):
        items = parser.navigation(
            [
                {
                    "Title": "E-Services",
                    "Url": "http://linkless.header/",
                    "Children": [
                        {
                            "Title": "Library",
                            "Url": "/sites/Student/SitePages/Library.aspx",
                            "Children": [],
                        }
                    ],
                },
                {
                    "Title": "NTULearn",
                    "Url": "https://ntulearn.ntu.edu.sg/",
                    "Children": [],
                },
                {"Title": "", "Url": "/x", "Children": []},
            ]
        )
        self.assertEqual([i.title for i in items], ["E-Services", "NTULearn"])
        self.assertIsNone(items[0].url)
        self.assertEqual(
            items[0].children[0].url,
            "https://entuedu.sharepoint.com/sites/Student/SitePages/Library.aspx",
        )

    def test_page_entries_tell_folders_from_pages_and_skip_outside_paths(self):
        page = parser.page_entry(
            {
                "FileRef": "/sites/Student/SitePages/A B.aspx",
                "Title": "A",
                "FileSystemObjectType": 0,
                "Modified": "2026-01-02T03:04:05Z",
            }
        )
        folder = parser.page_entry(
            {"FileRef": "/sites/Student/SitePages/Guides", "FileSystemObjectType": 1}
        )
        self.assertEqual((page.kind, page.url.endswith("A%20B.aspx")), ("page", True))
        self.assertEqual(folder.kind, "folder")
        self.assertIsNone(
            parser.page_entry({"FileRef": "/sites/Other/SitePages/A.aspx"})
        )
        self.assertIsNone(parser.page_entry({}))


if __name__ == "__main__":
    unittest.main()
