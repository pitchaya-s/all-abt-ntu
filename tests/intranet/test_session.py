from contextlib import suppress
import unittest
from unittest.mock import AsyncMock, Mock, patch

from all_abt_ntu.services.outlook.browser.session import OutlookError, OutlookSession
from all_abt_ntu.shared.microsoft.login import MicrosoftAuthStatus

ENTRY = "https://entuedu.sharepoint.com/sites/Student"


class SiteCookieTests(unittest.IsolatedAsyncioTestCase):
    def session(self, cookies):
        session = OutlookSession()
        self.addCleanup(session._idle.cancel)
        session._status = MicrosoftAuthStatus(state="signed_in")
        self.extra = Mock(close=AsyncMock())
        self.extra.context.cookies = AsyncMock(return_value=cookies)
        self.extra.context.clear_cookies = AsyncMock()
        session._workspace = Mock()
        session._workspace.page.context.new_page = AsyncMock(return_value=self.extra)
        self.credentials = Mock(revision="revision")
        patcher = patch.object(
            session, "_credentials", AsyncMock(return_value=self.credentials)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return session

    async def call(self, session):
        ready = AsyncMock()
        with (
            patch(
                "all_abt_ntu.services.outlook.browser.session.read_credentials",
                return_value=self.credentials,
            ),
            patch(
                "all_abt_ntu.services.outlook.browser.session.sign_in", AsyncMock()
            ) as sign_in,
        ):
            found = await session.site_cookies(
                ENTRY,
                hosts={"entuedu.sharepoint.com"},
                ready=ready,
                names=("FedAuth", "rtFa"),
            )
        return found, sign_in, ready

    async def test_only_the_named_cookies_leave_and_the_page_is_closed(self):
        session = self.session(
            [
                {"name": "FedAuth", "value": "a"},
                {"name": "rtFa", "value": "b"},
                {"name": "SPA_RT", "value": "refresh-token"},
                {"name": "msal.cache.encryption", "value": "key"},
            ]
        )
        found, sign_in, ready = await self.call(session)
        self.assertEqual(found, {"FedAuth": "a", "rtFa": "b"})
        self.extra.close.assert_awaited_once()
        arguments = sign_in.await_args
        self.assertEqual(arguments.args[0], self.extra)
        self.assertEqual(arguments.kwargs["entry_url"], ENTRY)
        self.assertTrue(
            arguments.kwargs["resume_only"]
        )  # a saved sign-in is reused, never a new prompt
        self.assertIs(arguments.kwargs["signed_in"], ready)

    async def test_a_missing_cookie_is_an_error_and_the_page_is_still_closed(self):
        session = self.session([{"name": "FedAuth", "value": "a"}])
        with self.assertRaisesRegex(OutlookError, "did not complete"):
            await self.call(session)
        self.extra.close.assert_awaited_once()

    async def test_a_site_session_holds_only_the_cookies_the_site_receives(self):
        cookies = [{"name": "glide_session", "value": "a"}]
        session = self.session(cookies)
        with (
            patch(
                "all_abt_ntu.services.outlook.browser.session.read_credentials",
                return_value=self.credentials,
            ),
            patch(
                "all_abt_ntu.services.outlook.browser.session.sign_in", AsyncMock()
            ) as sign_in,
        ):
            found = await session.site_session(
                ENTRY,
                hosts={"entuedu.sharepoint.com"},
                ready=AsyncMock(),
                expected_revision="revision",
            )
        self.assertEqual(found, cookies)
        self.extra.context.cookies.assert_awaited_once_with(ENTRY)
        self.extra.context.clear_cookies.assert_not_awaited()
        self.assertTrue(sign_in.await_args.kwargs["resume_only"])
        self.extra.close.assert_awaited_once()

    async def test_a_finished_sign_in_leaves_no_cookies_of_hosts_it_passed(self):
        # LibAuth counts completed sign-ins there and refuses the sixth.
        for error in (None, OutlookError("no")):
            with self.subTest(error=error):
                session = self.session([])
                with (
                    patch(
                        "all_abt_ntu.services.outlook.browser.session.read_credentials",
                        return_value=self.credentials,
                    ),
                    patch(
                        "all_abt_ntu.services.outlook.browser.session.sign_in",
                        AsyncMock(side_effect=error),
                    ),
                    suppress(OutlookError),
                ):
                    await session.site_session(
                        "https://libcalendar.ntu.edu.sg/space/1",
                        hosts={"libcalendar.ntu.edu.sg", "au.libauth.com"},
                        ready=AsyncMock(),
                    )
                cleared = self.extra.context.clear_cookies
                if error is None:
                    cleared.assert_awaited_once_with(domain="au.libauth.com")
                else:
                    # A sign-in that keeps failing still meets LibAuth's limit.
                    cleared.assert_not_awaited()

    async def test_a_changed_account_is_rejected_before_opening_a_site_page(self):
        session = self.session([])
        with self.assertRaisesRegex(OutlookError, "account changed"):
            await session.site_cookies(
                ENTRY,
                hosts={"entuedu.sharepoint.com"},
                ready=AsyncMock(),
                names=("FedAuth",),
                expected_revision="old-revision",
            )
        session._workspace.page.context.new_page.assert_not_awaited()

    async def test_a_failed_sign_in_closes_the_page_too(self):
        session = self.session([])
        with (
            patch(
                "all_abt_ntu.services.outlook.browser.session.read_credentials",
                return_value=self.credentials,
            ),
            patch(
                "all_abt_ntu.services.outlook.browser.session.sign_in",
                AsyncMock(side_effect=OutlookError("no")),
            ),
            self.assertRaises(OutlookError),
        ):
            await session.site_cookies(
                ENTRY,
                hosts={"entuedu.sharepoint.com"},
                ready=AsyncMock(),
                names=("FedAuth",),
            )
        self.extra.close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
