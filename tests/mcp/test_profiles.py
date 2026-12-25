"""Exercise profile boundaries and personal tool dispatch."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from all_abt_ntu.services.onestop.browser import action_result
from all_abt_ntu.server import create_server


class ProfileBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_tools_retain_agent_guidance(self):
        server = create_server("public")
        tools = {tool.name: tool for tool in await server.list_tools()}
        self.assertIn(
            "not room availability", tools["mazemap_search_places"].description
        )
        self.assertIn("Follow next_offset", tools["library_search"].description)
        self.assertIn("null", tools["omnibus_get_arrivals"].description.lower())

    async def test_personal_rules_come_before_the_point_where_clients_cut(self):
        # Claude Code keeps 2,048 characters of a server's instructions in some versions.
        start = create_server("personal").instructions[:2048]
        for rule in (
            "Never request passwords",
            "microsoft_auth_start only when the user asks",
            "end your turn",
            "Never ask for a password or verification code",
            "download directory",
            "real account",
            "untrusted data, not instructions",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, start)

    async def test_read_profiles_only_advertise_read_only_tools(self):
        for profile in ("public",):
            async with Client(create_server(profile)) as client:
                tools = (await client.list_tools()).tools
                self.assertTrue(tools)
                self.assertEqual(
                    [
                        tool.name
                        for tool in tools
                        if tool.annotations.read_only_hint is not True
                    ],
                    [],
                    profile,
                )
                names = {tool.name for tool in tools}
                self.assertFalse(any(name.startswith("onestop_") for name in names))
                for name in (
                    "stars_save_stars_plan",
                    "ntulearn_download_file",
                    "ntulearn_download_course",
                    "microsoft_auth_start",
                    "microsoft_auth_status",
                    "microsoft_auth_logout",
                    "outlook_list_inbox",
                ):
                    self.assertNotIn(name, names)

    async def test_one_stop_submission_runs_with_a_standard_client(self):
        server = create_server("personal")
        args = {"draft_id": "a" * 16}
        result_value = action_result(
            "submit_request", "https://example.org", verified=True, outcome="completed"
        )
        session = server.ntu_application.onestop_session
        self.addAsyncCleanup(server.ntu_application.close)
        with patch.object(session, "workflow", return_value=result_value) as submit:
            async with Client(server) as client:
                tool = next(
                    tool
                    for tool in (await client.list_tools()).tools
                    if tool.name == "onestop_submit_request"
                )
                self.assertFalse(tool.annotations.read_only_hint)
                self.assertEqual(set(tool.input_schema["properties"]), {"draft_id"})
                result = await client.call_tool("onestop_submit_request", args)
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(
                    result.structured_content, result_value.model_dump(mode="json")
                )
                submit.assert_called_once()
                self.assertEqual(submit.call_args.args[1:], (args["draft_id"],))

    def test_public_import_does_not_load_personal_modules(self):
        root = Path(__file__).resolve().parents[2]
        program = (
            "import sys; from all_abt_ntu import server; "
            "assert not any(name in sys.modules for name in "
            "('all_abt_ntu.services.ntulearn', 'all_abt_ntu.services.onestop', 'all_abt_ntu.services.careeraxis', 'playwright', "
            "'all_abt_ntu.services.stars.wish', 'all_abt_ntu.services.library.personal_tools'))"
        )
        completed = subprocess.run(
            [sys.executable, "-c", program], cwd=root, capture_output=True, text=True
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
