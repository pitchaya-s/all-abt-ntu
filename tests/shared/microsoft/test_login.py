"""Offline checks for the Outlook browser sign-in boundary."""

import asyncio
from contextlib import asynccontextmanager
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from mcp import Client
from mcp.types import ElicitResult
import typer
from typer.testing import CliRunner

from cli.cli import create_app
from server import create_server
from services.outlook.browser.session import OutlookError, verify_login
from shared.browser import chromium_installed
from shared.credentials import Credentials
from shared.microsoft.login import MicrosoftInteractionRequired, microsoft_browser
from shared.microsoft.profile import MicrosoftProfile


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
                      <div role="option" aria-setsize="2" aria-label="Collapsed Sample sender Sample subject">
                        <span title="sender@example.invalid">Sample sender</span>
                        <span data-testid="message-subject">Sample subject</span>
                        <time>10:00</time><span data-testid="message-preview">Example preview</span>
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
                await route.fulfill(
                    content_type="text/html",
                    body='<form method="post" action="/identifier">'
                    '<input name="loginfmt"><button>Next</button></form>',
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
            "services.outlook.browser.session.microsoft_browser", intercepted_browser
        )
        browser.start()
        self.addCleanup(browser.stop)
        credentials = patch(
            "services.outlook.browser.session.read_credentials",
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

    async def test_mcp_reports_method_and_cli_renews_the_shared_profile(self):
        with self.profile.own():
            self.profile.prepare()
            self.profile.mark_remembered()

        confirmations = []

        async def confirm(context, request):
            confirmations.append(request.message)
            return ElicitResult(action="accept", content={"confirm": True})

        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        outlook = server.ntu_application.outlook
        session = server.ntu_application.outlook_session
        self.assertIs(outlook.session, session)
        async with Client(server, elicitation_callback=confirm) as client:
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
                    {"state", "method", "error", "remembered"},
                )

            result = await client.call_tool("microsoft_auth_start", {})
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content["state"], "signed_out")
            self.assertEqual(
                result.structured_content["method"], "Microsoft Authenticator approval"
            )
            self.assertIn(
                "ntu auth microsoft login", result.structured_content["error"]
            )
            self.assertNotIn("42", str(result.content))
            self.assertNotIn("test-password", str(result.content))
            status = await client.call_tool("microsoft_auth_status", {})
            self.assertEqual(status.structured_content, result.structured_content)

            echo = typer.echo

            def approve_after_prompt(message, **kwargs):
                echo(message, **kwargs)
                if message == "Enter 42 in Microsoft Authenticator." and kwargs.get(
                    "err"
                ):
                    self.approved = True

            with patch(
                "cli.commands.outlook.typer.echo", side_effect=approve_after_prompt
            ):
                terminal = await asyncio.to_thread(
                    CliRunner().invoke,
                    create_app(),
                    ["outlook", "inbox", "--limit", "1", "--json"],
                )
            self.assertEqual(terminal.exit_code, 0, terminal.output)
            self.assertIn("Enter 42 in Microsoft Authenticator.", terminal.stderr)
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
            self.assertEqual(len(confirmations), 1)
            self.assertFalse(self.profile.remembered())
        self.assertEqual(
            self.posts,
            [
                ("login.microsoftonline.com", "/identifier"),
                ("login.microsoftonline.com", "/password"),
            ]
            * 2,
        )
