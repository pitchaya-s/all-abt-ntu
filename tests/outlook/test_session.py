"""Outlook operations share one browser page, so they take turns."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from all_abt_ntu.services.outlook.browser.session import OutlookError, OutlookSession
from all_abt_ntu.shared.microsoft.login import MicrosoftAuthStatus
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile


class OutlookSessionTurnTests(unittest.IsolatedAsyncioTestCase):
    async def test_http_clients_require_an_active_or_remembered_sign_in(self):
        session = OutlookSession()
        self.addAsyncCleanup(session.close)
        credentials = AsyncMock(return_value=Mock(revision="revision"))
        with (
            patch.object(session, "_credentials", credentials),
            patch.object(
                MicrosoftProfile, "remembered", return_value=True
            ) as remembered,
        ):
            self.assertEqual(await session.account_revision(), "revision")
            remembered.return_value = False
            with self.assertRaisesRegex(OutlookError, "sign-in is required"):
                await session.account_revision()
            session._status = MicrosoftAuthStatus(state="signed_in")
            self.assertEqual(await session.account_revision(), "revision")

    async def test_operations_started_together_run_one_at_a_time(self):
        session = OutlookSession()
        self.addCleanup(session._idle.cancel)
        session._status = MicrosoftAuthStatus(state="signed_in")
        session._workspace = Mock()
        events = []

        async def use(name):
            async with session.operation() as browser:
                self.assertIs(browser, session._workspace)
                events.append(name + " starts")
                await asyncio.sleep(0.02)
                events.append(name + " ends")

        credentials = AsyncMock(return_value=Mock(revision="revision"))
        with patch.object(session, "_credentials", credentials):
            await asyncio.gather(*(use(name) for name in "abcd"))

        self.assertEqual(
            events, [f"{name} {step}" for name in "abcd" for step in ("starts", "ends")]
        )


if __name__ == "__main__":
    unittest.main()
