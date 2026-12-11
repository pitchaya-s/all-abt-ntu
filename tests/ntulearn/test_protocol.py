import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from all_abt_ntu.server import create_server

mcp = create_server("personal")
from all_abt_ntu.services.ntulearn.models import LearnError
from .fixtures import CONTENT, COURSE, SECRET


ROOT = Path(__file__).resolve().parents[2]
SERVER = Path(__file__).with_name("protocol_server.py")


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_discovery_schemas_calls_and_errors(self):
        with tempfile.TemporaryDirectory() as cwd:
            params = StdioServerParameters(
                command=sys.executable,
                args=[str(SERVER)],
                cwd=cwd,
                env={
                    "PYTHONPATH": str(ROOT / "src"),
                    "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
                    # MCP downloads may only be saved inside this directory.
                    "NTU_DOWNLOAD_DIR": cwd,
                },
            )
            async with Client(params) as client:
                listing = await client.list_tools()
                self.assertEqual(
                    len([t for t in listing.tools if t.name.startswith("ntulearn_")]),
                    21,
                )
                by_name = {tool.name: tool for tool in listing.tools}
                self.assertNotIn("register_courses", by_name)
                side_effects = {
                    "ntulearn_download_file",
                    "ntulearn_download_video",
                    "ntulearn_download_course",
                    "stars_save_stars_plan",
                    "microsoft_auth_start",
                    "microsoft_auth_logout",
                    "intranet_download_file",
                    "library_download_exam_paper",
                    "inplace_get_opportunity",
                    "inplace_read_file",
                    "inplace_download_file",
                    "inplace_shortlist_opportunity",
                    "outlook_read_message",
                    "outlook_send_message",
                    "outlook_mark_as_read",
                    "outlook_mark_as_unread",
                    "outlook_pin_message",
                    "outlook_unpin_message",
                    "outlook_move_message",
                    "outlook_archive_message",
                    "outlook_delete_message",
                    "outlook_reply_message",
                    "outlook_forward_message",
                    "outlook_create_draft",
                    "outlook_download_attachment",
                    "outlook_create_calendar_event",
                    "outlook_update_calendar_event",
                    "outlook_delete_calendar_event",
                    "outlook_create_contact",
                    "outlook_update_contact",
                    "outlook_delete_contact",
                    "outlook_create_task",
                    "outlook_rename_task",
                    "outlook_set_task_completion",
                    "outlook_delete_task",
                    "outlook_workspace_action",
                }
                for tool in listing.tools:
                    Draft202012Validator.check_schema(tool.output_schema)
                    if not tool.name.startswith("onestop_"):
                        self.assertEqual(
                            tool.annotations.read_only_hint,
                            tool.name not in side_effects,
                        )
                for name, arguments in [
                    ("ntulearn_auth_status", {}),
                    ("ntulearn_list_courses", {"limit": 1}),
                    ("ntulearn_get_course_contents", {"course_id": "sc0001"}),
                    (
                        "ntulearn_get_course_contents",
                        {"course_id": COURSE, "parent_id": CONTENT},
                    ),
                    ("ntulearn_get_announcements", {"course_id": COURSE}),
                    (
                        "ntulearn_get_calendar",
                        {
                            "since": "2026-10-22T00:00:00Z",
                            "until": "2026-11-01T00:00:00Z",
                        },
                    ),
                    ("ntulearn_get_gradebook", {"course_id": COURSE}),
                    (
                        "ntulearn_get_content_attachments",
                        {"course_id": COURSE, "content_id": "_202_1"},
                    ),
                    (
                        "ntulearn_get_upcoming",
                        {
                            "since": "2026-10-22T00:00:00Z",
                            "until": "2026-11-01T00:00:00Z",
                        },
                    ),
                    (
                        "ntulearn_read_file_content",
                        {
                            "course_id": COURSE,
                            "content_id": "_202_1",
                            "attachment_id": "_500_1",
                        },
                    ),
                    ("ntulearn_list_messages", {}),
                    (
                        "ntulearn_read_message",
                        {
                            "message_id": "_801_1",
                            "course_id": COURSE,
                            "conversation_id": "_800_1",
                        },
                    ),
                    ("ntulearn_list_course_users", {"course_id": COURSE}),
                    ("ntulearn_list_course_groups", {"course_id": COURSE}),
                    (
                        "ntulearn_get_group_members",
                        {"course_id": COURSE, "group_id": "_600_1"},
                    ),
                    (
                        "ntulearn_search_course_content",
                        {"course_id": COURSE, "query": "slides"},
                    ),
                    ("ntulearn_search_all_courses", {"query": "slides"}),
                    ("ntulearn_get_content_tree", {"course_id": COURSE}),
                    (
                        "ntulearn_download_file",
                        {
                            "course_id": COURSE,
                            "content_id": "_202_1",
                            "attachment_id": "_500_1",
                            "destination": str(Path(cwd) / "single.txt"),
                        },
                    ),
                    (
                        "ntulearn_download_course",
                        {"course_id": COURSE, "destination": str(Path(cwd) / "course")},
                    ),
                    ("ntulearn_whats_new", {"course_ids": [COURSE]}),
                ]:
                    result = await client.call_tool(name, arguments)
                    self.assertFalse(result.is_error, name)
                    if arguments.get("course_id") == "sc0001":
                        self.assertEqual(result.structured_content["course_id"], COURSE)
                    Draft202012Validator(by_name[name].output_schema).validate(
                        result.structured_content
                    )
                    self.assertEqual(
                        json.loads(result.content[0].text), result.structured_content
                    )
                    self.assertNotIn(SECRET, json.dumps(result.structured_content))
                for name, arguments in [
                    ("ntulearn_list_courses", {"limit": 0}),
                    ("ntulearn_get_course_contents", {"course_id": "../../escape"}),
                    (
                        "ntulearn_get_calendar",
                        {
                            "since": "2026-01-01T00:00:00",
                            "until": "2026-01-02T00:00:00",
                        },
                    ),
                    (
                        "ntulearn_search_course_content",
                        {"course_id": COURSE, "query": " "},
                    ),
                    (
                        "ntulearn_get_content_tree",
                        {"course_id": COURSE, "max_depth": 11},
                    ),
                    ("ntulearn_list_messages", {"folder": "trash"}),
                    (
                        "ntulearn_read_message",
                        {"message_id": "_801_1", "course_id": COURSE},
                    ),
                    (
                        "ntulearn_read_file_content",
                        {
                            "course_id": COURSE,
                            "content_id": "_202_1",
                            "attachment_id": "_missing_1",
                        },
                    ),
                    ("unknown_tool", {}),
                ]:
                    result = await client.call_tool(name, arguments)
                    self.assertTrue(result.is_error)
                    self.assertIsNone(result.structured_content)
                self.assertEqual((await client.list_resources()).resources, [])
                self.assertEqual(
                    (await client.list_resource_templates()).resource_templates, []
                )

    async def test_backend_errors_are_sanitized_in_tool_results(self):
        async with Client(mcp) as client:
            for error in [
                RuntimeError(SECRET),
                LearnError("NTULearn denied access (HTTP 403)."),
            ]:
                with patch.object(
                    mcp.ntu_application.learn, "list_courses", side_effect=error
                ):
                    result = await client.call_tool("ntulearn_list_courses", {})
                    self.assertTrue(result.is_error)
                    self.assertNotIn(SECRET, result.content[0].text)
