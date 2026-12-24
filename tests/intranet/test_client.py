import asyncio
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from all_abt_ntu.services.intranet.client import IntranetClient
from all_abt_ntu.services.intranet.models import IntranetError
from all_abt_ntu.services.outlook.browser.session import OutlookError
from all_abt_ntu.shared.local_files import confined_downloads

from .fixtures import ESERVICES, hit, search_response

REAL = httpx.AsyncClient
SITES = search_response(
    [
        hit("/sites/Student/dept/sasd", "SASD Offices", "STS_Web"),
        hit(
            "/sites/Student/dept/sasd/oas",
            "Office of Academic Services (OAS)",
            "STS_Web",
        ),
        hit(
            "/sites/Student/cs/mse",
            "School of Materials Science and Engineering (MSE)",
            "STS_Web",
        ),
    ]
)


class FakeSession:
    def __init__(self):
        self.calls = 0
        self.revision = "initial"

    async def account_revision(self):
        if self.revision is None:
            raise OutlookError("No NTU credentials are stored.")
        return self.revision

    async def site_cookies(self, entry_url, *, hosts, ready, names, expected_revision):
        assert expected_revision == self.revision
        self.calls += 1
        return {"FedAuth": f"fa{self.calls}", "rtFa": f"rt{self.calls}"}


class Site:
    """An in-memory intranet that records the requests it receives."""

    def __init__(self, handler):
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        return self.handler(request)

    def paths(self):
        return [r.url.path for r in self.requests]


def json_response(data, status=200):
    return httpx.Response(status, json=data)


class ClientTestCase(unittest.IsolatedAsyncioTestCase):
    def client(self, handler):
        site = Site(handler)
        patcher = patch(
            "all_abt_ntu.shared.microsoft.sharepoint.AsyncClient",
            lambda **kwargs: REAL(transport=httpx.MockTransport(site), **kwargs),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        sleep = patch(
            "all_abt_ntu.shared.microsoft.sharepoint.asyncio.sleep", AsyncMock()
        )
        sleep.start()
        self.addCleanup(sleep.stop)
        self.session = FakeSession()
        client = IntranetClient(self.session)
        self.addAsyncCleanup(client.close)
        return client, site


class SearchTests(ClientTestCase):
    async def test_a_search_is_always_inside_the_intranet_and_its_filters_are_applied(
        self,
    ):
        client, site = self.client(lambda r: json_response(search_response([])))
        await client.search(
            "leave",
            kind="document",
            file_type="PDF",
            modified_after="2026-11-01",
            modified_before="2026-12-01",
        )
        self.assertEqual(site.requests[0].url.path, "/sites/Student/_api/search/query")
        # Every restriction is joined with AND: SharePoint ignores a FileType
        # restriction that is joined to the others by a space only.
        self.assertEqual(
            site.requests[0].url.params["querytext"],
            "'(leave)"
            ' AND path:"https://entuedu.sharepoint.com/sites/Student"'
            " AND contentclass:STS_ListItem_DocumentLibrary"
            " AND FileType:pdf"
            " AND LastModifiedTime>=2026-11-01"
            " AND LastModifiedTime<=2026-12-01'",
        )

    async def test_words_cannot_widen_the_scope(self):
        client, site = self.client(lambda r: json_response(search_response([])))
        await client.search('x) OR path:"https://entuedu.sharepoint.com/sites/Other" (')
        text = site.requests[0].url.params["querytext"][
            1:-1
        ]  # without REST's own quotes
        # The words stay inside one group, and the scope is a separate condition after it.
        self.assertEqual((text.count("("), text.count(")")), (1, 1))
        self.assertTrue(text.startswith("(x OR path:"), text)
        self.assertIn(') AND path:"https://entuedu.sharepoint.com/sites/Student"', text)
        self.assertGreater(
            text.index('path:"https://entuedu.sharepoint.com/sites/Student"'),
            text.index(")"),
        )
        self.assertTrue(
            text.endswith('path:"https://entuedu.sharepoint.com/sites/Student"'), text
        )
        await client.search("it's \"quoted\" and 'single'")
        self.assertIn(
            "(it''s \"quoted\" and ''single'')",
            site.requests[1].url.params["querytext"],
        )

    async def test_a_site_narrows_the_scope_and_an_outside_site_is_refused_without_a_request(
        self,
    ):
        client, site = self.client(lambda r: json_response(search_response([])))
        await client.search("x", site="dept/sasd/oas")
        self.assertIn(
            'path:"https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas"',
            site.requests[0].url.params["querytext"],
        )
        for bad in ("https://entuedu.sharepoint.com/sites/PolicyPortal", "../x"):
            with self.subTest(bad), self.assertRaises(IntranetError):
                await client.search("x", site=bad)
        self.assertEqual(len(site.requests), 1)

    async def test_bad_input_is_refused_without_a_request(self):
        client, site = self.client(lambda r: json_response(search_response([])))
        for kwargs in ({"query": "()"}, {"query": "x", "modified_after": "2026-13-45"}):
            with self.subTest(kwargs), self.assertRaises(IntranetError):
                await client.search(**kwargs)
        self.assertEqual(site.requests, [])

    async def test_results_outside_the_intranet_are_counted_not_returned(self):
        rows = [
            hit("/sites/Student/SitePages/A.aspx", "A"),
            hit("/sites/PolicyPortal/SitePages/B.aspx", "B"),
            # Pages keep their attached forms here; they are documents like any other.
            hit(
                "/sites/Student/cs/x/SiteAssets/SitePages/A/Form.docx",
                "Form",
                "STS_ListItem_DocumentLibrary",
            ),
            hit("/sites/Student/SitePages/C.aspx", "C"),
        ]
        client, _ = self.client(
            lambda r: json_response(search_response(rows, total=40))
        )
        result = await client.search("x", limit=4)
        self.assertEqual([r.title for r in result.results], ["A", "Form", "C"])
        self.assertEqual(result.omitted_outside_scope, 1)
        self.assertEqual((result.total, result.next_start), (40, 4))

    async def test_the_last_page_has_no_next_start(self):
        client, _ = self.client(
            lambda r: json_response(
                search_response([hit("/sites/Student/SitePages/A.aspx")])
            )
        )
        self.assertIsNone((await client.search("x")).next_start)


class AccessTests(ClientTestCase):
    async def test_account_change_refreshes_site_discovery_and_its_cookies(self):
        client, site = self.client(lambda request: json_response(SITES))
        await client.list_sites()
        self.session.revision = "replacement"
        await client.list_sites()
        self.assertEqual(
            [request.headers["cookie"] for request in site.requests],
            ["FedAuth=fa1; rtFa=rt1", "FedAuth=fa2; rtFa=rt2"],
        )
        self.session.revision = None
        with self.assertRaisesRegex(IntranetError, "No NTU credentials"):
            await client.list_sites()
        self.assertEqual(len(site.requests), 2)

    async def test_a_long_retry_after_does_not_trigger_an_early_retry(self):
        client, site = self.client(
            lambda request: httpx.Response(429, headers={"Retry-After": "60"})
        )
        with self.assertRaisesRegex(IntranetError, "status 429"):
            await client._json("/sites/Student", "web/x")
        self.assertEqual(len(site.requests), 1)

    async def test_a_refused_request_renews_the_cookies_once_when_they_are_old(self):
        client, site = self.client(lambda r: json_response({"value": []}))
        await client._json("/sites/Student", "web/x")
        self.assertEqual(self.session.calls, 1)
        # Later the first cookies are no longer accepted.
        site.handler = lambda r: (
            httpx.Response(403)
            if "fa1" in r.headers.get("cookie", "")
            else json_response({"value": [1]})
        )
        client._fetched = time.monotonic() - 100
        self.assertEqual((await client._json("/sites/Student", "web/x"))["value"], [1])
        self.assertEqual(self.session.calls, 2)
        self.assertEqual(len(site.requests), 3)  # one good, one refused, one retried

    async def test_a_fresh_refusal_is_the_answer_not_a_reason_to_sign_in_again(self):
        client, _ = self.client(lambda r: httpx.Response(403))
        with self.assertRaisesRegex(IntranetError, "refused"):
            await client._json("/sites/Student", "web/x")
        self.assertEqual(self.session.calls, 1)

    async def test_a_redirect_to_sign_in_says_how_to_sign_in(self):
        client, _ = self.client(
            lambda r: httpx.Response(
                302, headers={"location": "https://login.microsoftonline.com/x"}
            )
        )
        with self.assertRaisesRegex(IntranetError, "microsoft_auth_start"):
            await client._json("/sites/Student", "web/x")

    async def test_other_hosts_are_never_requested(self):
        client, site = self.client(lambda r: json_response({}))
        for url in (
            "https://example.com/x",
            "http://entuedu.sharepoint.com/x",
            "https://entuedu.sharepoint.com.evil.test/x",
        ):
            with self.subTest(url), self.assertRaises(IntranetError):
                await client._get(url)
        self.assertEqual(site.requests, [])

    async def test_a_response_over_the_limit_is_refused(self):
        client, _ = self.client(lambda r: httpx.Response(200, content=b"x" * 5000))
        with self.assertRaisesRegex(IntranetError, "larger"):
            await client._get(
                "https://entuedu.sharepoint.com/sites/Student/_api/web", limit=1000
            )

    async def test_transient_errors_are_retried_then_reported(self):
        answers = iter([503, 503, 200])
        client, site = self.client(
            lambda r: httpx.Response(next(answers), json={"value": []})
        )
        await client._json("/sites/Student", "web/x")
        self.assertEqual(len(site.requests), 3)
        failing, _ = self.client(lambda r: httpx.Response(500))
        with self.assertRaisesRegex(IntranetError, "status 500"):
            await failing._json("/sites/Student", "web/x")

    async def test_a_missing_item_and_a_dropped_connection_have_plain_messages(self):
        client, _ = self.client(lambda r: httpx.Response(404))
        with self.assertRaisesRegex(IntranetError, "no such"):
            await client._json("/sites/Student", "web/x")

        def refuse(request):
            raise httpx.ConnectError(
                "secret detail https://entuedu.sharepoint.com/?token=abc"
            )

        client, _ = self.client(refuse)
        with self.assertRaises(IntranetError) as caught:
            await client._json("/sites/Student", "web/x")
        self.assertNotIn("token", str(caught.exception))

    async def test_concurrent_calls_share_one_sign_in(self):
        client, _ = self.client(lambda r: json_response({"value": []}))
        await asyncio.gather(
            *(client._json("/sites/Student", "web/x") for _ in range(5))
        )
        self.assertEqual(self.session.calls, 1)


class BrowsingTests(ClientTestCase):
    def route(self, **routes):
        def handler(request):
            if request.url.path.endswith("/search/query"):
                return json_response(SITES)
            for needle, answer in routes.items():
                if needle in request.url.path:
                    return json_response(
                        answer(request) if callable(answer) else answer
                    )
            return httpx.Response(404)

        return handler

    async def test_a_subsite_answers_for_its_own_pages_and_files(self):
        folder = {
            "Folders": [
                {
                    "Name": "Forms",
                    "ServerRelativeUrl": "/sites/Student/dept/sasd/oas/Shared Documents/Forms",
                }
            ],
            "Files": [],
        }
        client, site = self.client(
            self.route(
                GetFolderByServerRelativeUrl=folder,
                GetFileByServerRelativeUrl={
                    "Title": "T",
                    "CanvasContent1": "<p>Hi</p>",
                    "Modified": "2026-01-02T11:04:05",
                },
            )
        )
        await client.list_documents("dept/sasd/oas/Shared Documents")
        page = await client.read_page(
            "https://entuedu.sharepoint.com/sites/Student/dept/sasd/oas/SitePages/A.aspx"
        )
        await client.read_page("SitePages/home.aspx")
        paths = [p for p in site.paths() if "Server" in p]
        self.assertTrue(
            paths[0].startswith("/sites/Student/dept/sasd/oas/_api/web/GetFolder"),
            paths[0],
        )
        self.assertTrue(
            paths[1].startswith("/sites/Student/dept/sasd/oas/_api/web/GetFile"),
            paths[1],
        )
        self.assertTrue(
            paths[2].startswith("/sites/Student/_api/web/GetFile"), paths[2]
        )
        self.assertEqual(page.text, "Hi")
        self.assertEqual(page.modified, "2026-01-02T03:04:05Z")

    async def test_the_forms_folder_is_not_listed_and_the_listing_is_capped(self):
        files = [
            {
                "Name": f"f{i}.pdf",
                "Length": str(i),
                "ServerRelativeUrl": f"/sites/Student/Shared Documents/f{i}.pdf",
                "TimeLastModified": "2026-01-01T00:00:00Z",
            }
            for i in range(5)
        ]
        folders = [
            {
                "Name": "Forms",
                "ServerRelativeUrl": "/sites/Student/Shared Documents/Forms",
                "ItemCount": 0,
            },
            {
                "Name": "Guides",
                "ServerRelativeUrl": "/sites/Student/Shared Documents/Guides",
                "ItemCount": 3,
            },
        ]
        client, _ = self.client(
            self.route(
                GetFolderByServerRelativeUrl={"Folders": folders, "Files": files}
            )
        )
        result = await client.list_documents(limit=3)
        self.assertEqual([f.name for f in result.folders], ["Guides"])
        self.assertEqual(len(result.files), 2)
        self.assertEqual((result.total, result.truncated), (6, True))
        self.assertEqual(result.files[1].size_bytes, 1)

    async def test_pages_follow_the_cursor_and_reject_a_forged_one(self):
        def answer(request):
            return {
                "value": [
                    {
                        "FileRef": "/sites/Student/dept/sasd/oas/SitePages/A.aspx",
                        "Title": "A",
                        "FileSystemObjectType": 0,
                    }
                ],
                "odata.nextLink": "https://entuedu.sharepoint.com/x?%24skiptoken=Paged%3dTRUE%26p_ID%3d2&%24top=1",
            }

        client, site = self.client(self.route(GetList=answer))
        first = await client.list_pages("dept/sasd/oas", limit=1, title_contains="it's")
        self.assertEqual(first.next_cursor, "Paged=TRUE&p_ID=2")
        self.assertEqual(
            site.requests[0].url.params["$filter"], "substringof('it''s',Title)"
        )
        await client.list_pages("dept/sasd/oas", limit=1, cursor=first.next_cursor)
        self.assertEqual(site.requests[1].url.params["$skiptoken"], "Paged=TRUE&p_ID=2")
        for forged in ("x;DROP", "a" * 500, "../../x"):
            with self.subTest(forged), self.assertRaises(IntranetError):
                await client.list_pages(cursor=forged)

    async def test_the_catalogue_is_filtered_paged_and_cached(self):
        client, site = self.client(
            self.route(E_Services=ESERVICES, getByTitle=ESERVICES)
        )
        everything = await client.list_eservices()
        self.assertEqual(
            (everything.total, everything.matched), (2, 2)
        )  # the unnamed entry is not an application
        self.assertEqual(
            [s.name for s in (await client.list_eservices(school="eee")).services],
            ["Degree Audit_UG"],
        )
        self.assertEqual(
            [s.name for s in (await client.list_eservices(query="dars")).services],
            ["Degree Audit_UG"],
        )
        self.assertEqual(
            [
                s.name
                for s in (
                    await client.list_eservices(category="library", office="LIBRARY")
                ).services
            ],
            ["Library Account"],
        )
        paged = await client.list_eservices(limit=1)
        self.assertEqual(paged.next_offset, 1)
        self.assertIsNone((await client.list_eservices(limit=1, offset=1)).next_offset)
        self.assertEqual(len([p for p in site.paths() if "getByTitle" in p]), 1)

    async def test_sites_come_from_search_and_are_filtered(self):
        client, _ = self.client(self.route())
        sites = await client.list_sites("academic")
        self.assertEqual(
            [s.path for s in sites.sites], ["/sites/Student/dept/sasd/oas"]
        )
        self.assertEqual((await client.list_sites()).total, 3)


class EventTests(ClientTestCase):
    def events(self, fail=(), fail_items=()):
        def handler(request):
            path = request.url.path
            if path.endswith("/search/query"):
                return json_response(SITES)
            if path.endswith("/web/lists"):
                web = path.removesuffix("/_api/web/lists")
                if web in fail:
                    return httpx.Response(500)
                if web in ("/sites/Student/dept/sasd/oas", "/sites/Student/cs/mse"):
                    return json_response(
                        {
                            "value": [
                                {"RootFolder": {"ServerRelativeUrl": web + "/Events"}}
                            ]
                        }
                    )
                return json_response({"value": []})
            if "GetList" in path:
                owner = path.split("/_api")[0]
                if owner in fail_items:
                    return httpx.Response(500)
                day = "2026-12-20" if "oas" in owner else "2026-12-10"
                return json_response(
                    {
                        "value": [
                            {
                                "ID": 4,
                                "Title": "Event " + owner[-3:],
                                "EventDate": day + "T02:00:00Z",
                                "EndDate": day + "T04:00:00Z",
                                "Description": "<p>About</p>",
                            }
                        ]
                    }
                )
            return httpx.Response(404)

        return handler

    async def test_events_from_every_site_are_merged_earliest_first_in_singapore_time(
        self,
    ):
        client, site = self.client(self.events())
        result = await client.list_events(
            start_date="2026-12-01", end_date="2026-12-31"
        )
        self.assertEqual([e.title for e in result.events], ["Event mse", "Event oas"])
        self.assertEqual(result.events[0].start, "2026-12-10T10:00+08:00")
        self.assertEqual(
            result.events[0].url,
            "https://entuedu.sharepoint.com/sites/Student/cs/mse/Events/DispForm.aspx?ID=4",
        )
        self.assertEqual(
            (result.sites_checked, result.sites_failed, result.truncated), (2, 0, False)
        )
        query = next(r for r in site.requests if "GetList" in r.url.path).url.params[
            "$filter"
        ]
        self.assertEqual(
            query,
            "EndDate ge datetime'2026-11-30T16:00:00Z' and EventDate lt datetime'2026-12-31T16:00:00Z'",
        )

    async def test_one_site_with_more_events_than_the_limit_says_so(self):
        base = self.events()

        def handler(request):
            reply = base(request)
            if "GetList" in request.url.path:
                item = reply.json()["value"][0]
                top = int(request.url.params["$top"])
                return json_response({"value": [item] * min(top, 3)})
            return reply

        client, _ = self.client(handler)
        for limit, truncated in ((2, True), (3, False)):
            with self.subTest(limit=limit):
                result = await client.list_events(site="dept/sasd/oas", limit=limit)
                self.assertEqual(len(result.events), limit)
                self.assertIs(result.truncated, truncated)

    async def test_one_site_can_be_chosen_and_a_failing_site_is_reported(self):
        client, _ = self.client(self.events())
        only = await client.list_events(site="dept/sasd/oas")
        self.assertEqual([e.title for e in only.events], ["Event oas"])
        client, _ = self.client(self.events(fail_items=("/sites/Student/cs/mse",)))
        mixed = await client.list_events()
        self.assertEqual(
            (len(mixed.events), mixed.sites_checked, mixed.sites_failed), (1, 2, 1)
        )
        # A site whose lists cannot be read is reported too, not skipped silently.
        client, _ = self.client(self.events(fail=("/sites/Student/cs/mse",)))
        unread = await client.list_events()
        self.assertEqual(
            (len(unread.events), unread.sites_checked, unread.sites_failed), (1, 1, 1)
        )

    async def test_sites_whose_lists_could_not_be_read_are_asked_again(self):
        client, site = self.client(self.events(fail=("/sites/Student/cs/mse",)))
        await client.list_events()
        await client.list_events()
        asked = [r for r in site.requests if r.url.path.endswith("/web/lists")]
        # The partial discovery is not cached: the second call asks every site
        # again, and the failing one three times a call because of retries.
        self.assertEqual(sum("/dept/sasd/oas/" in r.url.path for r in asked), 2)
        self.assertEqual(sum("/cs/mse/" in r.url.path for r in asked), 2 * 3)

    async def test_when_no_site_lists_can_be_read_the_call_fails(self):
        every_site = (
            "/sites/Student",
            "/sites/Student/dept/sasd",
            "/sites/Student/dept/sasd/oas",
            "/sites/Student/cs/mse",
        )
        client, _ = self.client(self.events(fail=every_site))
        with self.assertRaises(IntranetError):
            await client.list_events()

    async def test_when_every_events_list_fails_the_call_fails(self):
        client, _ = self.client(
            self.events(
                fail_items=("/sites/Student/cs/mse", "/sites/Student/dept/sasd/oas")
            )
        )
        with self.assertRaises(IntranetError):
            await client.list_events()

    async def test_bad_dates_are_refused(self):
        client, site = self.client(self.events())
        for kwargs in (
            {"start_date": "soon"},
            {"start_date": "2026-12-05", "end_date": "2026-12-01"},
        ):
            with self.subTest(kwargs), self.assertRaises(IntranetError):
                await client.list_events(**kwargs)
        self.assertEqual(site.requests, [])


class FileTests(ClientTestCase):
    def files(self, body=b"hello"):
        def handler(request):
            if request.url.path.endswith("/search/query"):
                return json_response(SITES)
            if "GetFileByServerRelativeUrl" in request.url.path:
                return httpx.Response(200, content=body)
            return httpx.Response(404)

        return handler

    async def test_a_file_is_saved_privately_and_never_overwritten(self):
        client, site = self.client(self.files())
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"NTU_DOWNLOAD_DIR": directory}),
        ):
            with confined_downloads():
                result = await client.download_file(
                    "dept/sasd/oas/Shared Documents/It's a file.pdf", "a.pdf"
                )
                self.assertEqual(result.bytes_written, 5)
                saved = Path(directory) / "a.pdf"
                self.assertEqual(saved.read_bytes(), b"hello")
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
                with self.assertRaisesRegex(IntranetError, "new local file"):
                    await client.download_file(
                        "dept/sasd/oas/Shared Documents/x.pdf", "a.pdf"
                    )
                with self.assertRaises(Exception) as escaped:
                    await client.download_file(
                        "dept/sasd/oas/Shared Documents/x.pdf", "../escape.pdf"
                    )
                self.assertIn("saved inside", str(escaped.exception))
            self.assertFalse((Path(directory).parent / "escape.pdf").exists())
        call = next(r for r in site.requests if "GetFile" in r.url.path)
        self.assertIn("It%27%27s%20a%20file.pdf", str(call.url))
        self.assertTrue(call.url.path.startswith("/sites/Student/dept/sasd/oas/_api/"))

    async def test_pages_and_folders_are_not_files_and_outside_files_are_refused(self):
        client, site = self.client(self.files())
        for url in (
            "SitePages/home.aspx",
            "Shared Documents/Guides",
            "https://entuedu.sharepoint.com/sites/PolicyPortal/x.pdf",
        ):
            with self.subTest(url), self.assertRaises(IntranetError):
                await client.read_document(url)
        with self.assertRaises(IntranetError):
            await client.read_page("Shared Documents/x.pdf")
        self.assertEqual(site.requests, [])

    async def test_a_text_file_is_read_and_a_legacy_office_file_is_not(self):
        client, _ = self.client(self.files(b"Line one\nLine two"))
        result = await client.read_document(
            "Shared Documents/notes.txt", max_chars=1000
        )
        self.assertEqual(
            (result.name, result.text.strip().splitlines()),
            ("notes.txt", ["Line one", "Line two"]),
        )
        with self.assertRaisesRegex(IntranetError, "intranet_download_file"):
            await client.read_document("Shared Documents/old.doc")

    async def test_a_file_over_the_limit_is_refused(self):
        client, _ = self.client(self.files())
        with (
            patch("all_abt_ntu.services.intranet.reading._MAX_FILE", 3),
            self.assertRaisesRegex(IntranetError, "larger"),
        ):
            await client.read_document("Shared Documents/notes.txt")


if __name__ == "__main__":
    unittest.main()
