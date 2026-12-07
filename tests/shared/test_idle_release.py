"""Signed-in browsers are closed after a quiet period and reopened on demand."""

import asyncio
import os
import time
import unittest
from threading import Event, current_thread
from unittest.mock import AsyncMock, Mock, patch

from all_abt_ntu.services.library.facilities.session import FacilitySession
from all_abt_ntu.services.outlook.browser.session import OutlookSession
from all_abt_ntu.services.outlook.models import OutlookAuthStatus
from all_abt_ntu.shared.browser import IdleRelease, idle_seconds
from all_abt_ntu.shared.settings import SettingsError


class IdleReleaseTests(unittest.TestCase):
    def test_release_runs_once_after_the_quiet_period(self):
        released = []
        done = Event()

        def release():
            released.append(time.monotonic())
            done.set()

        idle = IdleRelease(release, seconds=0.05)
        self.addCleanup(idle.cancel)
        started = time.monotonic()
        idle.touch()
        self.assertFalse(idle.expired())
        self.assertTrue(done.wait(timeout=2))
        self.assertGreaterEqual(released[0] - started, 0.05)
        self.assertTrue(idle.expired())
        time.sleep(0.15)
        self.assertEqual(len(released), 1)

    def test_use_postpones_the_release_and_cancel_prevents_it(self):
        release = Mock()
        idle = IdleRelease(release, seconds=0.2)
        for _ in range(4):
            idle.touch()
            time.sleep(0.1)
        release.assert_not_called()
        idle.cancel()
        time.sleep(0.3)
        release.assert_not_called()

    def test_a_closed_owner_is_ignored(self):
        idle = IdleRelease(Mock(side_effect=RuntimeError("shut down")), seconds=0.01)
        idle.touch()
        time.sleep(0.1)
        self.assertTrue(idle.expired())

    def test_idle_setting_is_bounded(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NTU_BROWSER_IDLE_SECONDS", None)
            self.assertEqual(idle_seconds(), 900.0)
        with patch.dict(os.environ, {"NTU_BROWSER_IDLE_SECONDS": "120"}):
            self.assertEqual(idle_seconds(), 120.0)
        for value in ("5", "never", "1e9"):
            with self.subTest(value=value):
                with patch.dict(os.environ, {"NTU_BROWSER_IDLE_SECONDS": value}):
                    with self.assertRaises(SettingsError):
                        idle_seconds()


class SessionIdleTests(unittest.IsolatedAsyncioTestCase):
    def test_pinned_thread_session_closes_its_browser_on_its_own_thread(self):
        session = FacilitySession()
        self.addCleanup(session.close)
        session._idle.cancel()
        session._idle = IdleRelease(
            lambda: session._executor.submit(session._dispose_if_idle), seconds=0.05
        )
        closed_on = []
        browser, playwright = Mock(), Mock()
        browser.close.side_effect = lambda: closed_on.append(current_thread().name)
        session._browser, session._playwright = browser, playwright
        session._idle.touch()
        deadline = time.monotonic() + 2
        while session._browser is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNone(session._browser)
        browser.close.assert_called_once()
        playwright.stop.assert_called_once()
        self.assertTrue(closed_on[0].startswith("libfacilities"))

    def test_a_recent_call_keeps_the_browser_open(self):
        session = FacilitySession()
        self.addCleanup(session.close)
        session._browser = browser = Mock()
        # The timer fired, but a call arrived before the release reached the thread.
        session._idle.touch()
        session._executor.submit(session._dispose_if_idle).result()
        self.assertIs(session._browser, browser)

    async def test_outlook_releases_only_a_remembered_sign_in(self):
        for remembered in (True, False):
            with self.subTest(remembered=remembered):
                session = OutlookSession()
                session._idle.cancel()
                session._idle = IdleRelease(
                    session._schedule_idle_release, seconds=0.05
                )
                session._status = OutlookAuthStatus(state="signed_in")
                session._profile = object() if remembered else None
                session._workspace = object()
                with patch.object(session, "_close_browser", AsyncMock()) as close:
                    session._loop = asyncio.get_running_loop()
                    session._idle.touch()
                    await asyncio.sleep(0.3)
                    self.assertEqual(close.await_count, int(remembered))
                self.assertEqual(
                    session._status.state, "signed_out" if remembered else "signed_in"
                )
                session._idle.cancel()


if __name__ == "__main__":
    unittest.main()
