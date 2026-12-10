import unittest

from all_abt_ntu.services.intranet import scope
from all_abt_ntu.services.intranet.models import IntranetError


class ScopeTests(unittest.TestCase):
    def test_addresses_and_paths_name_the_same_place(self):
        expected = "/sites/Student/dept/sasd/oas"
        for value in (
            "https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas",
            "https://entuedu.sharepoint.com/sites/student/dept/sasd/oas/",
            "/sites/Student/dept/sasd/oas",
            "dept/sasd/oas",
            "dept//sasd/oas?x=1#top",
        ):
            with self.subTest(value):
                self.assertEqual(scope.server_path(value), expected)

    def test_encoding_and_sharing_prefix_are_resolved(self):
        self.assertEqual(
            scope.server_path("/:u:/r/sites/Student/SitePages/A%20B.aspx"),
            "/sites/Student/SitePages/A B.aspx",
        )
        self.assertEqual(
            scope.server_path("SitePages/A%20B.aspx"),
            "/sites/Student/SitePages/A B.aspx",
        )

    def test_other_places_are_refused(self):
        for value in (
            "https://entuedu.sharepoint.com/sites/PolicyPortal/SitePages/x.aspx",
            "https://entuedu.sharepoint.com/sites/StudentOther/x",
            "https://entuedu.sharepoint.com/",
            "https://entuedu.sharepoint.com/personal/someone/Documents/x.docx",
            "http://entuedu.sharepoint.com/sites/Student/x",
            "https://example.com/sites/Student/x",
            "https://entuedu.sharepoint.com.example.com/sites/Student/x",
            "https://user@entuedu.sharepoint.com/sites/Student/x",
            "https://entuedu.sharepoint.com:8443/sites/Student/x",
            "//entuedu.sharepoint.com/sites/Student/x",
            "/sites/Student/../PolicyPortal/x",
            "dept/../../other",
            "/sites/Student/%2e%2e/PolicyPortal",
            "dept\\oas",
            "dept/oas\x00",
            "",
            "   ",
        ):
            with self.subTest(value), self.assertRaises(IntranetError):
                scope.server_path(value)

    def test_paths_are_encoded_for_requests(self):
        self.assertEqual(
            scope.literal("/sites/Student/It's here.pdf"),
            "/sites/Student/It%27%27s%20here.pdf",
        )
        self.assertEqual(
            scope.absolute("/sites/Student/A B/Leave-(LOA).aspx"),
            "https://entuedu.sharepoint.com/sites/Student/A%20B/Leave-(LOA).aspx",
        )
        self.assertEqual(scope.odata_string("a'b"), "a''b")


if __name__ == "__main__":
    unittest.main()
