import time
import unittest
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event
from unittest.mock import patch

import httpx

from all_abt_ntu.public_http_client import PublicHTTPClient, PublicRequestError

URL = "https://example.org/feed"


class PublicHTTPTests(unittest.TestCase):
    def setUp(self):
        schedulers = patch.dict(
            "all_abt_ntu.public_http_client._SCHEDULERS", clear=True
        )
        schedulers.start()
        self.addCleanup(schedulers.stop)
        self.clock_offset = 0.0
        clock = patch(
            "all_abt_ntu.public_http_client.monotonic",
            side_effect=lambda: time.monotonic() + self.clock_offset,
        )
        clock.start()
        self.addCleanup(clock.stop)

    def advance_clock(self, delay):
        self.clock_offset += delay

    def skip_wait(self):
        return patch(
            "all_abt_ntu.public_http_client.time.sleep", side_effect=self.advance_clock
        )

    def make_client(self, handler, *, content_types=("application/json",)):
        client = PublicHTTPClient(
            "Example service",
            ["example.org", "static.example.org"],
            set(content_types),
            transport=httpx.MockTransport(handler),
        )
        self.addCleanup(client.close)
        return client

    def test_http_pool_opens_on_first_request_and_is_reused(self):
        def respond(request):
            return httpx.Response(200, json={"ok": True})

        with patch(
            "all_abt_ntu.public_http_client.httpx.Client", wraps=httpx.Client
        ) as factory:
            idle = self.make_client(respond)
            with patch.object(idle._transport, "close") as close:
                idle.close()
                close.assert_called_once_with()
            factory.assert_not_called()

            active = self.make_client(respond)
            with self.skip_wait():
                active.get(URL)
                active.get(URL + "?another=1")
            factory.assert_called_once()
            self.assertFalse(active.client.is_closed)
            active.close()
            self.assertTrue(active.client.is_closed)

    def test_close_waits_for_a_read_that_has_not_opened_its_pool_yet(self):
        client = self.make_client(lambda request: httpx.Response(200, json={}))
        entered, closing, release = Event(), Event(), Event()
        fetch = client._fetch

        def paused_fetch(url):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("The test did not release the read.")
            return fetch(url)

        def draining(flights):
            closing.set()
            return wait(flights)

        with (
            patch.object(client, "_fetch", side_effect=paused_fetch),
            patch("all_abt_ntu.public_http_client.wait", side_effect=draining),
            ThreadPoolExecutor(max_workers=2) as workers,
        ):
            read = workers.submit(client.get, URL)
            try:
                self.assertTrue(entered.wait(5))
                close = workers.submit(client.close)
                self.assertTrue(closing.wait(5))
                self.assertFalse(close.done())
            finally:
                release.set()
            self.assertEqual(read.result(timeout=5)[0], b"{}")
            close.result(timeout=5)
        self.assertTrue(client.client.is_closed)

    def test_cache_refresh_expiry_and_no_auth_headers(self):
        requests = []

        def handle(request):
            requests.append(request)
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "set-cookie": "session=private",
                },
                content=b"{}",
                request=request,
            )

        client = self.make_client(handle)
        with self.skip_wait():
            first = client.get(URL)
            self.assertFalse(first[1]["cached"])
            self.assertTrue(client.get(URL)[1]["cached"])
            self.assertEqual(
                first[1]["retrieved_at"], client.get(URL)[1]["retrieved_at"]
            )
            client.get(URL, refresh=True)
            self.assertEqual(len(requests), 2)
            stamp, body, retrieved = client._cache[URL]
            client._cache[URL] = (stamp - 301, body, retrieved)
            self.assertFalse(client.get(URL)[1]["cached"])
            self.assertEqual(len(requests), 3)
        for request in requests:
            self.assertNotIn("cookie", request.headers)
            self.assertNotIn("authorization", request.headers)

    def test_cache_evicts_least_recently_used_entries_by_bytes(self):
        client = self.make_client(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"1234",
                request=request,
            )
        )
        with (
            patch("all_abt_ntu.public_http_client.MAX_CACHE_BYTES", 8),
            self.skip_wait(),
        ):
            client.get(URL + "?1")
            client.get(URL + "?2")
            client.get(URL + "?1")
            client.get(URL + "?3")
        self.assertEqual(list(client._cache), [URL + "?1", URL + "?3"])

    def test_research_data_host_has_conservative_shared_pacing(self):
        from all_abt_ntu.public_http_client import _scheduler_for

        scheduler = _scheduler_for("https://researchdata.ntu.edu.sg/api/datasets")
        self.assertGreaterEqual(scheduler._interval, 60.0)
        self.assertIs(
            scheduler, _scheduler_for("https://researchdata.ntu.edu.sg/other")
        )

    def test_parse_failure_evicts_only_the_response_that_failed(self):
        client = self.make_client(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )
        )
        with self.skip_wait():
            with self.assertRaises(ValueError):
                with client.parsed_response(URL):
                    raise ValueError("bad response")
            self.assertNotIn(URL, client._cache)
            with self.assertRaises(ValueError):
                with client.parsed_response(URL):
                    client.get(URL, refresh=True)
                    raise ValueError("old response")
            self.assertIn(URL, client._cache)

    def test_only_allowed_https_redirects_are_followed(self):
        client = self.make_client(lambda request: self.fail("Unexpected request"))
        for url in [
            "http://example.org/feed",
            "https://evil.example/feed",
            "https://example.org:8443/feed",
            "https://user@example.org/feed",
        ]:
            with self.assertRaises(PublicRequestError):
                client.get(url)

        requests = []

        def allowed(request):
            requests.append(request)
            if request.url.host == "example.org":
                return httpx.Response(
                    302,
                    headers={"location": "https://static.example.org/feed"},
                    request=request,
                )
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )

        client = self.make_client(allowed)
        with self.skip_wait():
            client.get(URL)
        self.assertEqual(
            [request.url.host for request in requests],
            ["example.org", "static.example.org"],
        )

        def denied(request):
            return httpx.Response(
                302, headers={"location": "https://evil.example/feed"}, request=request
            )

        unsafe = self.make_client(denied)
        with (
            self.skip_wait(),
            self.assertRaises(PublicRequestError),
        ):
            unsafe.get(URL)

    def test_bad_content_and_oversized_responses_are_not_cached(self):
        for response in [
            lambda request: httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b"<html/>",
                request=request,
            ),
            lambda request: httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b" " * (8_000_001),
                request=request,
            ),
        ]:
            client = self.make_client(response)
            with (
                self.skip_wait(),
                self.assertRaises(PublicRequestError),
            ):
                client.get(URL)
            self.assertFalse(client._cache)

    def test_encoded_public_response_is_rejected_before_reading_the_body(self):
        class UnreadStream(httpx.SyncByteStream):
            def __iter__(self):
                raise AssertionError("Encoded response body was read.")

        def respond(request):
            self.assertEqual(request.headers["accept-encoding"], "identity")
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "content-encoding": "gzip",
                },
                stream=UnreadStream(),
            )

        client = self.make_client(respond)
        with self.assertRaisesRegex(
            PublicRequestError, "unsupported response encoding"
        ):
            client.get(URL)

    def test_transient_failures_retry_once_without_leaking_details(self):
        for status, attempts in ((503, 2), (403, 1)):
            seen = []

            def handle(request, status=status, seen=seen):
                seen.append(request)
                return httpx.Response(
                    status, headers={"retry-after": "0"}, request=request
                )

            client = self.make_client(handle)
            with (
                self.skip_wait(),
                self.assertRaises(PublicRequestError) as caught,
            ):
                client.get(URL)
            self.assertEqual(len(seen), attempts)
            self.assertNotIn("private error detail", str(caught.exception))

        seen = []

        def connection_error(request):
            seen.append(request)
            raise httpx.ConnectError("private error detail", request=request)

        client = self.make_client(connection_error)
        with (
            self.skip_wait(),
            self.assertRaises(PublicRequestError) as caught,
        ):
            client.get(URL)
        self.assertEqual(len(seen), 2)
        self.assertNotIn("private error detail", str(caught.exception))

    def test_rate_limits_honor_long_numeric_and_http_date_delays(self):
        date = (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime(
            "%a, %d %b %Y %H:%M:%S GMT"
        )
        for url, value in ((URL, "120"), ("https://static.example.org/feed", date)):
            seen = []

            def handle(request, value=value, seen=seen):
                seen.append(request)
                return httpx.Response(
                    429, headers={"retry-after": value}, request=request
                )

            client = self.make_client(handle)
            with (
                self.skip_wait(),
                self.assertRaises(PublicRequestError),
            ):
                client.get(url)
            with self.assertRaisesRegex(PublicRequestError, "cooldown"):
                client.get(url + "?another=1")
            self.assertEqual(len(seen), 1)

    def test_redirected_rate_limit_applies_to_the_host_that_sent_it(self):
        redirect = "https://static.example.org/feed"
        statuses = iter((429, 200))

        def handle(request):
            if request.url.host == "example.org":
                return httpx.Response(302, headers={"location": redirect})
            return httpx.Response(
                next(statuses),
                headers={"retry-after": "2", "content-type": "application/json"},
                content=b"{}",
            )

        client = self.make_client(handle)
        with (
            self.skip_wait(),
            patch("all_abt_ntu.public_http_client.defer_host_requests") as defer,
        ):
            body, _ = client.get(URL)
        self.assertEqual(body, b"{}")
        defer.assert_called_once_with(redirect, 2)

    def test_queued_request_observes_retry_after_before_response_cleanup(self):
        first_started = Event()
        pacing = Event()
        closing = Event()
        second_finished = Event()
        requests = []

        class BlockingClose(httpx.SyncByteStream):
            def close(self):
                closing.set()
                if not second_finished.wait(3):
                    raise AssertionError("The queued request did not finish")

        def handle(request):
            requests.append(request.url.path)
            if request.url.path == "/busy":
                first_started.set()
                self.assertTrue(pacing.wait(3))
                return httpx.Response(
                    429, headers={"Retry-After": "30"}, stream=BlockingClose()
                )
            return httpx.Response(200, json={})

        def wait_for_cooldown(delay):
            pacing.set()
            self.assertTrue(closing.wait(3))
            self.advance_clock(delay)

        def queued_get():
            try:
                return client.get("https://example.org/queued")
            finally:
                second_finished.set()

        client = self.make_client(handle)
        with (
            patch.dict(
                "os.environ",
                {
                    "NTU_PUBLIC_HTTP_INTERVAL_SECONDS": "2",
                    "NTU_PUBLIC_HTTP_CONCURRENCY": "2",
                },
            ),
            patch(
                "all_abt_ntu.public_http_client.time.sleep",
                side_effect=wait_for_cooldown,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            busy = pool.submit(client.get, "https://example.org/busy")
            self.assertTrue(first_started.wait(3))
            queued = pool.submit(queued_get)
            with self.assertRaisesRegex(PublicRequestError, "cooldown"):
                queued.result(timeout=4)
            with self.assertRaisesRegex(PublicRequestError, "HTTP 429"):
                busy.result(timeout=4)
        self.assertEqual(requests, ["/busy"])

    def test_independent_requests_can_overlap(self):
        both_started = Barrier(2)
        requests = []

        def handle(request):
            requests.append(request.url.path)
            both_started.wait(timeout=2)
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )

        client = self.make_client(handle)
        with (
            patch("all_abt_ntu.public_http_client.REQUEST_INTERVAL_SECONDS", 0),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            futures = [
                pool.submit(client.get, f"https://example.org/{path}")
                for path in ("one", "two")
            ]
            [future.result(timeout=3) for future in futures]
        self.assertCountEqual(requests, ["/one", "/two"])

    def test_host_concurrency_is_shared_across_service_clients(self):
        host = "shared-scheduler.example"
        url = f"https://{host}/feed"
        first_entered = Event()
        second_entered = Event()
        release_first = Event()

        def first_handler(request):
            first_entered.set()
            if not release_first.wait(timeout=2):
                raise TimeoutError("first fixture request was not released")
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )

        def second_handler(request):
            second_entered.set()
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )

        first = PublicHTTPClient(
            "first",
            [host],
            {"application/json"},
            transport=httpx.MockTransport(first_handler),
        )
        second = PublicHTTPClient(
            "second",
            [host],
            {"application/json"},
            transport=httpx.MockTransport(second_handler),
        )
        self.addCleanup(first.close)
        self.addCleanup(second.close)

        with (
            patch("all_abt_ntu.public_http_client.REQUEST_CONCURRENCY", 1),
            patch("all_abt_ntu.public_http_client.REQUEST_INTERVAL_SECONDS", 0),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first_request = pool.submit(first.get, url)
            self.assertTrue(first_entered.wait(timeout=2))
            second_request = pool.submit(second.get, url)
            self.assertFalse(second_entered.wait(timeout=0.05))
            release_first.set()
            first_request.result(timeout=2)
            second_request.result(timeout=2)

        self.assertTrue(second_entered.is_set())

    def test_same_url_is_single_flight(self):
        entered = Event()
        release = Event()
        requests = []

        def handle(request):
            requests.append(request.url.path)
            entered.set()
            if not release.wait(timeout=2):
                raise TimeoutError("test request was not released")
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )

        client = self.make_client(handle)
        with (
            patch("all_abt_ntu.public_http_client.REQUEST_INTERVAL_SECONDS", 0),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first = pool.submit(client.get, URL)
            self.assertTrue(entered.wait(timeout=2))
            second = pool.submit(client.get, URL)
            release.set()
            self.assertFalse(first.result(timeout=2)[1]["cached"])
            self.assertTrue(second.result(timeout=2)[1]["cached"])
        self.assertEqual(requests, ["/feed"])

    def test_closed_client_rejects_new_requests(self):
        client = self.make_client(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "application/json"},
                content=b"{}",
                request=request,
            )
        )
        client.close()
        with self.assertRaisesRegex(PublicRequestError, "client is closed"):
            client.get(URL)
