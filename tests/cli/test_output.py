"""Human and JSON presentations of representative service results."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product
import json
import shlex
import unittest
from unittest.mock import patch

from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.cli.common import fail
from all_abt_ntu.cli.output import render
from all_abt_ntu.cli.renderers import (
    bus,
    inplace,
    intranet,
    learn,
    library,
    onestop,
    outlook,
    research,
    stars,
)
from all_abt_ntu.cli.renderers.common import auth_status, pagination, table
from all_abt_ntu.services.omnibus.models import Stop, Stops
from datetime import datetime, timezone
from rich.console import Console
import typer
from typer.testing import CliRunner


class OutputTests(unittest.TestCase):
    def output(self, value, presenter, *, json_output=False):
        stream = StringIO()
        with redirect_stdout(stream):
            render(value, json_output=json_output, presenter=presenter)
        return stream.getvalue()

    def test_upstream_text_cannot_control_the_terminal(self):
        # A clipboard write, a screen clear, and the same introducer as one character.
        hostile = "Hi \x1b]52;c;ZXZpbA==\x07\x1b[2J\x9b31m\ttab\nline"
        data = {"announcements": [{"title": hostile, "body": hostile}]}
        for presenter in (learn.announcements, None):
            with self.subTest(presenter=presenter):
                output = self.output(data, presenter)
                self.assertNotRegex(output, r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
                self.assertIn("Hi ", output)
                self.assertIn("line", output)
        encoded = self.output(data, None, json_output=True)
        self.assertNotRegex(encoded, r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
        self.assertEqual(json.loads(encoded), data)

    def test_a_date_past_the_booking_window_is_not_named_as_its_end(self):
        data = {
            "date": "2027-01-12",
            "title": "Example Room",
            "spaces": [{"item_id": "1", "name": "R1", "slots": []}],
            "window_end": True,
        }
        output = " ".join(self.output(data, library.facilities_schedule).split())
        self.assertIn("no bookings after 2027-01-12, and possibly none on it", output)
        output = self.output(data | {"window_end": False}, library.facilities_schedule)
        self.assertNotIn("bookings", output)

    def test_no_terminal_width_drops_a_column_or_breaks_an_identifier(self):
        row = {
            "title": "An example title of several words",
            "authors": ["Somebody, Example"],
            "publication_dates": ["2015"],
            "resource_types": ["books"],
            "availability_label": "Not available",
            "record_id": "alma991008214229705146",
            "context": "LC",
            "url": "https://example.invalid/" + "a" * 60,
        }
        # Older Windows consoles draw a table with other characters.
        for width, legacy in product((30, 80, 100, 120, 130, 160, 240), (False, True)):
            with self.subTest(width=width, legacy=legacy):
                stream = StringIO()
                table(
                    Console(
                        file=stream,
                        width=width,
                        markup=False,
                        emoji=False,
                        legacy_windows=legacy,
                    ),
                    "Records",
                    [row, row],
                    tuple(row),
                )
                output = stream.getvalue()
                self.assertEqual(output.count(row["record_id"]), 2)
                self.assertEqual(output.count(row["url"]), 2)
                self.assertEqual(output.count("LC"), 2)
                if "┘" in output:
                    self.assertTrue(output.rstrip().endswith("┘"))
                    self.assertLessEqual(max(map(len, output.splitlines())), width)
                else:
                    self.assertIn("  Context: LC", output)

    def test_text_that_looks_like_an_emoji_code_is_left_alone(self):
        for presenter in (learn.announcements, None):
            with self.subTest(presenter=presenter):
                output = self.output(
                    {"announcements": [{"title": "cdi:a:100", "body": "1:100:5"}]},
                    presenter,
                )
                self.assertIn("cdi:a:100", output)
                self.assertIn("1:100:5", output)

    def test_intranet_results_keep_addresses_whole_and_name_the_next_page(self):
        url = "https://entuedu.sharepoint.com/sites/Student/" + "a" * 120 + ".pdf"
        output = self.output(
            {
                "total": 348,
                "results": [
                    {
                        "title": "Example guide",
                        "url": url,
                        "kind": "document",
                        "site": "Example Office",
                        "modified": "2026-10-19T02:43:14Z",
                        "snippet": "About the guide",
                    }
                ],
                "next_start": 1,
            },
            intranet.search,
        )
        self.assertIn(url, output)
        self.assertIn("document · Example Office · changed 2026-10-19", output)
        self.assertIn("More results: --start 1", output)
        cursor = "Paged=TRUE&p_Modified=20261111%2010%3a05%3a25&" + "p" * 90
        output = self.output(
            {"pages": [], "next_cursor": cursor, "site": "x"}, intranet.pages
        )
        self.assertEqual(
            shlex.split(output.split("--cursor", 1)[1].splitlines()[0]), [cursor]
        )
        output = self.output(
            {"events": [], "sites_failed": 2, "truncated": True}, intranet.events
        )
        self.assertIn("More events match", output)
        self.assertIn("2 site(s) could not be read", output)

    def test_inplace_opportunities_show_dates_places_and_the_next_page(self):
        output = self.output(
            {
                "total": 140,
                "opportunities": [
                    {
                        "opportunity_id": "a3946437-9e39-41e6-bd63-08df4223532d",
                        "name": "Example volunteering",
                        "agency": "Example Agency",
                        "type": "Volunteering Opportunity",
                        "new": True,
                        "starts": "2027-01-25T00:00:00+08:00",
                        "ends": "2027-11-12T23:59:00+08:00",
                        "durations": ["40 hours"],
                        "applications_open": "2027-01-09T09:00:00+08:00",
                        "applications_close": None,
                        "can_apply": False,
                        "places": 6,
                        "places_available": 0,
                    }
                ],
                "next_offset": 1,
            },
            inplace.opportunities,
        )
        for expected in (
            "Example Agency · Volunteering Opportunity · New",
            "2027-01-25 00:00 to 2027-11-12 23:59 · 40 hours",
            "Applications: 2027-01-09 09:00; cannot apply now",
            "Places available: 0 of 6",
            "ID: a3946437-9e39-41e6-bd63-08df4223532d",
            "More results: --offset 1",
        ):
            self.assertIn(expected, output)

    def test_outlook_listings_keep_identifiers_and_cursors_whole(self):
        message_id = "AAQkAGI2" * 10 + "="
        cursor = f"1|45|conversation:{message_id}"
        output = self.output(
            {
                "view": "focused",
                "total_in_view": 45,
                "complete": False,
                "inbox_unread_count": 2,
                "messages": [
                    {
                        "message_id": message_id,
                        "sender": "Example Sender",
                        "subject": "Example subject",
                        "received": "Mon 2:15 PM",
                        "preview": "An example preview",
                        "unread": True,
                        "pinned": False,
                        "display_lines": ["Example Sender", "Example subject"],
                    },
                    {"message_id": None, "display_lines": ["A row", "of its own"]},
                ],
                "next_cursor": cursor,
            },
            outlook.messages,
        )
        self.assertIn(
            "Example subject\n  Example Sender · Mon 2:15 PM · Unread", output
        )
        self.assertIn(f"  ID: {message_id}\n", output)
        self.assertIn("of its own", output)
        self.assertEqual(
            shlex.split(output.split("--cursor", 1)[1].splitlines()[0]), [cursor]
        )

    def test_outlook_messages_say_how_to_read_on(self):
        output = self.output(
            {
                "subject": "Example thread",
                "message_count": 5,
                "message_offset": 2,
                "messages": [
                    {
                        "item_id": "AAexample",
                        "sender": "Example Sender",
                        "to": ["First Person", "Second Person"],
                        "received": "Mon 12/7/2026 9:01 AM",
                        "body": "Hello",
                        "next_body_offset": 300,
                        "attachments": [{"name": "notes.pdf", "size": "345 KB"}],
                    }
                ],
                "undisplayed_messages": 1,
                "next_message_offset": 3,
            },
            outlook.conversation,
        )
        for expected in (
            "Message 3 of 5",
            "From: Example Sender",
            "To: First Person, Second Person",
            "--message-offset 2 --body-offset 300",
            "Attachment: notes.pdf (345 KB)",
            "Item ID: AAexample",
            "did not show 1 more message",
            "More messages: --message-offset 3",
        ):
            self.assertIn(expected, output)

    def test_error_text_cannot_control_the_terminal(self):
        stream = StringIO()
        with redirect_stderr(stream), self.assertRaises(typer.Exit):
            fail(RuntimeError("Refused \x1b]0;title\x07 by the service"))
        self.assertEqual(stream.getvalue(), "Error: Refused ]0;title by the service\n")

    def test_courses_only_show_selected_fields(self):
        data = {
            "courses": [
                {
                    "id": "_100_1",
                    "course_code": "ZZ0001",
                    "name": "Example",
                    "available": "Yes",
                    "role": "Student",
                    "organization": False,
                }
            ],
            "next_offset": None,
            "cached": True,
        }
        output = self.output(data, learn.courses_default)
        for expected in ("_100_1", "ZZ0001", "Example"):
            self.assertIn(expected, output)
        for unwanted in ("Courses 1", "Role", "Organization", "Cached"):
            self.assertNotIn(unwanted, output)
        self.assertEqual(
            json.loads(self.output(data, learn.courses_default, json_output=True)), data
        )

    def test_announcements_show_full_body_under_actual_title(self):
        body = "A full announcement. " * 25 + "THE END"
        data = {
            "announcements": [
                {"id": "a", "title": "Welcome", "body": body, "created": "2026-01-01"}
            ],
            "next_offset": None,
        }
        output = self.output(data, learn.announcements)
        self.assertIn("Welcome", output)
        self.assertIn("THE END", output)
        self.assertNotIn("Announcements 1", output)
        self.assertNotIn("use --json", output)
        self.assertEqual(
            json.loads(self.output(data, learn.announcements, json_output=True)), data
        )

    def test_routes_and_stops_hide_transport_metadata(self):
        data = {
            "routes": [{"route_code": "Blue", "is_lta_service": False}],
            "colors": [{"color_code": "0054A6"}],
            "source_urls": ["private-source"],
        }
        output = self.output(data, bus.routes)
        self.assertIn("Blue", output)
        self.assertNotIn("0054A6", output)
        self.assertNotIn("private-source", output)
        self.assertEqual(
            json.loads(self.output(data, bus.routes, json_output=True)), data
        )
        stops = {
            "stops": [
                {"name": "Hall 1", "stop_code": "12345", "route_code": "Blue"},
                {"name": "Hall 1", "stop_code": "12345", "route_code": "Red"},
            ],
            "total_count": 2,
            "next_offset": None,
        }
        output = self.output(stops, bus.stops)
        self.assertIn("Hall 1", output)
        self.assertIn("Blue, Red", output)
        self.assertNotIn("12345", output)
        self.assertEqual(
            json.loads(self.output(stops, bus.stops, json_output=True)), stops
        )

    def test_lta_arrivals_show_stop_names_and_readable_estimates(self):
        data = {
            "lta_arrivals": [
                {
                    "service_no": "179",
                    "stop_name": "Example Hall",
                    "stop_code": "54321",
                    "eta_minutes": "0",
                    "next_eta_minutes": "5",
                    "load": "SEA",
                },
                {"service_no": "179A", "stop_name": "Example Hall"},
            ]
        }
        output = self.output(data, bus.arrivals)
        for expected in ("Example Hall", "Due", "5 min", "Seats available"):
            self.assertIn(expected, output)
        self.assertRegex(output, r"179A\s+│\s+Example Hall\s+│\s+-\s+│")
        self.assertNotIn("54321", output)
        self.assertEqual(
            json.loads(self.output(data, bus.arrivals, json_output=True)), data
        )

    def test_shuttle_arrivals_show_units_and_missing_predictions(self):
        data = {
            "shuttle_arrivals": [
                {
                    "route_code": "Blue",
                    "stop_name": "Hall 6",
                    "eta": "0",
                    "next_eta": "6",
                },
                {"route_code": "Grey", "stop_name": "Hall 6", "eta": None},
            ]
        }
        output = self.output(data, bus.arrivals)
        for expected in ("Hall 6", "Due", "6 min"):
            self.assertIn(expected, output)
        self.assertRegex(output, r"Grey\s+│\s+Hall 6\s+│\s+-\s+│")

    def test_arrivals_explain_stop_misses_and_route_coverage(self):
        data = {"stop_query": "[North Spine]", "route_filter": "Blue"}
        output = self.output(data, bus.arrivals)
        self.assertIn('No stops match "[North Spine]" on route Blue.', output)
        self.assertIn("ntu bus stops --route Blue", output)
        output = self.output(
            {**data, "routes_without_stop_data": ["Blue"]}, bus.arrivals
        )
        self.assertIn("No stop data available for: Blue", output)
        self.assertNotIn("No stops match", output)

    def test_oai_continuation_quotes_token_and_keeps_header_mode(self):
        token = "start here & [data] ' " + "x" * 100
        data = {"pagination": {"resumption_token": token}, "headers_only": True}
        output = self.output(data, pagination)
        self.assertEqual(
            shlex.split(output.strip().removeprefix("More results: ")),
            ["--token", token, "--headers-only"],
        )

    def test_auth_status_labels_session_sources_in_terminal_only(self):
        data = {"session_verified": True, "authentication_method": "browser_cookie"}
        self.assertIn("Browser session", self.output(data, auth_status))
        self.assertEqual(
            json.loads(self.output(data, auth_status, json_output=True)), data
        )

    def test_readable_results_keep_machine_fields_in_json(self):
        examples = (
            (
                {"users": [{"name": "Example Student", "id": "_900_1"}]},
                learn.users,
                "Example Student",
                "_900_1",
            ),
            (
                {
                    "files": [
                        {
                            "name": "Notes.pdf",
                            "size_bytes": 1_200_000,
                            "file_id": "internal-file",
                        }
                    ]
                },
                research.bundle_files,
                "1.2 MB",
                "internal-file",
            ),
        )
        for data, presenter, expected, internal in examples:
            with self.subTest(expected=expected):
                output = self.output(data, presenter)
                self.assertIn(expected, output)
                self.assertNotIn(internal, output)
                self.assertEqual(
                    json.loads(self.output(data, presenter, json_output=True)), data
                )

    def test_stops_collect_other_pages_without_changing_json(self):
        def stop(route):
            return Stop(
                name="Hall 1",
                stop_code="Hall 1",
                route_code=route,
                is_lta_service=False,
            )

        common = {"retrieved_at": datetime.now(timezone.utc), "source_urls": []}
        page = Stops(**common, stops=[stop("Blue")], total_count=2, next_offset=1)
        all_stops = Stops(**common, stops=[stop("Blue"), stop("Red")], total_count=2)
        runner = CliRunner()
        with patch(
            "all_abt_ntu.cli.commands.bus.invoke", side_effect=[page, all_stops]
        ):
            result = runner.invoke(create_app(), ["bus", "stops", "--limit", "1"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Blue, Red", result.output)
        with patch("all_abt_ntu.cli.commands.bus.invoke", return_value=page):
            result = runner.invoke(
                create_app(), ["bus", "stops", "--limit", "1", "--json"]
            )
        self.assertEqual(len(json.loads(result.output)["stops"]), 1)

    def test_actual_plan_numbers_and_nested_schedule_remain_visible(self):
        value = {
            "saved_plans": [
                {
                    "plan_number": 1,
                    "status": "saved",
                    "sessions": [
                        {
                            "course_code": "ZZ0001",
                            "day": "MON",
                            "start_time": "09:30",
                            "end_time": "10:30",
                            "venue": "LT1",
                        }
                    ],
                }
            ]
        }
        output = self.output(value, stars.planner_show)
        for expected in ("Plan 1", "ZZ0001", "MON", "09:30", "LT1"):
            self.assertIn(expected, output)

    def test_registered_courses_and_all_their_classes_are_shown(self):
        value = {
            "registered_courses": [
                {
                    "course_code": "ZZ0001",
                    "Title": "Example",
                    "Index Number": "10001",
                    "AU": "3",
                    "Course Type": "Core",
                    "Status": "Waitlist",
                }
            ],
            "registered_sessions": [
                {"course_code": "ZZ0001", "day": "WED", "venue": venue}
                for venue in ("ONLINE", "ROOM 1")
            ],
        }
        output = self.output(value, stars.planner_show)
        for expected in ("Example", "10001", "Core", "Waitlist", "ONLINE", "ROOM 1"):
            self.assertIn(expected, output)

    def test_ntulearn_times_are_shown_in_singapore_time(self):
        # 23:59 on the last day of the year, which Blackboard states in UTC.
        item = {"title": "Essay", "start": "2026-12-31T15:59:00Z", "end": None}
        for presenter, value in (
            (learn.calendar, {"items": [item]}),
            (learn.digest, {"upcoming": [item]}),
            (
                learn.grades,
                {"columns": [{"id": "a", "name": "Essay 1", "due": item["start"]}]},
            ),
            (
                learn.announcements,
                {"announcements": [{"title": "x", "created": item["start"]}]},
            ),
        ):
            with self.subTest(presenter=presenter):
                output = self.output(value, presenter)
                self.assertIn("2026-12-31 23:59", output)
                self.assertIn("Singapore time", output)
        self.assertIn(
            item["start"], self.output({"items": [item]}, None, json_output=True)
        )

    def test_grades_include_feedback_and_unmatched_grade_pages(self):
        value = {
            "columns": [{"id": "a", "name": "Assignment", "possible_score": 10}],
            "grades": [
                {"column_id": "a", "score": 8, "feedback": "Well done"},
                {"column_id": "b", "score": 7},
            ],
        }
        output = self.output(value, learn.grades)
        for expected in ("Assignment", "Well done", "b", "7"):
            self.assertIn(expected, output)

    def test_degree_audit_displays_published_table_without_duplicate_metadata(self):
        value = {
            "requirements": [
                {
                    "section": "Core",
                    "headers": ["Name", "Balance AU"],
                    "records": [{"Name": "Example", "Balance AU": "3"}],
                }
            ]
        }
        output = self.output(value, stars.audit)
        self.assertIn("Core", output)
        self.assertIn("Balance AU", output)
        self.assertIn("Example", output)
        self.assertNotIn("Headers", output)
        self.assertNotIn("Records 1", output)

    def test_appointment_preview_shows_booking_rules_not_draft_ids(self):
        value = {
            "draft_id": "temporary-secret-id",
            "date": "2030-01-02",
            "duration_minutes": 15,
            "future_bookable_days": 14,
            "bookable_weekdays": "12345",
            "slots": [{"slot_id": "temporary-slot-id", "label": "09:00 – 09:15"}],
        }
        output = self.output(value, onestop.appointment_preview)
        for expected in ("2030-01-02", "15", "14", "12345"):
            self.assertIn(expected, output)
        self.assertNotIn("temporary-secret-id", output)
        self.assertNotIn("temporary-slot-id", output)

    def test_checkout_link_does_not_claim_payment_completed(self):
        value = {
            "title": "Fee",
            "checkout_url": "https://example.invalid",
            "requires_browser_completion": True,
        }
        output = self.output(value, onestop.payments_checkout_link)
        self.assertIn("https://example.invalid", output)
        self.assertIn("Requires browser completion: Yes", output)

    def test_oai_metadata_uses_identifiers_and_continuation(self):
        data = {
            "records": [
                {
                    "identifier": "oai:example:1",
                    "metadata": {
                        "dc.title": [{"value": "Example paper", "language": None}]
                    },
                }
            ],
            "pagination": {"next_offset": 10},
        }
        output = self.output(data, research.oai_records)
        self.assertIn("oai:example:1", output)
        self.assertIn("Example paper", output)
        self.assertIn("--offset 10", output)
        self.assertNotIn("Records 1", output)


if __name__ == "__main__":
    unittest.main()
