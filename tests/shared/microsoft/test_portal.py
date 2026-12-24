"""Services that take their session from the shared Microsoft sign-in."""

import os
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from all_abt_ntu.services.library.facilities.session import FacilitySession
from all_abt_ntu.services.library.models import LibraryError
from all_abt_ntu.services.onestop.models import OneStopError
from all_abt_ntu.services.onestop.session import PORTAL, OneStopSession
from all_abt_ntu.services.outlook.browser.session import OutlookError
from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.credentials import save_credentials
from tests.shared.credential_fixtures import stored_credentials

from .fake_session import FakeMicrosoftSession

COOKIE = {
    "name": "site_session",
    "value": "valid",
    "domain": "ntuadminonestop.service-now.com",
    "path": "/",
    "secure": True,
}
MICROSOFT = "https://login.microsoftonline.com/authorize"


class PortalAccountTests(unittest.TestCase):
    def setUp(self):
        accounts = stored_credentials()
        accounts.__enter__()
        self.addCleanup(accounts.__exit__, None, None, None)

    def session(self, microsoft, kind=OneStopSession):
        session = kind(microsoft)
        self.addCleanup(session.close)
        return session

    def test_a_missing_microsoft_sign_in_is_explained_before_a_browser_opens(self):
        microsoft = FakeMicrosoftSession(problem="Microsoft sign-in is required.")
        for kind, error, read in (
            (OneStopSession, OneStopError, lambda s: s.read("sc_home")),
            (FacilitySession, LibraryError, lambda s: s.get_schedule("2026-10-24", 1)),
        ):
            with self.subTest(kind=kind.__name__):
                session = self.session(microsoft, kind)
                session._context = context = Mock()
                with self.assertRaisesRegex(error, "Microsoft sign-in is required"):
                    read(session)
                # A session opened under a sign-in that is now gone does not stay usable.
                context.close.assert_called_once()
                self.assertIsNone(session._context)
        self.assertEqual(microsoft.calls, [])

    def test_a_failed_microsoft_sign_in_keeps_its_explanation(self):
        microsoft = FakeMicrosoftSession(error=OutlookError("Renew the sign-in."))
        session = self.session(microsoft)
        with self.assertRaisesRegex(OneStopError, "Renew the sign-in"):
            session.read("sc_home")
        self.assertIsNone(session._context)

    def test_another_saved_account_gets_a_new_browser_context(self):
        session = self.session(FakeMicrosoftSession())
        session._run(session._credentials)
        session._context = context = Mock()
        session._run(session._credentials)
        context.close.assert_not_called()
        save_credentials("other001", "new-test-secret")
        session._run(session._credentials)
        context.close.assert_called_once()

    def test_an_account_that_is_not_a_student_is_refused_without_signing_in(self):
        save_credentials("example@ntu.edu.sg", "test-secret")
        microsoft = FakeMicrosoftSession()
        with self.assertRaisesRegex(OneStopError, "student network account"):
            self.session(microsoft).read("sc_home")
        self.assertEqual(microsoft.calls, [])


class PortalBrowserTests(unittest.TestCase):
    """The site sends a browser without a valid cookie to Microsoft."""

    def setUp(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for the portal sign-in fixture")
            self.skipTest("Optional Chromium is unavailable")
        accounts = stored_credentials()
        accounts.__enter__()
        self.addCleanup(accounts.__exit__, None, None, None)
        self.status = 200
        self.microsoft = FakeMicrosoftSession([COOKIE])
        self.session = OneStopSession(self.microsoft)
        self.addCleanup(self.session.close)
        open_browser = self.session._open

        def open_with_fixture(**options):
            opened = self.session._context is not None
            page = open_browser(**options)
            if not opened:
                self.session._context.route("**/*", self.respond)
            return page

        patcher = patch.object(self.session, "_open", open_with_fixture)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def respond(self, route):
        request = route.request
        host = urlsplit(request.url).hostname
        if host == "login.microsoftonline.com":
            await route.fulfill(content_type="text/html", body="Pick an account")
        elif "site_session=valid" in (await request.all_headers()).get("cookie", ""):
            await route.fulfill(
                status=self.status,
                content_type="text/html",
                body="<script>var logged_in = true</script>",
            )
        else:
            await route.fulfill(
                content_type="text/html",
                body=f'<script>location.replace("{MICROSOFT}")</script>',
            )

    def visit(self):
        self.session._run(self.session._credentials)
        self.session._run(self.session._visit, PORTAL)

    def test_the_site_session_is_reused_until_it_expires(self):
        self.visit()
        revision = self.session._revision
        self.assertEqual(self.microsoft.calls, [(PORTAL, revision)])
        self.visit()
        self.assertEqual(len(self.microsoft.calls), 1)
        # The site has ended the session, and answers with Microsoft's sign-in page.
        self.session._run(lambda: self.session._context.clear_cookies())
        self.visit()
        self.assertEqual(self.microsoft.calls, [(PORTAL, revision)] * 2)

    def test_a_session_the_site_refuses_is_not_retried_forever(self):
        self.microsoft.cookies = [{**COOKIE, "value": "refused"}]
        with self.assertRaisesRegex(OneStopError, "did not accept"):
            self.visit()
        self.assertEqual(len(self.microsoft.calls), 1)

    def test_an_unavailable_site_is_not_mistaken_for_a_signed_out_one(self):
        self.status = 503
        with self.assertRaisesRegex(OneStopError, "HTTP 503"):
            self.visit()
        self.assertEqual(len(self.microsoft.calls), 1)

    def test_a_page_that_never_loads_is_reported(self):
        self.visit()
        with (
            patch.object(OneStopSession, "_ready", "() => false"),
            patch("all_abt_ntu.shared.microsoft.portal._LOAD_SECONDS", 0.3),
            self.assertRaisesRegex(OneStopError, "did not finish loading"),
        ):
            self.visit()


if __name__ == "__main__":
    unittest.main()
