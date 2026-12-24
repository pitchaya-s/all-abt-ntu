from datetime import datetime, timezone
from importlib.util import find_spec
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator
from mcp import Client
from mcp.server import MCPServer
from pydantic import ValidationError, validate_call

from all_abt_ntu.services.careeraxis import mcp as mcp_server, parser
from all_abt_ntu.services.careeraxis.client import CareerAxisClient
from all_abt_ntu.services.careeraxis.models import CareerAxisError
from all_abt_ntu.services.careeraxis.browser.session import CareerAxisSession
from all_abt_ntu.services.careeraxis.browser.snapshots import (
    _DETAIL_READY_STATE,
    _DETAIL_SNAPSHOT,
    _PORTAL_SNAPSHOT,
    _SEARCH_SNAPSHOT,
)
from all_abt_ntu.shared.credentials import (
    read_credentials,
    delete_credentials,
    save_credentials,
)
from tests.shared.browser import launch_chromium
from tests.shared.credential_fixtures import stored_credentials
from tests.careeraxis.fixtures import BASE, SNAPSHOT, FixtureSession, records


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = CareerAxisClient()
        self.client.session.close()
        self.client.session = FixtureSession()

    def test_local_pagination_preserves_records_and_exact_end(self):
        first = self.client.search_section("resources", page=1, limit=3)
        second = self.client.search_section("resources", page=2, limit=3)
        self.assertEqual(
            [i.url for i in first.items] + [i.url for i in second.items],
            [i["url"] for i in records("resources")],
        )
        self.assertTrue(first.has_next_page)
        self.assertFalse(second.has_next_page)
        with self.assertRaisesRegex(CareerAxisError, "no more"):
            self.client.search_section("resources", page=3, limit=3)

    def test_detail_urls_are_canonical_read_routes_and_external_links_are_filtered(
        self,
    ):
        with patch.object(
            self.client.session,
            "get_opportunity",
            wraps=self.client.session.get_opportunity,
        ) as native:
            detail = self.client.get_opportunity(
                BASE + "/students/jobs/1?action=apply#save"
            )
            self.assertEqual(native.call_args.args[0], BASE + "/students/jobs/1")
            self.assertEqual(
                detail.application_links, ["https://employer.example/apply"]
            )
        detail = self.client.get_portal_record(
            BASE + "/students/events/detail/1?action=register"
        )
        self.assertEqual(detail.url, BASE + "/students/events/detail/1")
        for url in [
            "https://external.invalid/students/jobs/1",
            BASE + "/students/jobs/1/apply",
            "https://user:secret@careeraxis.ntu.edu.sg/students/jobs/1",
            BASE + ":bad/students/jobs/1",
        ]:
            with self.assertRaises((CareerAxisError, ValueError)):
                self.client.get_opportunity(url)

    def test_invalid_searches_and_malformed_empty_sources_fail_explicitly(self):
        for query in ("x\n", "x" * 201):
            with self.assertRaises((CareerAxisError, ValidationError)):
                validate_call(self.client.search_opportunities)(query)
        with self.assertRaises(CareerAxisError):
            self.client.search_section("events", current_opportunities_only=True)
        with self.assertRaises(CareerAxisError):
            parser.search_results(
                {"opportunities": [], "no_results": False}, SNAPSHOT, "", 1, 20
            )
        empty = parser.search_results(
            {"opportunities": [], "no_results": True}, SNAPSHOT, "", 1, 20
        )
        self.assertFalse(empty.opportunities)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = CareerAxisSession()
        self.addCleanup(self.session.close)

    def test_event_filter_does_not_close_an_already_visible_search(self):
        page = Mock()
        field = page.locator.return_value
        field.count.return_value = 1
        field.nth.return_value.is_visible.return_value = True
        field.nth.return_value.is_enabled.return_value = True
        self.session._expand_event_filters(page)
        page.get_by_role.assert_not_called()

    def test_status_detects_rotation_and_deletion_without_logging_in(self):
        s = self.session
        with stored_credentials():
            s._run(s._credentials)
            s._verified, s._last_verified = True, datetime.now(timezone.utc)
            s._cache["private"] = "old identity"
            save_credentials("other-student", "other-secret")
            with patch.object(s, "_open") as browser:
                status = s.status()
                browser.assert_not_called()
            self.assertTrue(status.credentials_configured)
            self.assertFalse(status.session_verified or s._cache)
            self.assertIsNone(status.last_verified_at)
            s._cache["private"] = "old identity"
            delete_credentials()
            self.assertFalse(s.status().credentials_configured)
            self.assertFalse(s._cache)

    def test_keyring_failure_blocks_cached_data_and_browser_errors_hide_secrets(self):
        s = self.session
        with stored_credentials() as backend:
            s._run(s._credentials)
            s._cache["private"] = "old data"
            with patch.object(
                backend,
                "get_password",
                side_effect=RuntimeError("private keyring data"),
            ):
                self.assertIsNone(s.status().credentials_configured)
                self.assertFalse(s._cache)
                with self.assertRaises(CareerAxisError) as error:
                    s.search("", 1, 20, False)
                self.assertNotIn("private", str(error.exception))
        with self.assertRaises(CareerAxisError) as error:
            s._run(Mock(side_effect=RuntimeError("password=private-secret")))
        self.assertNotIn("private-secret", str(error.exception))

    def test_unsupported_login_host_receives_no_credentials(self):
        s = self.session
        s._page = Mock(url="https://unexpected.invalid/adfs/ls/")
        s._page.goto.return_value.status = 200
        s._page.locator.return_value.inner_text.return_value = "Sign in"
        with patch.object(s, "_open"), patch.object(s, "_pace"):
            with self.assertRaisesRegex(CareerAxisError, "unsupported login host"):
                s._navigate("/students/jobs/search", Mock())
        s._page.locator.return_value.fill.assert_not_called()

    def test_redirected_portal_text_is_not_a_password_rejection(self):
        s = self.session
        page = s._page = Mock(url="https://loginfs.ntu.edu.sg/adfs/ls/")
        page.goto.return_value = None
        body, field, logout = Mock(), Mock(), Mock()
        field.count.return_value = logout.count.return_value = 1
        responses = iter(("Sign in", None, "Incorrect filter on the table"))

        def read_body(**kwargs):
            value = next(responses)
            if value is None:
                page.url = "https://careeraxis.ntu.edu.sg/students/jobs/search"
                return "Incorrect filter on the table"
            return value

        body.inner_text.side_effect = read_body
        page.locator.side_effect = lambda selector: {
            "body": body,
            'a[href="/students/logout"]': logout,
        }.get(selector, field)
        credentials = Mock(
            email="example@e.ntu.edu.sg", username="example", password="synthetic"
        )
        with patch.object(s, "_open"), patch.object(s, "_pace"):
            s._navigate("/students/jobs/search", credentials)
        self.assertTrue(s._verified)
        field.click.assert_called_once()

    def test_a_confirmation_page_is_explained_instead_of_read_as_the_account(self):
        s = self.session
        page = s._page = Mock(
            url="https://careeraxis.ntu.edu.sg/students/settings/communication"
        )
        page.goto.return_value = None
        page.locator.return_value.inner_text.return_value = "Confirm your settings"
        page.locator.return_value.count.return_value = 1
        with patch.object(s, "_open"), patch.object(s, "_pace"):
            with self.assertRaisesRegex(CareerAxisError, "review the settings"):
                s._navigate("/students/jobs/search", Mock())
        self.assertFalse(s._verified)
        # Confirming records the person's choices, so nothing is pressed for them.
        page.locator.return_value.click.assert_not_called()


@unittest.skipUnless(
    find_spec("playwright"), "Optional personal extra is not installed"
)
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.pw = sync_playwright().start()
        try:
            cls.browser = launch_chromium(cls.pw)
        except Exception:
            cls.pw.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route(
            "**/*", lambda r: r.fulfill(body="<body></body>", content_type="text/html")
        )
        self.page = self.context.new_page()
        self.page.goto(BASE + "/students/jobs/search")
        self.session = CareerAxisSession()
        self.addCleanup(self.session.close)

    def tearDown(self):
        self.context.close()

    def test_resources_empty_message_is_recognized(self):
        self.page.set_content("<main>Could not find any resources.</main>")
        result = self.page.evaluate(_PORTAL_SNAPSHOT, "resources")
        self.assertTrue(result["no_results"])
        self.assertEqual(result["items"], [])

    def listing(self, section=None, append=False):
        self.page.evaluate(
            """({section,append}) => {
          const paths={resources:'/students/docs/detail/',internship_jobs:'/workgroups/internship/Jobs/detail/'};
          window.nativePage=1;
          window.render=()=>{
            const start=append?0:(nativePage-1)*3,end=nativePage*3;
            let html='<main>';
            for(let i=start;i<end;i++)html+=`<article><h3><a href="${paths[section]||'/students/jobs/'}${i+1}">Role ${i}</a></h3><p>${i===7?'Wanted internship':'Fictional role'}</p></article>`;
            html+=`<button id="next" aria-label="Next page" ${nativePage===3?'disabled':''}>Next</button></main>`;
            document.body.innerHTML=html;
            document.getElementById('next').onclick=()=>{nativePage++;render();};
          };render();
        }""",
            {"section": section, "append": append},
        )

    def test_job_pagination_handles_append_and_replace_views_without_skipping(self):
        for append in (False, True):
            self.listing(append=append)
            data = self.session._collect_pages(
                self.page, _SEARCH_SNAPSHOT, "opportunities", 4
            )
            result = parser.search_results(data, SNAPSHOT, "", 2, 2)
            self.assertEqual(
                [r.url.rsplit("/", 1)[-1] for r in result.opportunities], ["3", "4"]
            )
            self.assertTrue(result.has_next_page)

    def test_job_cards_do_not_share_text_and_url_aliases_are_deduplicated(self):
        self.page.set_content(
            """<main class="job-search-results-list-items">
            <a class="job-search-results-list-item" href="/students/jobs/1?tracking=one">
              <div class="job-title">Engineer</div><div>First employer</div>
            </a>
            <a class="job-search-results-list-item" href="/students/jobs/2">
              <div class="job-title">Researcher</div><div>Second employer</div>
            </a>
            <a href="/students/jobs/1/#same">Same job</a>
            </main>"""
        )
        data = self.page.evaluate(_SEARCH_SNAPSHOT)
        result = parser.search_results(data, SNAPSHOT, "", 1, 20)
        self.assertEqual(
            [(job.title, job.url, job.details) for job in result.opportunities],
            [
                ("Engineer", BASE + "/students/jobs/1", "Engineer First employer"),
                ("Researcher", BASE + "/students/jobs/2", "Researcher Second employer"),
            ],
        )

    def test_record_titles_keep_pipes_in_the_title(self):
        title = "Example Project | Apply by Friday"
        for document_title in (title, f"CareerAxis | {title}"):
            self.page.set_content(
                f"<title>{document_title}</title><main><h2>{title}</h2>"
                + "<p>Poster text.</p>" * 30
                + "</main>"
            )
            self.assertEqual(self.page.evaluate(_DETAIL_SNAPSHOT)["title"], title)
            self.assertEqual(
                self.page.evaluate(_DETAIL_READY_STATE),
                {"heading": title, "ready": True},
            )

    def test_section_pagination_respects_local_limit_and_internship_keyword(self):
        self.listing(section="resources")
        data = self.session._collect_pages(
            self.page, _PORTAL_SNAPSHOT, "items", 4, section="resources"
        )
        result = parser.portal_results("resources", data, SNAPSHOT, "", 2, 2)
        self.assertEqual([r.url.rsplit("/", 1)[-1] for r in result.items], ["3", "4"])
        self.listing(section="internship_jobs")
        data = self.session._collect_pages(
            self.page,
            _PORTAL_SNAPSHOT,
            "items",
            1,
            section="internship_jobs",
            accept=lambda item: "Wanted" in item["summary"],
        )
        self.assertEqual(len(data["items"]), 1)
        self.assertTrue(data["items"][0]["url"].endswith("/8"))

    def test_disabled_or_hidden_next_controls_do_not_claim_another_page(self):
        self.page.set_content(
            '<a href="/students/jobs/1">Role</a><button aria-label="Next page" disabled>Next</button><button style="display:none">Next</button>'
        )
        self.assertFalse(self.page.evaluate(_SEARCH_SNAPSHOT)["has_next_page"])
        self.page.set_content(
            '<a href="/students/docs/detail/1">Guide</a><ul class="pagination"><li class="active">1</li><li class="disabled"><a href="#">Next</a></li></ul>'
        )
        self.assertFalse(
            self.page.evaluate(_PORTAL_SNAPSHOT, "resources")["has_next_page"]
        )

    def test_job_text_about_mfa_is_not_a_login_challenge(self):
        self.context.route(
            "**/students/jobs/1",
            lambda r: r.fulfill(
                body='<a href="/students/logout">Logout</a><main>Security role using multi-factor authentication</main>',
                content_type="text/html",
            ),
        )
        self.session._page = self.page
        with stored_credentials():
            credentials = read_credentials()
        with patch.object(self.session, "_open"), patch.object(self.session, "_pace"):
            self.session._navigate("/students/jobs/1", credentials)
        self.assertTrue(self.session._verified)

    def test_missing_requested_employer_filter_fails_before_search(self):
        self.session._page = self.page
        with (
            patch.object(self.session, "_credentials", return_value=Mock()),
            patch.object(self.session, "_navigate"),
            patch.object(self.session, "_click_search") as search,
        ):
            with self.assertRaisesRegex(CareerAxisError, "did not expose"):
                self.session._search_section("organisations", "", 1, 20, True, True)
            search.assert_not_called()


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_nine_read_tools_schemas_calls_and_sanitized_errors(self):
        server = MCPServer("careeraxis-offline")
        from all_abt_ntu.mcp_adapters.tools import MCPAdapter
        from all_abt_ntu.application import Application
        from unittest.mock import PropertyMock

        client_impl = CareerAxisClient()
        client_impl.session.close()
        client_impl.session = FixtureSession()
        with patch.object(
            Application,
            "careeraxis",
            new_callable=PropertyMock,
            return_value=client_impl,
        ):
            mcp_server.register_tools(MCPAdapter(server, Application()))
            async with Client(server) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                self.assertEqual(len(tools), 9)
                for t in tools.values():
                    self.assertTrue(t.annotations.read_only_hint)
                    Draft202012Validator.check_schema(t.input_schema)
                    Draft202012Validator.check_schema(t.output_schema)
                calls = [
                    (n, {})
                    for n in tools
                    if n not in {"careeraxis_get_opportunity", "careeraxis_get_record"}
                ]
                calls += [
                    ("careeraxis_get_opportunity", {"url": BASE + "/students/jobs/1"}),
                    (
                        "careeraxis_get_record",
                        {"url": BASE + "/students/events/detail/1"},
                    ),
                ]
                for name, args in calls:
                    r = await client.call_tool(name, args)
                    self.assertFalse(r.is_error, name)
                    Draft202012Validator(tools[name].output_schema).validate(
                        r.structured_content
                    )
                self.assertTrue(
                    (
                        await client.call_tool("careeraxis_search_events", {"page": 0})
                    ).is_error
                )
                with patch.object(
                    client_impl.session,
                    "search",
                    side_effect=RuntimeError("cookie=private-secret"),
                ):
                    r = await client.call_tool("careeraxis_search_opportunities", {})
                    self.assertTrue(r.is_error)
                    self.assertNotIn("private-secret", r.model_dump_json())
