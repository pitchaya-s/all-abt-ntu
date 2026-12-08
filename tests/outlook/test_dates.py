"""Read the dates Outlook displays without guessing at the ones it leaves open."""

from datetime import date
import unittest

from all_abt_ntu.services.outlook.browser.mail.dates import date_order, iso_time


TODAY = date(2026, 12, 8)


class OutlookDateTests(unittest.TestCase):
    def test_a_weekday_or_an_impossible_month_settles_the_order(self):
        for text, expected in (
            ("Tue 12/8/2026 8:04 AM", "2026-12-08T08:04"),
            ("Tue 8/12/2026 8:04 AM", "2026-12-08T08:04"),
            ("Mon 9/28/2026 2:56 PM", "2026-09-28T14:56"),
            ("Sat 12/5/2026 12:05 AM", "2026-12-05T00:05"),
            ("Sat 12/5/2026 12:05 PM", "2026-12-05T12:05"),
            ("Wed 2/12/2026 17:30", "2026-12-02T17:30"),
            ("9/25/2026", "2026-09-25"),
            ("25/9/2026", "2026-09-25"),
            ("9/9/2026", "2026-09-09"),
        ):
            with self.subTest(text=text):
                self.assertEqual(iso_time(text, TODAY), expected)

    def test_a_date_without_its_year_is_placed_by_its_weekday(self):
        self.assertEqual(iso_time("Fri 11/27", TODAY), "2026-11-27")
        # The same date a year earlier fell on another weekday.
        self.assertEqual(iso_time("Sat 12/27", TODAY), "2025-12-27")
        self.assertEqual(iso_time("Fri 1/1", date(2025, 12, 31)), None)
        self.assertEqual(iso_time("Thu 1/1", date(2025, 12, 31)), "2026-01-01")
        self.assertIsNone(iso_time("11/27", TODAY))

    def test_text_that_leaves_the_date_open_gives_nothing(self):
        for text in (
            None,
            "",
            "9:42 PM",
            "Mon 9:42 PM",
            "Yesterday",
            "8/3/2026",
            # 12 March and 3 December 2026 are both Thursdays.
            "Thu 3/12/2026 17:30",
            "Mon 13/13/2026",
            "Tue 12/8/2026 25:00",
            "Tue 12/8/2026 0:30 PM",
        ):
            with self.subTest(text=text):
                self.assertIsNone(iso_time(text, TODAY))

    def test_a_list_tells_which_order_its_mailbox_uses(self):
        month_first = ["Tue 12/8/2026 8:04 AM", "9:42 PM", None, "9/25/2026"]
        self.assertEqual(date_order(month_first, TODAY), "MD")
        self.assertEqual(iso_time("8/3/2026", TODAY, "MD"), "2026-08-03")
        self.assertEqual(date_order(["25/9/2026", "Tue 8/12/2026"], TODAY), "DM")
        self.assertEqual(iso_time("8/3/2026", TODAY, "DM"), "2026-03-08")
        # Dates that disagree, or that could be read either way, settle nothing.
        self.assertIsNone(date_order(["9/25/2026", "25/9/2026"], TODAY))
        self.assertIsNone(date_order(["8/3/2026", "9:42 PM"], TODAY))


if __name__ == "__main__":
    unittest.main()
