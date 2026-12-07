"""Human and JSON presentations of representative service results."""

from contextlib import redirect_stdout
from io import StringIO
import json
import shlex
import unittest
from unittest.mock import patch

from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.cli.output import render
from all_abt_ntu.cli.renderers import bus, learn, onestop, research, stars
from all_abt_ntu.cli.renderers.common import auth_status, pagination
from all_abt_ntu.services.omnibus.models import Stop, Stops
from datetime import datetime, timezone
from typer.testing import CliRunner


class OutputTests(unittest.TestCase):
    def output(self, value, presenter, *, json_output=False):
        stream = StringIO()
        with redirect_stdout(stream):
            render(value, json_output=json_output, presenter=presenter)
        return stream.getvalue()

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

    def test_registered_courses_include_published_column_names(self):
        value = {
            "registered_courses": [
                {
                    "course_code": "ZZ0001",
                    "Course Title": "Example",
                    "Index No": "10001",
                    "Course AU": "3",
                }
            ]
        }
        output = self.output(value, stars.planner_show)
        for expected in ("ZZ0001", "Example", "10001", "3"):
            self.assertIn(expected, output)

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

    def test_checkout_preview_selects_review_details(self):
        value = {
            "checkout_id": "temporary-secret-id",
            "source_url": "private-source",
            "items": [{"title": "Example", "quantity": 2, "price_label": "$10"}],
            "delivery_address": "Example address",
        }
        output = self.output(value, onestop.checkout_preview)
        for expected in ("Example", "$10", "Example address"):
            self.assertIn(expected, output)
        self.assertNotIn("temporary-secret-id", output)
        self.assertNotIn("private-source", output)

    def test_checkout_link_does_not_claim_payment_completed(self):
        value = {
            "title": "Fee",
            "checkout_url": "https://example.invalid",
            "requires_browser_completion": True,
        }
        output = self.output(value, onestop.payments_checkout_link)
        self.assertIn("https://example.invalid", output)
        self.assertIn("Requires browser completion: Yes", output)

    def test_saved_cart_shows_portal_records(self):
        data = {
            "records": [
                {
                    "record_id": "cart-item",
                    "title": "Example request",
                    "fields": [{"label": "Quantity", "value": "2"}],
                }
            ]
        }
        output = self.output(data, onestop.cart_saved_show)
        self.assertIn("Example request", output)
        self.assertIn("Quantity", output)
        self.assertNotIn("Records 1", output)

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
