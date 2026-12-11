import asyncio
import os
import subprocess
import sys
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import PropertyMock, patch

import httpx2
from jsonschema import Draft202012Validator
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from all_abt_ntu.public_http_server import create_app
from all_abt_ntu.public_http_server import PublicServer
from tests.faculty.fixtures import fake_get as faculty_get
from tests.library.fixtures import fake_get as library_get
from tests.mazemap.fixtures import fake_get as map_get
from tests.news.fixtures import ARTICLE_URL
from tests.news.fixtures import fake_get as news_get
from tests.omnibus.fixtures import FixtureClient as OmnibusFixtureClient
from tests.drntu.fixtures import fake_get as repository_get
from tests.drntu.oai_fixtures import fake_get as oai_get
from tests.service.fixtures import fake_get as service_get
from tests.stars.mcp_fixtures import COURSE

HEADERS = {
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2025-11-25",
}
COUNTS = {
    "stars": 11,
    "mazemap": 5,
    "drntu": 12,
    "library": 5,
    "faculty": 2,
    "news": 3,
    "service": 2,
    "omnibus": 5,
}


class ToolRateLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_expensive_tool_stops_at_limit_and_recovers(self):
        server = PublicServer("rate-test")
        calls = []

        @server.tool(name="service_search")
        def search() -> dict[str, bool]:
            calls.append(True)
            return {"ok": True}

        with patch.object(server, "_clock", return_value=100.0) as clock:
            async with Client(server) as client:
                for _ in range(10):
                    self.assertFalse(
                        (await client.call_tool("service_search", {})).is_error
                    )
                self.assertTrue((await client.call_tool("service_search", {})).is_error)
                self.assertEqual(len(calls), 10)
                clock.return_value = 160.0
                self.assertFalse(
                    (await client.call_tool("service_search", {})).is_error
                )
                self.assertEqual(len(calls), 11)

    async def test_invalid_calls_do_not_use_up_the_limit(self):
        server = PublicServer("rate-test")
        calls = []

        @server.tool(name="service_search")
        def search(limit: int) -> dict[str, bool]:
            calls.append(limit)
            return {"ok": True}

        with patch.object(server, "_clock", return_value=100.0):
            async with Client(server) as client:
                for _ in range(25):
                    rejected = await client.call_tool(
                        "service_search", {"limit": "many"}
                    )
                    self.assertTrue(rejected.is_error)
                    self.assertIn("Invalid arguments", rejected.content[0].text)
                for _ in range(10):
                    accepted = await client.call_tool("service_search", {"limit": 1})
                    self.assertFalse(accepted.is_error)
                limited = await client.call_tool("service_search", {"limit": 1})
                self.assertIn("rate-limited", limited.content[0].text)
        self.assertEqual(calls, [1] * 10)


def payload(method="tools/list", params=None):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        **({"params": params} if params is not None else {}),
    }


def http_client(app=None):
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app or create_app()),
        base_url="http://localhost",
    )


class PublicHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_clients_discovery_calls_schemas_and_resources(self):
        from all_abt_ntu.application import Application

        application = Application()
        self.addAsyncCleanup(application.close)
        omnibus = OmnibusFixtureClient()
        self.addCleanup(omnibus.close)
        with ExitStack() as stack:
            stack.enter_context(
                patch.object(
                    Application,
                    "omnibus",
                    new_callable=PropertyMock,
                    return_value=omnibus,
                )
            )
            for target, attribute, data in [
                (application.faculty.http, "get", faculty_get),
                (application.library.http, "get", library_get),
                (
                    application.mazemap,
                    "_get",
                    lambda *args, **kwargs: nullcontext(map_get(*args, **kwargs)),
                ),
                (application.news.http, "get", news_get),
                (application.research, "get", repository_get),
                (application.campus_services.http, "get", service_get),
                (application.research_oai, "get", oai_get),
            ]:
                stack.enter_context(patch.object(target, attribute, side_effect=data))
            stack.enter_context(
                patch(
                    "all_abt_ntu.services.stars.tools.academic.fetch_course",
                    return_value=COURSE,
                )
            )
            async with http_client(create_app(application)) as http:
                for mode in ("auto", "legacy"):
                    transport = streamable_http_client(
                        "http://localhost/mcp", http_client=http
                    )
                    async with Client(transport, mode=mode, cache=None) as client:
                        tools = {
                            tool.name: tool
                            for tool in (await client.list_tools()).tools
                        }
                        self.assertEqual(len(tools), sum(COUNTS.values()))
                        for prefix, count in COUNTS.items():
                            self.assertEqual(
                                len(
                                    [
                                        name
                                        for name in tools
                                        if name.startswith(prefix + "_")
                                    ]
                                ),
                                count,
                            )
                        for tool in tools.values():
                            self.assertTrue(tool.annotations.read_only_hint)
                            Draft202012Validator.check_schema(tool.output_schema)
                        for name, arguments in [
                            (
                                "stars_get_course_metadata",
                                {
                                    "course_code": "ZZ0001",
                                    "academic_year": 2026,
                                    "semester": 1,
                                },
                            ),
                            ("mazemap_list_campuses", {}),
                            ("drntu_search", {"query": "learning"}),
                            ("library_search", {"query": "algorithms"}),
                            ("faculty_search", {"query": "Example"}),
                            ("news_get_article", {"url": ARTICLE_URL}),
                            ("service_search", {"query": "clinic"}),
                            (
                                "drntu_oai_list_records",
                                {"headers_only": True, "limit": 1},
                            ),
                            (
                                "omnibus_get_arrivals",
                                {"route_filter": "179", "stop_query": "Gate"},
                            ),
                        ]:
                            result = await client.call_tool(name, arguments)
                            self.assertFalse(result.is_error, result)
                            Draft202012Validator(tools[name].output_schema).validate(
                                result.structured_content
                            )
                        self.assertEqual((await client.list_resources()).resources, [])
                        self.assertEqual(
                            (await client.list_resource_templates()).resource_templates,
                            [],
                        )

    async def test_personal_requests_are_rejected_before_any_handler_runs(self):
        async with http_client() as http:
            for name in (
                "stars_auth_status",
                "stars_get_stars_planner",
                "stars_save_stars_plan",
                "stars_get_degree_audit",
                "ntulearn_list_courses",
                "library_get_facility_schedule",
                "library_search_exam_papers",
                "library_read_exam_paper",
                "library_download_exam_paper",
                "onestop_auth_status",
                "onestop_list_my_requests",
                "careeraxis_auth_status",
                "careeraxis_search_opportunities",
            ):
                response = await http.post(
                    "/mcp",
                    headers=HEADERS,
                    json=payload("tools/call", {"name": name, "arguments": {}}),
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["result"]["isError"])
                self.assertNotIn("structuredContent", response.json()["result"])

    async def test_requests_need_no_session_or_lifespan_and_can_run_concurrently(self):
        async with http_client() as http:
            responses = await asyncio.gather(
                *(http.post("/mcp", headers=HEADERS, json=payload()) for _ in range(3))
            )
            for response in responses:
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("mcp-session-id", response.headers)
                self.assertEqual(
                    len(response.json()["result"]["tools"]), sum(COUNTS.values())
                )
            for method in ("GET", "DELETE"):
                response = await http.request(method, "/mcp")
                self.assertEqual(response.status_code, 405)
            self.assertEqual((await http.get("/health")).json()["mode"], "public")
            self.assertEqual((await http.get("/")).status_code, 200)

    async def test_host_and_origin_validation_uses_vercel_domains(self):
        with patch.dict(
            os.environ,
            {
                "VERCEL_URL": "preview.example.org",
                "MCP_ALLOWED_HOSTS": "mcp.example.org",
            },
        ):
            app = create_app()
        async with http_client(app) as http:
            for host in ("preview.example.org", "mcp.example.org"):
                response = await http.post(
                    "/mcp",
                    headers={**HEADERS, "Host": host, "Origin": "https://" + host},
                    json=payload(),
                )
                self.assertEqual(response.status_code, 200)
            response = await http.post(
                "/mcp", headers={**HEADERS, "Host": "evil.example"}, json=payload()
            )
            self.assertEqual(response.status_code, 421)
            response = await http.post(
                "/mcp",
                headers={**HEADERS, "Origin": "https://evil.example"},
                json=payload(),
            )
            self.assertEqual(response.status_code, 403)

    async def test_malformed_and_oversized_requests_fail(self):
        async with http_client() as http:
            malformed = await http.post(
                "/mcp",
                headers={**HEADERS, "Content-Type": "application/json"},
                content=b"not JSON",
            )
            self.assertEqual(malformed.status_code, 400)
            oversized = await http.post(
                "/mcp",
                headers={**HEADERS, "Content-Type": "application/json"},
                content=b" " * 1_000_001,
            )
            self.assertEqual(oversized.status_code, 413)


class ImportIsolationTests(unittest.TestCase):
    def test_deployment_imports_no_personal_modules(self):
        code = """
import importlib.abc
import sys
class RejectPersonal(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {"keyring", "all_abt_ntu.shared.credentials", "all_abt_ntu.server", "all_abt_ntu.services.library.personal_tools", "all_abt_ntu.services.library.facilities.session"} or fullname.startswith(("all_abt_ntu.services.ntulearn", "all_abt_ntu.services.stars.wish", "playwright", "all_abt_ntu.services.onestop", "all_abt_ntu.services.careeraxis")):
            raise AssertionError("Hosted entrypoint imported a personal module: " + fullname)
sys.meta_path.insert(0, RejectPersonal())
from api.index import app
assert app
print("Public entrypoint imports no credential or personal-service modules.")
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_same_app_can_serve_independent_event_loops(self):
        app = create_app()

        async def request():
            async with http_client(app) as client:
                response = await client.post("/mcp", headers=HEADERS, json=payload())
                self.assertEqual(response.status_code, 200)

        asyncio.run(request())
        asyncio.run(request())
