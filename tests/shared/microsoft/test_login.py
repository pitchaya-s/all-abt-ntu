"""Offline checks for the Outlook browser sign-in boundary."""

import asyncio
from contextlib import asynccontextmanager
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from mcp import Client
import typer
from typer.testing import CliRunner

from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.server import create_server
from all_abt_ntu.services.outlook.browser.session import (
    OutlookError,
    OutlookSession,
    verify_login,
)
from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.credentials import Credentials
from all_abt_ntu.shared.microsoft.login import (
    AUTHENTICATOR_APPROVAL,
    MicrosoftInteractionRequired,
    MicrosoftLoginError,
    microsoft_browser,
    sign_in,
)
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile


class SignInLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_redirect_that_leaves_no_page_text_does_not_end_the_sign_in(self):
        from playwright.async_api import TimeoutError as BrowserTimeout

        page = Mock(url="https://login.microsoftonline.com/authorize")
        page.goto = AsyncMock()

        async def no_body(**kwargs):
            page.url = "https://site.example/home"
            raise BrowserTimeout("no body")

        page.locator.return_value.inner_text = no_body
        await sign_in(
            page,
            Credentials(),
            entry_url="https://site.example/",
            service_hosts={"site.example"},
            signed_in=AsyncMock(return_value=True),
            resume_only=True,
        )

    async def test_a_slow_service_is_not_reported_as_an_expired_sign_in(self):
        page = Mock(url="https://site.example/home")
        page.goto = AsyncMock()
        page.wait_for_timeout = AsyncMock()
        with (
            patch("all_abt_ntu.shared.microsoft.login._RESUME_SECONDS", 0.05),
            self.assertRaisesRegex(MicrosoftLoginError, "did not reach the service"),
        ):
            await sign_in(
                page,
                Credentials(),
                entry_url="https://site.example/",
                service_hosts={"site.example"},
                signed_in=AsyncMock(return_value=False),
                resume_only=True,
            )


class OutlookSignInTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for the Outlook sign-in fixture")
            self.skipTest("Optional Chromium is unavailable")

        self.credentials = Credentials(
            "student", "student@e.ntu.edu.sg", "test-password", "first"
        )
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        environment = patch.dict(
            os.environ,
            dict.fromkeys(
                ("XDG_STATE_HOME", "LOCALAPPDATA", "XDG_CONFIG_HOME", "APPDATA"),
                local.name,
            ),
        )
        environment.start()
        self.addCleanup(environment.stop)
        self.profile = MicrosoftProfile(self.credentials.revision)
        self.posts = []
        self.approved = False
        self.first_page = "address"
        microsoft = "https://login.microsoftonline.com"

        async def route_login(route):
            request = route.request
            url = urlsplit(request.url)
            if request.method == "POST":
                self.posts.append((url.hostname, url.path))
            if url.hostname == "outlook.office.com":
                await route.fulfill(
                    content_type="text/html",
                    body='<script>location.replace("https://outlook.cloud.microsoft/mail/")</script>',
                )
            elif url.hostname == "outlook.cloud.microsoft" and url.path == "/mail/0/":
                await route.fulfill(
                    content_type="text/html",
                    headers={
                        "Set-Cookie": "fixture_signed_in=1; Secure; HttpOnly; Path=/; Max-Age=3600"
                    },
                    body="""
                    <button>New mail</button><button role="tab" aria-selected="true">Focused</button>
                    <div role="treeitem" aria-label="Inbox 2" aria-selected="true">Inbox</div>
                    <div role="listbox" aria-label="Message list">
                      <div role="option" aria-setsize="2"
                        aria-label="Unread Collapsed Sample sender Sample subject 10:00 AM Example preview">
                        <div><span title="sender@example.invalid">Sample sender</span></div>
                        <div>Sample subject</div>
                        <div><span title="Mon 12/7/2026 10:00 AM">10:00 AM</span></div>
                        <div>Example preview</div>
                        <button title="Mark as read">Read</button>
                        <a href="https://unexpected.invalid/message">Untrusted mail link</a>
                      </div>
                      <div role="option" aria-label="Read Another subject">Another subject</div>
                    </div>
                    """,
                )
            elif url.hostname == "outlook.cloud.microsoft":
                cookies = (await request.all_headers()).get("cookie", "")
                target = (
                    "https://outlook.cloud.microsoft/mail/0/"
                    if "fixture_signed_in=1" in cookies
                    else f"{microsoft}/authorize"
                )
                await route.fulfill(
                    content_type="text/html",
                    body=f'<script>location.replace("{target}")</script>',
                )
            elif url.hostname != "login.microsoftonline.com":
                await route.abort()
            elif url.path == "/authorize":
                address = (
                    '<form method="post" action="/identifier">'
                    '<input name="loginfmt"><button>Next</button></form>'
                )
                await route.fulfill(
                    content_type="text/html",
                    body={
                        "address": address,
                        # What Microsoft shows first when the profile has signed in before.
                        "picker": f"""
                        <h1>Pick an account</h1>
                        <div role="button" tabindex="0">student@e.ntu.edu.sg</div>
                        <div id="otherTile" role="button" tabindex="0">Use another account</div>
                        <script>
                          document.getElementById('otherTile').onclick = () => {{
                            document.body.innerHTML = '{address}';
                          }};
                        </script>
                        """,
                        "unknown": "<h1>A page this flow has not seen</h1>",
                    }[self.first_page],
                )
            elif url.path == "/identifier":
                await route.fulfill(
                    content_type="text/html",
                    body='<form method="post" action="/password">'
                    '<input name="passwd" type="password"><button>Sign in</button></form>',
                )
            elif url.path == "/password":
                await route.fulfill(
                    content_type="text/html",
                    body="<h1>Approve sign in request</h1><p>42</p>"
                    """
                    <form method="post" action="/approve"><button>Continue</button></form>
                    <script>
                      const timer = setInterval(async () => {
                        if ((await fetch('/fixture-approval')).status === 204) {
                          clearInterval(timer);
                          location.replace('https://outlook.cloud.microsoft/mail/0/');
                        }
                      }, 100);
                    </script>
                    """,
                )
            elif url.path == "/fixture-approval":
                await route.fulfill(status=204 if self.approved else 202)
            else:
                await route.abort()

        @asynccontextmanager
        async def intercepted_browser(*, headless, profile=None):
            self.assertTrue(headless)
            async with microsoft_browser(headless=headless, profile=profile) as context:
                await context.route("**/*", route_login)
                yield context

        browser = patch(
            "all_abt_ntu.services.outlook.browser.session.microsoft_browser",
            intercepted_browser,
        )
        browser.start()
        self.addCleanup(browser.stop)
        credentials = patch(
            "all_abt_ntu.services.outlook.browser.session.read_credentials",
            return_value=self.credentials,
        )
        self.read_credentials = credentials.start()
        self.addCleanup(credentials.stop)

    async def test_headless_sign_in_stops_at_the_first_authenticator_prompt(self):
        with self.assertRaisesRegex(
            MicrosoftInteractionRequired,
            "Microsoft Authenticator approval is required",
        ) as stopped:
            await verify_login(self.credentials)

        self.assertEqual(stopped.exception.method, "Microsoft Authenticator approval")
        self.assertNotIn("42", str(stopped.exception))
        self.assertEqual(
            self.posts,
            [
                ("login.microsoftonline.com", "/identifier"),
                ("login.microsoftonline.com", "/password"),
            ],
        )

    async def test_mcp_reports_the_missing_chromium_build_for_a_saved_profile(self):
        from playwright.async_api import BrowserType, Error as BrowserError

        with self.profile.own():
            self.profile.prepare()
            self.profile.mark_remembered()
        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        missing_path = "/private/location/chromium"
        with (
            patch.object(
                BrowserType,
                "launch_persistent_context",
                side_effect=BrowserError(f"Executable doesn't exist at {missing_path}"),
            ),
            self.assertLogs(
                "all_abt_ntu.shared.microsoft.login", level="WARNING"
            ) as log,
        ):
            async with Client(server) as client:
                result = await client.call_tool("microsoft_auth_start", {})
        self.assertFalse(result.is_error)
        self.assertEqual(result.structured_content["state"], "signed_out")
        self.assertTrue(result.structured_content["remembered"])
        self.assertIn(
            "python -m playwright install chromium", result.structured_content["error"]
        )
        self.assertNotIn(missing_path, str(result.content))
        self.assertNotIn(missing_path, str(log.output))
        self.assertEqual(self.posts, [])

    async def test_mcp_returns_the_approval_prompt_and_signs_in_after_approval(self):
        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            auth_tools = {
                tool.name: tool for tool in tools if tool.name.startswith("microsoft_")
            }
            self.assertEqual(
                set(auth_tools),
                {
                    "microsoft_auth_start",
                    "microsoft_auth_status",
                    "microsoft_auth_logout",
                },
            )
            self.assertFalse(
                any(tool.name.startswith("outlook_auth_") for tool in tools)
            )
            for tool in auth_tools.values():
                self.assertEqual(
                    set(tool.output_schema["properties"]),
                    {
                        "state",
                        "method",
                        "approval_number",
                        "prompt",
                        "next_step",
                        "error",
                        "remembered",
                    },
                )

            started = await client.call_tool("microsoft_auth_start", {})
            self.assertFalse(started.is_error)
            pending = started.structured_content
            self.assertEqual(pending["state"], "approval_required")
            self.assertEqual(pending["method"], "Microsoft Authenticator approval")
            self.assertEqual(pending["approval_number"], "42")
            self.assertEqual(
                pending["prompt"],
                "Enter 42 in Microsoft Authenticator to approve this sign-in.",
            )
            self.assertIn("end your turn", pending["next_step"])
            self.assertIn("microsoft_auth_status after", pending["next_step"])
            self.assertIsNone(pending["error"])
            self.assertNotIn("test-password", str(started.content))

            # Until the person approves, a status call waits and reports the same prompt.
            with patch("all_abt_ntu.shared.microsoft.mcp._STATUS_WAIT", 0.2):
                waiting = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(waiting.structured_content, pending)
            blocked = await client.call_tool("outlook_list_inbox", {"limit": 1})
            self.assertTrue(blocked.is_error)
            self.assertIn("Enter 42 in Microsoft Authenticator", str(blocked.content))

            self.approved = True
            finished = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(finished.structured_content["state"], "signed_in")
            self.assertIsNone(finished.structured_content["approval_number"])
            self.assertIsNone(finished.structured_content["prompt"])
            self.assertIsNone(finished.structured_content["next_step"])
            inbox = await client.call_tool("outlook_list_inbox", {"limit": 1})
            self.assertFalse(inbox.is_error)
            self.assertEqual(
                inbox.structured_content["messages"][0]["subject"], "Sample subject"
            )
        self.assertEqual(
            self.posts,
            [
                ("login.microsoftonline.com", "/identifier"),
                ("login.microsoftonline.com", "/password"),
            ],
        )

    async def test_a_profile_that_opens_on_the_account_picker_reaches_the_prompt(self):
        self.first_page = "picker"
        session = OutlookSession()
        self.addAsyncCleanup(session.close)

        status = await session.start_login()

        self.assertEqual(status.state, "approval_required")
        self.assertEqual(status.approval_number, "42")
        self.assertEqual(
            self.posts,
            [
                ("login.microsoftonline.com", "/identifier"),
                ("login.microsoftonline.com", "/password"),
            ],
        )

    async def test_an_unrecognised_page_fails_in_the_time_allowed_to_reach_a_prompt(
        self,
    ):
        self.first_page = "unknown"
        session = OutlookSession()
        self.addAsyncCleanup(session.close)

        with patch("all_abt_ntu.shared.microsoft.login._REACH_SECONDS", 1):
            status = await session.start_login()

        self.assertEqual(status.state, "signed_out")
        self.assertIn("timed out", status.error)
        self.assertEqual(self.posts, [])

    async def test_the_approval_window_starts_when_the_prompt_appears(self):
        session = OutlookSession()
        self.addAsyncCleanup(session.close)

        with patch("all_abt_ntu.shared.microsoft.login._CHALLENGE_SECONDS", 1):
            status = await session.start_login()
            self.assertEqual(status.state, "approval_required")
            await session.wait_for_login()

        status = await session.auth_status()
        self.assertEqual(status.state, "signed_out")
        self.assertIn("timed out", status.error)
        self.assertIsNone(status.next_step)

    async def test_a_sign_in_that_runs_out_resumes_or_asks_to_be_renewed(self):
        with self.profile.own():
            self.profile.prepare()
            self.profile.mark_remembered()
        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        session = server.ntu_application.outlook_session
        signing_in = [
            ("login.microsoftonline.com", "/identifier"),
            ("login.microsoftonline.com", "/password"),
        ]

        async def inbox(client):
            return await client.call_tool("outlook_list_inbox", {"limit": 1})

        async with Client(server) as client:
            pending = await client.call_tool("microsoft_auth_start", {})
            self.assertEqual(pending.structured_content["state"], "approval_required")
            self.approved = True
            status = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(status.structured_content["state"], "signed_in")
            self.assertFalse((await inbox(client)).is_error)
            self.assertEqual(self.posts, signing_in)

            # Outlook sends a session that has run out to Microsoft's sign-in page.
            # The saved sign-in is still good, so the next call opens the mailbox
            # again without the password or an approval.
            first = session._workspace
            first.listed["message-0001"] = ("folder", "Archive")
            await session.browser_owner.run(
                first.page.goto, "https://login.microsoftonline.com/authorize"
            )
            resumed = await inbox(client)
            self.assertFalse(resumed.is_error, resumed.content)
            self.assertEqual(
                resumed.structured_content["messages"][0]["subject"], "Sample subject"
            )
            self.assertIsNot(session._workspace, first)
            self.assertTrue(first.page.is_closed())
            # The messages listed before are still found in the folder that listed them.
            self.assertEqual(
                session._workspace.listed["message-0001"], ("folder", "Archive")
            )
            self.assertEqual(self.posts, signing_in)

            # The saved sign-in has run out as well. Nothing is typed for the person:
            # the call says that the sign-in must be renewed.
            self.approved = False
            await session.browser_owner.run(
                session._workspace.page.context.clear_cookies
            )
            await session.browser_owner.run(
                session._workspace.page.goto,
                "https://login.microsoftonline.com/authorize",
            )
            # The page asks who is signing in, so the call does not wait out the
            # time a saved sign-in is given.
            with patch("all_abt_ntu.shared.microsoft.login._RESUME_SECONDS", 300):
                expired = await asyncio.wait_for(inbox(client), 60)
                self.assertTrue(expired.is_error)
                self.assertIn("needs to be renewed", str(expired.content))
                self.assertIn("microsoft_auth_start", str(expired.content))
                status = await client.call_tool("microsoft_auth_status", {})
                self.assertEqual(status.structured_content["state"], "signed_out")
                self.assertTrue(status.structured_content["remembered"])
                # A second call finds the same thing and still sends nothing.
                again = await asyncio.wait_for(inbox(client), 60)
                self.assertTrue(again.is_error)
            self.assertEqual(self.posts, signing_in)

            # Signing in again, with a new approval, brings the mailbox back.
            renewing = await client.call_tool("microsoft_auth_start", {})
            self.assertEqual(renewing.structured_content["state"], "approval_required")
            self.assertTrue((await inbox(client)).is_error)
            self.approved = True
            status = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(status.structured_content["state"], "signed_in")
            recovered = await inbox(client)
            self.assertFalse(recovered.is_error, recovered.content)
            self.assertEqual(self.posts, signing_in * 2)

    async def test_cli_prompts_in_the_terminal_and_mcp_reuses_the_renewed_profile(self):
        with self.profile.own():
            self.profile.prepare()
            self.profile.mark_remembered()

        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        outlook = server.ntu_application.outlook
        session = server.ntu_application.outlook_session
        self.assertIs(outlook.session, session)
        async with Client(server) as client:
            prompt = "Enter 42 in Microsoft Authenticator to approve this sign-in."
            echo = typer.echo

            def approve_after_prompt(message, **kwargs):
                echo(message, **kwargs)
                if message == prompt and kwargs.get("err"):
                    self.approved = True

            with patch(
                "all_abt_ntu.cli.commands.outlook.typer.echo",
                side_effect=approve_after_prompt,
            ):
                terminal = await asyncio.to_thread(
                    CliRunner().invoke,
                    create_app(),
                    ["outlook", "inbox", "--limit", "1", "--json"],
                )
            self.assertEqual(terminal.exit_code, 0, terminal.output)
            self.assertIn(prompt, terminal.stderr)
            self.assertNotIn("Enter 42", terminal.stdout)
            self.assertIn("Sample subject", terminal.stdout)

            inbox = await client.call_tool("outlook_list_inbox", {"limit": 1})
            self.assertFalse(inbox.is_error)
            status = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(status.structured_content["state"], "signed_in")
            self.assertTrue(status.structured_content["remembered"])
            self.assertEqual(inbox.structured_content["view"], "focused")
            self.assertEqual(inbox.structured_content["total_in_view"], 2)
            messages = inbox.structured_content["messages"]
            self.assertEqual(len(messages), 1)
            self.assertEqual(messages[0]["subject"], "Sample subject")
            self.assertEqual(messages[0]["sender"], "Sample sender")
            self.assertTrue(messages[0]["unread"])
            page = session._workspace.page
            self.assertEqual(len((await outlook.list_inbox()).messages), 2)
            self.assertIs(session._workspace.page, page)

            self.read_credentials.return_value = Credentials(
                "other", "other@e.ntu.edu.sg", "test-password", "second"
            )
            with self.assertRaisesRegex(OutlookError, "requires sign-in"):
                await outlook.list_inbox()
            self.assertTrue(page.is_closed())

            self.read_credentials.return_value = self.credentials
            logout = await client.call_tool("microsoft_auth_logout", {})
            self.assertFalse(logout.is_error)
            self.assertEqual(logout.structured_content["state"], "signed_out")
            self.assertFalse(self.profile.remembered())
        self.assertEqual(
            self.posts,
            [
                ("login.microsoftonline.com", "/identifier"),
                ("login.microsoftonline.com", "/password"),
            ],
        )


class ApprovalPromptTests(unittest.TestCase):
    def test_a_number_is_reported_at_once_and_its_absence_after_a_grace_period(self):
        session = OutlookSession()
        clock = [100.0]
        with patch(
            "all_abt_ntu.services.outlook.browser.session.time",
            Mock(monotonic=lambda: clock[0]),
        ):
            session._challenge(AUTHENTICATOR_APPROVAL, None)
            self.assertEqual(session._status.state, "signed_out")
            clock[0] += 3
            session._challenge(AUTHENTICATOR_APPROVAL, None)
            self.assertEqual(session._status.state, "approval_required")
            self.assertIsNone(session._status.approval_number)
            self.assertEqual(
                session._status.prompt,
                "Approve this sign-in request in Microsoft Authenticator.",
            )

            session._challenge(AUTHENTICATOR_APPROVAL, "42")
            self.assertEqual(session._status.approval_number, "42")
            session._challenge(AUTHENTICATOR_APPROVAL, None)
            self.assertEqual(session._status.approval_number, "42")
            self.assertIn("Enter 42", session._status.prompt)

            with self.assertRaisesRegex(
                MicrosoftInteractionRequired, "Verification code entry requires"
            ):
                session._challenge("Verification code entry", None)
