"""Offline integration tests for the application-owned Chromium instance."""

import asyncio
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from all_abt_ntu.application import Application
from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.chromium import browser_context
from all_abt_ntu.shared.microsoft.login import microsoft_browser
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile, MicrosoftProfileError
from tests.shared.microsoft.test_profile import saved_profile


class SharedChromiumTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required")
            self.skipTest("Optional Chromium is unavailable")
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        settings = patch.dict(
            os.environ,
            {
                "XDG_STATE_HOME": local.name,
                "LOCALAPPDATA": local.name,
                "CAREERAXIS_HEADLESS": "true",
                "NTULEARN_HEADLESS": "true",
            },
        )
        settings.start()
        self.addCleanup(settings.stop)
        self.app = Application()
        self.addAsyncCleanup(self.app.close)
        self.owner = self.app.chromium

    async def test_concurrent_services_share_one_browser_and_isolate_cookies(self):
        sessions = [
            self.app.stars_personal,
            self.app.careeraxis_session,
            self.app.library_session,
            self.app.onestop_session,
        ]
        self.assertIs(self.app.learn_session.browser_owner, self.owner)
        self.assertIs(self.app.outlook_session.browser_owner, self.owner)
        self.assertFalse(self.owner.started)

        def open_service(session, name):
            page = session._open()
            page.set_content("<h1>Offline fixture</h1>")
            self.assertEqual(page.locator("h1").first.inner_text(), "Offline fixture")
            session._context.add_cookies(
                [{"name": "id", "value": name, "url": "https://example.invalid/"}]
            )
            return session._context.cookies()[0]["value"]

        results = await asyncio.gather(
            *(
                asyncio.to_thread(s._run, open_service, s, s._thread_name)
                for s in sessions
            )
        )
        self.assertEqual(results, [s._thread_name for s in sessions])

        async def inspect():
            async with microsoft_browser(headless=True) as microsoft:
                browser = microsoft.browser
                self.assertEqual(len(browser.contexts), 5)
                self.assertEqual(await microsoft.cookies(), [])
                async with browser_context(service_workers="block") as video:
                    self.assertIs(video.browser, browser)
                    self.assertEqual(len(browser.contexts), 6)
                    self.assertEqual(await video.cookies(), [])
                self.assertEqual(len(browser.contexts), 5)
            self.assertEqual(len(browser.contexts), 4)

        await self.owner.run(inspect)
        for session in sessions:
            session._run(session._dispose)
        self.assertIsNone(self.owner._browser)

    async def test_saved_profile_can_join_after_a_portal_and_logout_independently(self):
        profile = saved_profile("test")
        session = self.app.onestop_session
        session._run(lambda: session._open(revision="test"))

        async def microsoft():
            async with microsoft_browser(headless=True, profile=profile) as context:
                self.assertEqual(len(context.browser.contexts), 2)
                await context.add_cookies(
                    [{"name": "id", "value": "auth", "url": "https://example.invalid/"}]
                )
                await context.new_page()

        await self.owner.run(microsoft)
        self.assertEqual(session._run(lambda: session._context.cookies()), [])
        await self.app.outlook_session.forget_microsoft_login()
        self.assertFalse(profile.remembered())
        self.assertEqual(session._run(lambda: session._page.evaluate("1 + 1")), 2)
        session.close()
        self.assertFalse(profile.directory.exists())
        self.assertIsNone(self.owner._browser)

    async def test_persistent_profile_first_and_ordinary_portal_last(self):
        profile = MicrosoftProfile("test")
        session = self.app.library_session

        async def check():
            async with microsoft_browser(headless=True, profile=profile) as context:
                profile.mark_remembered()
                await asyncio.to_thread(session._run, session._open)
                self.assertEqual(len(context.browser.contexts), 2)
            self.assertEqual(context.pages, [])
            async with microsoft_browser(headless=True, profile=profile) as resumed:
                self.assertIs(resumed, context)
                await resumed.new_page()

        await self.owner.run(check)
        session.close()
        self.assertTrue(profile.remembered())
        with profile.own():
            pass

    async def test_recover_after_disconnect_without_replaying_an_operation(self):
        first, second = self.app.library_session, self.app.stars_personal
        first._run(first._open)
        second._run(second._open)
        browser = self.owner._browser
        await self.owner.run(browser.close)
        first._run(first._open)
        self.assertIsNot(self.owner._browser, browser)
        second._run(second._open)
        self.assertEqual(len(self.owner._browser.contexts), 2)

    async def test_incompatible_profile_does_not_kill_existing_context(self):
        session = self.app.onestop_session
        session._run(session._open)
        with self.assertRaisesRegex(MicrosoftProfileError, "idle"):
            await self.owner.run(self.owner.acquire, profile=MicrosoftProfile("other"))
        self.assertEqual(session._run(lambda: session._page.evaluate("2 + 3")), 5)

    async def test_sync_workflow_navigation_and_response_hooks(self):
        session = self.app.stars_personal

        def operation():
            page = session._browser_page()
            requests = []

            def seen(request):
                requests.append(request.url)

            page.on("request", seen)

            async def fixture(route):
                await route.fulfill(status=200, body="offline")

            page.route("**/*", fixture)
            with page.expect_response(lambda r: r.status == 200, timeout=5000) as info:
                page.goto("https://example.invalid/")
            page.remove_listener("request", seen)
            self.assertEqual(info.value.body(), b"offline")
            self.assertEqual(session._last_browser_status, 200)
            with page.expect_navigation(timeout=5000) as nav:
                page.goto("https://example.invalid/next")
            self.assertEqual(nav.value.status, 200)
            self.assertEqual(requests, ["https://example.invalid/"])

        session._run(operation)

    async def test_ntulearn_sso_uses_a_temporary_context_in_the_running_browser(self):
        from all_abt_ntu.shared.credentials import Credentials

        portal = self.app.careeraxis_session
        portal._run(portal._open)
        acquire = self.owner.acquire
        contexts = []

        async def intercept(**options):
            context = await acquire(**options)
            contexts.append(context)

            async def fixture(route):
                await route.fulfill(
                    content_type="text/html",
                    body="<script>history.replaceState(null, '', '/ultra/home')</script>",
                    headers={"Set-Cookie": "BbRouter=fixture; Secure; Path=/"},
                )

            await context.route("**/*", fixture)
            return context

        with patch.object(self.owner, "acquire", intercept):
            cookies = await self.app.learn_session.auth.sso_login(
                Credentials("student", "student@e.ntu.edu.sg", "dummy", "revision"),
                headless=True,
            )
        self.assertEqual(cookies[0].value, "fixture")
        self.assertIs(contexts[0].browser, self.owner._browser)
        self.assertEqual(len(self.owner._browser.contexts), 1)
        self.assertEqual(portal._run(lambda: portal._context.cookies()), [])

    async def test_cancelled_temporary_context_leaves_other_sessions_running(self):
        portal = self.app.library_session
        portal._run(portal._open)
        loop = asyncio.get_running_loop()
        opened = asyncio.Event()
        released = asyncio.Event()

        async def pending():
            try:
                async with browser_context() as context:
                    await context.new_page()
                    loop.call_soon_threadsafe(opened.set)
                    await asyncio.Event().wait()
            finally:
                loop.call_soon_threadsafe(released.set)

        task = asyncio.create_task(self.owner.run(pending))
        await asyncio.wait_for(opened.wait(), 10)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(released.wait(), 10)
        self.assertEqual(len(self.owner._browser.contexts), 1)
        portal.close()
        self.assertIsNone(self.owner._browser)

    async def test_video_capture_uses_and_releases_an_isolated_context(self):
        from pathlib import Path
        from all_abt_ntu.services.ntulearn.services.videos import service

        portal = self.app.library_session
        portal._run(portal._open)
        learn = self.app.learn
        manifest = "https://api.sg.kaltura.com/p/1/sp/2/playManifest/entryId/demo/format/applehttp"
        # Navigate straight to a synthetic manifest. The capture handler intercepts
        # and aborts the request before it reaches the network.
        with (
            TemporaryDirectory() as local,
            patch.object(learn, "resolve_course_id", return_value="_1_1"),
            patch.object(learn, "get_content_record", return_value={"body": "fixture"}),
            patch.object(service, "_player", return_value=(manifest, "demo")),
            patch.object(learn.session, "download_kaltura_video") as save,
            patch.object(self.owner, "acquire", wraps=self.owner.acquire) as acquire,
        ):
            await service.download_video(
                learn, "_1_1", "_2_1", str(Path(local) / "video.mp4")
            )
        self.assertEqual(acquire.await_count, 1)
        self.assertEqual(acquire.await_args.kwargs["service_workers"], "block")
        self.assertIn("/format/download/", save.await_args.args[0])
        self.assertEqual(len(self.owner._browser.contexts), 1)
