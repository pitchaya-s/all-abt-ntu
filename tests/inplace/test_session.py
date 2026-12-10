import os
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from all_abt_ntu.services.outlook.browser.session import OutlookSession
from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.credentials import Credentials
from all_abt_ntu.shared.microsoft.login import (
    AccountChoice,
    MicrosoftAuthStatus,
    MicrosoftLoginError,
    microsoft_browser,
    sign_in,
)

ENTRY = "https://inplace.ntu.edu.sg/"
API = "inplace-sg-stuapi1.inplacesoftware.com"
CHOICE = AccountChoice("auth-sg.inplacesoftware.com", "Staff and Students")


def request(url, authorization=None):
    return Mock(
        url=url, headers={"authorization": authorization} if authorization else {}
    )


class SiteBearerTests(unittest.IsolatedAsyncioTestCase):
    """The portal's bearer token is the only thing taken from the page."""

    def session(self, requests):
        session = OutlookSession()
        self.addCleanup(session._idle.cancel)
        session._status = MicrosoftAuthStatus(state="signed_in")
        self.page = Mock(close=AsyncMock())
        self.page.on = lambda event, handler: self.handlers.append((event, handler))
        self.handlers = []
        session._workspace = Mock()
        session._workspace.page.context.new_page = AsyncMock(return_value=self.page)
        credentials = Mock(revision="revision")
        patcher = patch.object(
            session, "_credentials", AsyncMock(return_value=credentials)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        async def fake_sign_in(page, credentials, *, signed_in, **kwargs):
            self.sign_in_arguments = kwargs
            ((event, handler),) = self.handlers
            self.assertEqual(event, "request")
            for sent in requests:
                handler(sent)
            if not await signed_in(page):
                raise MicrosoftLoginError(
                    "The saved Microsoft sign-in needs to be renewed."
                )

        for target, value in (
            ("read_credentials", Mock(return_value=credentials)),
            ("sign_in", fake_sign_in),
        ):
            patcher = patch(
                f"all_abt_ntu.services.outlook.browser.session.{target}", value
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        return session

    async def bearer(self, session):
        return await session.site_bearer(
            ENTRY, hosts={"inplace.ntu.edu.sg"}, api_hosts={API}, choice=CHOICE
        )

    async def test_the_first_bearer_sent_to_an_api_host_is_returned(self):
        session = self.session(
            [
                request("https://other.example/x", "Bearer elsewhere"),
                request(f"https://{API}/api/v1/student", "Basic not-a-bearer"),
                request(f"http://{API}/api/v1/student", "Bearer plain-http"),
                request(f"https://{API}/api/v1/student"),
                request(f"https://{API}/api/v1/student", "Bearer first"),
                request(f"https://{API}/api/v1/notifications", "Bearer second"),
            ]
        )
        self.assertEqual(await self.bearer(session), "first")
        self.page.close.assert_awaited_once()
        self.assertTrue(self.sign_in_arguments["resume_only"])
        self.assertEqual(self.sign_in_arguments["choice"], CHOICE)

    async def test_no_token_means_the_sign_in_did_not_finish_and_the_page_is_closed(
        self,
    ):
        session = self.session([request("https://other.example/x", "Bearer elsewhere")])
        with self.assertRaises(MicrosoftLoginError):
            await self.bearer(session)
        self.page.close.assert_awaited_once()

    async def test_an_empty_token_is_skipped_for_the_next_one(self):
        session = self.session(
            [
                request(f"https://{API}/x", "Bearer  "),
                request(f"https://{API}/y", "Bearer real"),
            ]
        )
        self.assertEqual(await self.bearer(session), "real")


class AccountChoiceTests(unittest.IsolatedAsyncioTestCase):
    """A service's own sign-in page gets its one button pressed, in a real browser."""

    async def asyncSetUp(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for the sign-in fixture")
            self.skipTest("Optional Chromium is unavailable")
        self.visits = []

    async def route(self, route):
        url = urlsplit(route.request.url)
        self.visits.append((url.hostname, url.path))
        if url.hostname == "service.example" and url.path == "/":
            body = '<script>location.replace("https://chooser.example/login")</script>'
        elif url.hostname == "chooser.example":
            body = (
                "<p>Choose how to sign in</p>"
                "<button onclick=\"location.href='https://chooser.example/local'\">Local account</button>"
                "<button onclick=\"location.href='https://service.example/home'\">"
                "\n   Staff and Students\n   </button>"
            )
        elif url.hostname == "service.example" and url.path == "/home":
            body = "<h1>Welcome</h1>"
        else:
            await route.abort()
            return
        await route.fulfill(content_type="text/html", body=body)

    async def run_sign_in(self, choice):
        async def ready(page):
            return urlsplit(page.url).path == "/home"

        async with microsoft_browser(headless=True) as context:
            await context.route("**/*", self.route)
            page = await context.new_page()
            await sign_in(
                page,
                Credentials("student", "student@e.ntu.edu.sg", "unused", "r"),
                entry_url="https://service.example/",
                service_hosts={"service.example"},
                signed_in=ready,
                resume_only=True,
                choice=choice,
            )

    async def test_the_named_button_is_pressed_and_the_service_is_reached(self):
        await self.run_sign_in(AccountChoice("chooser.example", "Staff and Students"))
        self.assertIn(("service.example", "/home"), self.visits)
        self.assertNotIn(("chooser.example", "/local"), self.visits)

    async def test_without_a_choice_the_page_is_an_unexpected_host(self):
        with self.assertRaisesRegex(MicrosoftLoginError, "unexpected host"):
            await self.run_sign_in(None)
        self.assertNotIn(("service.example", "/home"), self.visits)


if __name__ == "__main__":
    unittest.main()
