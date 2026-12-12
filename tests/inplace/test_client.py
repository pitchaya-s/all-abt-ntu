import asyncio
import json
import os
import stat
import tempfile
import time
import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import httpx

from all_abt_ntu.services.inplace.client import InPlaceClient
from all_abt_ntu.services.inplace.models import InPlaceError
from all_abt_ntu.services.outlook.browser.session import OutlookError
from all_abt_ntu.shared.local_files import confined_downloads

from .fixtures import (
    CALENDAR,
    COUNTS,
    DETAIL,
    KEYWORDS,
    OPPORTUNITIES,
    REGION,
    REQUIREMENTS,
    TODOS,
    TUESDAY,
    TYPE,
    document,
    documents,
    guid,
    token,
)

REAL = httpx.AsyncClient
STUDENT = "inplace-sg-stuapi1.inplacesoftware.com"
ALLOCATIONS = "inplace-sg-allapi1.inplacesoftware.com"
OPPORTUNITY = "inplace-sg-opportunities-prod-app.inplacesoftware.com"
TEMPLATES = "inplace.ntu.edu.sg"


class FakeSession:
    def __init__(self, lifetime=3600):
        self.calls = 0
        self.lifetime = lifetime
        self.revision = "initial"

    async def account_revision(self):
        if self.revision is None:
            raise OutlookError("No NTU credentials are stored.")
        return self.revision

    async def site_bearer(
        self, entry_url, *, hosts, api_hosts, choice, expected_revision
    ):
        assert expected_revision == self.revision
        self.calls += 1
        self.arguments = (entry_url, set(hosts), set(api_hosts), choice)
        return token(f"t{self.calls}", self.lifetime)


class Portal:
    """An in-memory InPlace that answers by host and path and records each request."""

    def __init__(self, routes):
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        answer = self.routes.get((request.url.host, request.url.path))
        if answer is None:
            return httpx.Response(404)
        if callable(answer):
            return answer(request)
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer)

    def paths(self):
        return [r.url.path for r in self.requests]


def at(host, path):
    prefix = {STUDENT: "/api/v1/", OPPORTUNITY: "/api/", TEMPLATES: "/inplace/api/v1/"}
    return (host, prefix.get(host, "/") + path)


class ClientTestCase(unittest.IsolatedAsyncioTestCase):
    def client(self, routes, *, lifetime=3600):
        portal = Portal(routes)
        patcher = patch(
            "all_abt_ntu.services.inplace.transport.httpx.AsyncClient",
            lambda **kwargs: REAL(transport=httpx.MockTransport(portal), **kwargs),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        sleep = patch(
            "all_abt_ntu.services.inplace.transport.asyncio.sleep", AsyncMock()
        )
        sleep.start()
        self.addCleanup(sleep.stop)
        self.session = FakeSession(lifetime)
        client = InPlaceClient(self.session)
        self.addAsyncCleanup(client.close)
        return client, portal


LIST = at(OPPORTUNITY, "candidate/dashboard/recommended")
COUNTS_AT = at(OPPORTUNITY, "candidate/dashboard/recommended/counts")
DETAIL_AT = at(OPPORTUNITY, f"candidate/opportunities/{guid(1)}/detail")
SHARED = at(STUDENT, "documents/shared")


class AccessTests(ClientTestCase):
    async def test_replacing_or_deleting_credentials_invalidates_cached_results(self):
        client, portal = self.client({COUNTS_AT: COUNTS})
        await client._counts()
        await client._counts()
        self.assertEqual(len(portal.requests), 1)

        self.session.revision = "replacement"
        await client._counts()
        self.assertEqual(self.session.calls, 2)
        self.assertTrue(portal.requests[-1].headers["authorization"].endswith(".t2"))

        self.session.revision = None
        with self.assertRaisesRegex(InPlaceError, "No NTU credentials"):
            await client._counts()
        self.assertEqual(len(portal.requests), 2)

    async def test_an_inflight_read_cannot_repopulate_the_cache_for_a_new_account(self):
        entered = asyncio.Event()
        release = asyncio.Event()

        async def handler(request):
            if request.headers["authorization"].endswith(".t1"):
                entered.set()
                await release.wait()
            return httpx.Response(200, json=COUNTS)

        client, portal = self.client({COUNTS_AT: handler})
        old = asyncio.create_task(client._counts())
        try:
            await asyncio.wait_for(entered.wait(), 5)
            self.session.revision = "replacement"
            fresh = await client._counts()
        finally:
            release.set()
        with self.assertRaisesRegex(InPlaceError, "account changed"):
            await old
        self.assertEqual(await client._counts(), fresh)
        self.assertEqual(len(portal.requests), 2)

    async def test_the_token_comes_from_the_shared_browser_and_is_sent_as_a_bearer(
        self,
    ):
        client, portal = self.client({COUNTS_AT: COUNTS})
        await client._counts()
        entry, hosts, api_hosts, choice = self.session.arguments
        self.assertEqual(entry, "https://inplace.ntu.edu.sg/")
        self.assertEqual(
            hosts, {"inplace.ntu.edu.sg", "sg-ntu-prod-student.inplacesoftware.com"}
        )
        self.assertEqual(api_hosts, {STUDENT, ALLOCATIONS, OPPORTUNITY, TEMPLATES})
        self.assertEqual(
            tuple(choice), ("auth-sg.inplacesoftware.com", "Staff and Students")
        )
        self.assertTrue(
            portal.requests[0].headers["authorization"].startswith("Bearer header.")
        )

    async def test_a_refused_token_is_renewed_once_when_it_is_old(self):
        answers = iter([httpx.Response(401), httpx.Response(200, json=COUNTS)])
        client, portal = self.client({COUNTS_AT: lambda r: next(answers)})
        # No refusal counts as fresh, so the token is treated as an old one.
        with patch("all_abt_ntu.services.inplace.transport._FRESH", 0.0):
            await client._counts()
        self.assertEqual(self.session.calls, 2)
        self.assertTrue(portal.requests[1].headers["authorization"].endswith(".t2"))

    async def test_a_fresh_refusal_asks_for_a_sign_in_instead_of_looping(self):
        client, _ = self.client({COUNTS_AT: httpx.Response(401)})
        with self.assertRaisesRegex(InPlaceError, "needs a Microsoft sign-in"):
            await client._counts()
        self.assertEqual(self.session.calls, 1)

    async def test_a_token_near_its_expiry_is_renewed_before_use(self):
        client, _ = self.client({COUNTS_AT: COUNTS}, lifetime=60)
        await client._json("https://" + COUNTS_AT[0] + COUNTS_AT[1])
        await client._json("https://" + COUNTS_AT[0] + COUNTS_AT[1])
        # A token that expires within two minutes is only trusted briefly.
        self.assertEqual(self.session.calls, 1)
        with patch(
            "all_abt_ntu.services.inplace.transport.time.monotonic",
            return_value=time.monotonic() + 31,
        ):
            await client._json("https://" + COUNTS_AT[0] + COUNTS_AT[1])
        self.assertEqual(self.session.calls, 2)

    async def test_a_sign_in_failure_is_reported_as_inplace(self):
        client, portal = self.client({})
        client._session.site_bearer = AsyncMock(
            side_effect=OutlookError("Outlook requires sign-in.")
        )
        with self.assertRaisesRegex(InPlaceError, "requires sign-in"):
            await client.get_requirements()
        self.assertEqual(portal.requests, [])

    async def test_other_hosts_are_never_requested(self):
        client, portal = self.client({})
        for url in (
            "https://example.com/api/",
            "http://inplace-sg-stuapi1.inplacesoftware.com/api/v1/student",
        ):
            with self.assertRaisesRegex(InPlaceError, "Only InPlace"):
                await client._json(url)
        self.assertEqual((portal.requests, self.session.calls), ([], 0))

    async def test_refusals_missing_items_and_failures_have_plain_messages(self):
        client, portal = self.client(
            {
                at(STUDENT, "a"): httpx.Response(403),
                at(STUDENT, "b"): httpx.Response(500),
                at(STUDENT, "c"): httpx.Response(302),
                at(STUDENT, "big"): httpx.Response(200, content=b"x" * 9_000_000),
            }
        )
        base = "https://" + STUDENT + "/api/v1/"
        with self.assertRaisesRegex(InPlaceError, "refused this request"):
            await client._json(base + "a")
        with self.assertRaisesRegex(InPlaceError, "no such item"):
            await client._json(base + "missing")
        with self.assertRaisesRegex(InPlaceError, "status 500"):
            await client._json(base + "b")
        self.assertEqual(portal.paths().count("/api/v1/b"), 3)  # retried twice
        with self.assertRaisesRegex(InPlaceError, "status 302"):
            await client._json(base + "c")
        with self.assertRaisesRegex(InPlaceError, "larger than"):
            await client._json(base + "big")

    async def test_a_dropped_connection_has_a_plain_message(self):
        def drop(request):
            raise httpx.ConnectError("boom")

        client, _ = self.client({at(STUDENT, "requirements/placement-summary"): drop})
        with self.assertRaisesRegex(InPlaceError, "could not be reached"):
            await client.get_requirements()


class OpportunityTests(ClientTestCase):
    async def test_filters_go_to_inplace_and_the_rest_are_applied_here(self):
        client, portal = self.client({LIST: OPPORTUNITIES})
        result = await client.list_opportunities(
            query=" Jurong ",
            type_id=TYPE.upper(),
            tag_ids=[REGION, TUESDAY, TUESDAY],
            shortlisted_only=True,
            include_past_applications=True,
        )
        params = portal.requests[0].url.params
        self.assertEqual(params["keyword"], "Jurong")
        self.assertEqual(params["opportunityTypeId"], TYPE)
        self.assertEqual(params.get_list("keywordIds"), sorted([REGION, TUESDAY]))
        self.assertEqual(params["showShortlistedOnly"], "true")
        self.assertEqual(params["includePastApplications"], "true")
        self.assertEqual(result.total, 4)

    async def test_items_are_summarised_in_singapore_time(self):
        client, _ = self.client({LIST: OPPORTUNITIES})
        first, *_, fourth = (await client.list_opportunities()).opportunities
        self.assertEqual(first.opportunity_id, guid(1))
        self.assertEqual(first.application_status, "Viewed")
        self.assertEqual(first.starts, "2027-02-09T00:00:00+08:00")
        self.assertEqual(first.durations, ["40 hours"])
        self.assertTrue(first.new)
        self.assertEqual(
            first.url,
            f"https://sg-ntu-prod-student.inplacesoftware.com/opportunity/{guid(1)}",
        )
        self.assertIsNone(fourth.agency)  # InPlace hides this agency's name
        self.assertEqual(fourth.salary, "SGD 1000–1500 per Month")
        self.assertEqual(fourth.durations, ["1 day"])

    async def test_new_window_and_start_filters_and_paging(self):
        client, portal = self.client({LIST: OPPORTUNITIES})
        ids = lambda result: [o.opportunity_id for o in result.opportunities]  # noqa: E731
        self.assertEqual(ids(await client.list_opportunities(new_only=True)), [guid(1)])
        self.assertEqual(
            ids(await client.list_opportunities(applications="not_yet_open")),
            [guid(2)],
        )
        self.assertEqual(
            ids(await client.list_opportunities(applications="closed")), [guid(3)]
        )
        self.assertEqual(
            ids(await client.list_opportunities(applications="open")),
            [guid(1), guid(4)],
        )
        self.assertEqual(
            ids(await client.list_opportunities(starts_before="2026-12-31")),
            [guid(2)],
        )
        self.assertEqual(
            len(
                (
                    await client.list_opportunities(starts_after="2027-01-01")
                ).opportunities
            ),
            3,
        )
        page = await client.list_opportunities(limit=3)
        self.assertEqual((page.total, page.next_offset), (4, 3))
        last = await client.list_opportunities(limit=3, offset=3)
        self.assertEqual((ids(last), last.next_offset), ([guid(4)], None))
        # One request served every listing with the same InPlace filters.
        self.assertEqual(len(portal.requests), 1)

    async def test_bad_ids_and_dates_are_refused_without_a_request(self):
        client, portal = self.client({LIST: OPPORTUNITIES})
        with self.assertRaisesRegex(InPlaceError, "inplace_list_filters"):
            await client.list_opportunities(type_id="../student")
        with self.assertRaisesRegex(InPlaceError, "inplace_list_filters"):
            await client.list_opportunities(tag_ids=["x"])
        with self.assertRaisesRegex(InPlaceError, "real dates"):
            await client.list_opportunities(starts_after="2026-02-30")
        with self.assertRaisesRegex(InPlaceError, "inplace_list_opportunities"):
            await client.get_opportunity("../../admin")
        self.assertEqual(portal.requests, [])

    async def test_apply_flags_stay_false_outside_the_application_window(self):
        starts = "2099-01-01T09:00:00"
        ends = "2099-01-02T23:59:00"
        client, portal = self.client(
            {
                LIST: [
                    {
                        **OPPORTUNITIES[0],
                        "candidateCanApply": True,
                        "applicationStartDate": starts,
                        "applicationEndDate": ends,
                    },
                    {**OPPORTUNITIES[2], "candidateCanApply": True},
                ],
                DETAIL_AT: {
                    **DETAIL,
                    "canApply": True,
                    "applicationsNotYetOpen": False,
                    "applicationStartDate": starts,
                    "applicationEndDate": ends,
                },
            }
        )
        unfiltered = await client.list_opportunities()
        filtered = await client.list_opportunities(applications="not_yet_open")
        detail = await client.get_opportunity(guid(1))
        self.assertEqual(
            [item.can_apply for item in unfiltered.opportunities], [False, False]
        )
        self.assertEqual(filtered.opportunities, unfiltered.opportunities[:1])
        self.assertTrue(detail.applications_not_yet_open)
        self.assertFalse(detail.can_apply)
        self.assertEqual(len(portal.requests), 2)

    async def test_an_opportunity_is_read_in_full(self):
        client, portal = self.client({DETAIL_AT: DETAIL})
        found = await client.get_opportunity(guid(1).upper())
        self.assertEqual(portal.requests[0].url.path, DETAIL_AT[1])
        self.assertEqual(
            found.description,
            "Requirements:\n\nAttire: T-shirt.\nService Schedule: Every Tuesday",
        )
        self.assertEqual(found.tags, ["Day: Tuesday", "Region: Central"])
        self.assertEqual(found.experiences, ["CL0000"])
        self.assertEqual(found.durations, ["40 hours"])
        self.assertEqual(found.application_status, "Applied")
        self.assertEqual(found.application_instructions, "Bring water.\nArrive early.")
        self.assertTrue(found.applications_not_yet_open)
        self.assertIsNone(found.salary)  # not shown to candidates
        self.assertEqual(len(found.contacts), 1)  # the empty contact is dropped
        self.assertEqual(
            found.attachments[0].file_id, f"attachment:{guid(1)}:{guid(50)}"
        )

    async def test_filters_list_types_tags_and_accepted_values(self):
        client, _ = self.client(
            {
                COUNTS_AT: COUNTS,
                at(OPPORTUNITY, "candidate/opportunities/keywords"): KEYWORDS,
            }
        )
        filters = await client.list_filters()
        self.assertEqual(filters.opportunity_types[0].type_id, TYPE)
        self.assertEqual(
            [tag.name for tag in filters.tags], ["Day: Tuesday", "Region: Central"]
        )
        self.assertEqual(
            filters.application_windows, ["open", "not_yet_open", "closed"]
        )
        self.assertIn("Applied", filters.application_statuses)
        self.assertIn("to_be_finalised", filters.placement_statuses)


SHORTLIST_AT = at(OPPORTUNITY, f"candidate/opportunity/{guid(1)}/shortlist")


class ShortlistTests(ClientTestCase):
    async def test_the_state_is_set_and_stale_listings_are_forgotten(self):
        listed = iter([OPPORTUNITIES, [{**OPPORTUNITIES[0], "isShortlisted": True}]])
        client, portal = self.client(
            {
                LIST: lambda r: httpx.Response(200, json=next(listed)),
                COUNTS_AT: COUNTS,
                SHORTLIST_AT: {"isSuccess": True, "errors": []},
            }
        )
        await client.list_opportunities()
        await client._counts()
        done = await client.shortlist_opportunity(guid(1).upper())
        sent = portal.requests[-1]
        self.assertEqual((sent.method, sent.url.path), ("POST", SHORTLIST_AT[1]))
        self.assertEqual(
            json.loads(sent.content), {"opportunityId": guid(1), "shortListed": True}
        )
        self.assertTrue(sent.headers["authorization"].startswith("Bearer "))
        self.assertEqual((done.opportunity_id, done.shortlisted), (guid(1), True))
        # The next listing asks InPlace again instead of showing the old state.
        self.assertTrue(
            (await client.list_opportunities()).opportunities[0].shortlisted
        )
        await client._counts()
        self.assertEqual(portal.paths().count(COUNTS_AT[1]), 2)
        await client.shortlist_opportunity(guid(1), shortlisted=False)
        self.assertFalse(json.loads(portal.requests[-1].content)["shortListed"])

    async def test_a_refusal_is_reported_with_inplaces_reason(self):
        answers = iter(
            [
                {
                    "isSuccess": False,
                    "errors": ["Shortlisting is closed.", {"message": "Try later."}],
                },
                {"isSuccess": False},
                httpx.Response(204),
            ]
        )

        def answer(request):
            found = next(answers)
            return (
                found
                if isinstance(found, httpx.Response)
                else httpx.Response(200, json=found)
            )

        client, _ = self.client({SHORTLIST_AT: answer})
        with self.assertRaisesRegex(
            InPlaceError,
            "did not change the shortlist: Shortlisting is closed.; Try later.",
        ):
            await client.shortlist_opportunity(guid(1))
        for _ in range(2):
            with self.assertRaisesRegex(
                InPlaceError, "did not change the shortlist[.]$"
            ):
                await client.shortlist_opportunity(guid(1))

    async def test_a_bad_id_is_refused_without_a_request(self):
        client, portal = self.client({})
        with self.assertRaisesRegex(InPlaceError, "inplace_list_opportunities"):
            await client.shortlist_opportunity("../../admin")
        self.assertEqual((portal.requests, self.session.calls), ([], 0))


class AccountTests(ClientTestCase):
    async def test_the_overview_merges_to_dos_and_counts(self):
        client, _ = self.client(
            {
                at(STUDENT, "dashboard/me/todos"): TODOS,
                at(ALLOCATIONS, "student/dashboard/todos"): TODOS,
                at(STUDENT, "notifications"): [
                    {
                        "title": "Note",
                        "description": "Read <b>this</b>",
                        "notificationType": 2,
                    }
                ],
                at(ALLOCATIONS, "student/dashboard/confirmed/counts"): {
                    "totalCount": 1,
                    "newCount": 1,
                },
                at(OPPORTUNITY, "candidate/dashboard/confirmed/counts"): {
                    "totalCount": 0,
                    "newCount": 0,
                },
                COUNTS_AT: COUNTS,
            }
        )
        overview = await client.get_overview()
        self.assertEqual(len(overview.to_dos), 1)  # the same item from both sources
        todo = overview.to_dos[0]
        self.assertEqual(
            todo.description, "Information required for Example Request : details"
        )
        self.assertIsNone(todo.due)  # InPlace's year-1 placeholder
        self.assertEqual(overview.notifications[0].text, "Read this")
        self.assertEqual(overview.notifications[0].kind, "2")
        self.assertEqual(overview.confirmed_placements.total, 1)
        self.assertEqual(
            (overview.opportunities.total, overview.opportunities.new), (4, 1)
        )
        self.assertEqual(self.session.calls, 1)  # concurrent calls share one sign-in

    async def test_requirements_and_placements(self):
        placements = at(ALLOCATIONS, "student/placements/confirmed")
        applications = at(OPPORTUNITY, "candidate/opportunity/applications/confirmed")
        client, portal = self.client(
            {
                at(STUDENT, "requirements/placement-summary"): REQUIREMENTS,
                placements: [
                    {
                        "title": "Example Internship",
                        "status": "Confirmed",
                        "startDate": "2027-05-01T00:00:00",
                        "supervisors": [{"name": "Example Supervisor"}],
                        "isNew": True,
                    }
                ],
                applications: [],
            }
        )
        needed = await client.get_requirements()
        self.assertEqual(
            (needed.unit, needed.required, needed.remaining), ("hour", 136.0, 136.0)
        )
        rule = needed.groups[0].rules[0]
        self.assertEqual(
            (rule.duration, rule.experiences, rule.unit),
            ("40 - 60 Hours", ["10000", "10001"], "hour"),
        )
        everything = await client.list_placements()
        self.assertNotIn("experienceStatus", portal.requests[1].url.params)
        self.assertEqual(everything.placements[0].supervisors, ["Example Supervisor"])
        self.assertEqual(everything.placements[0].starts, "2027-05-01T00:00:00+08:00")
        await client.list_placements("to_be_finalised")
        self.assertEqual(portal.requests[-1].url.params["experienceStatus"], "3")
        with self.assertRaisesRegex(InPlaceError, "placement status"):
            await client.list_placements("finished")

    async def test_the_calendar_asks_for_every_kind_and_keeps_the_feed_secret_out(self):
        client, portal = self.client({at(STUDENT, "calendars"): CALENDAR})
        calendar = await client.list_calendar("2027-01-01", "2027-01-31")
        params = portal.requests[0].url.params
        self.assertEqual(params.get_list("selectedEventTypes"), ["0", "1", "2"])
        self.assertEqual(
            params.get_list("selectedShiftTypes"), [str(n) for n in range(1, 8)]
        )
        self.assertEqual(
            (params["start"], params["end"]),
            ("2027-01-01T00:00:00", "2027-01-31T23:59:59"),
        )
        self.assertEqual(
            [e.title for e in calendar.events], ["Placement day", "Later visit"]
        )
        self.assertEqual(calendar.events[0].kind, "placement")
        self.assertEqual(calendar.events[0].placement_group, "Example Group")
        self.assertEqual(calendar.events[1].host, "Example Office")
        self.assertNotIn("calendar-subscription-secret", calendar.model_dump_json())

    async def test_calendar_ranges_are_checked(self):
        client, portal = self.client({at(STUDENT, "calendars"): CALENDAR})
        default = await client.list_calendar()
        span = date.fromisoformat(default.end) - date.fromisoformat(default.start)
        self.assertEqual(span, timedelta(days=90))
        for start, end in (("2027-02-01", "2027-01-01"), ("2027-01-01", "2028-06-01")):
            with self.assertRaisesRegex(InPlaceError, "end date"):
                await client.list_calendar(start, end)
        with self.assertRaisesRegex(InPlaceError, "real dates"):
            await client.list_calendar("2027-13-01")
        self.assertEqual(len(portal.requests), 1)


class FileTests(ClientTestCase):
    def documents_route(self, current, archived=None):
        def answer(request):
            if request.url.params["documentStatus"] == "2":
                return httpx.Response(200, json=archived or documents())
            return httpx.Response(200, json=current)

        return answer

    async def test_documents_are_listed_with_file_ids_and_pages_are_followed(self):
        many = [document(template=n, title=f"Letter {n}") for n in range(50)]
        pages = iter(
            [documents(*many, total=51), documents(document(document_id=7), total=51)]
        )
        client, portal = self.client(
            {SHARED: lambda r: httpx.Response(200, json=next(pages))}
        )
        listed = await client.list_documents()
        self.assertEqual(listed.total, 51)
        self.assertEqual(listed.documents[0].file_id, "template:0")
        self.assertEqual(listed.documents[-1].file_id, "document:7")
        self.assertEqual(listed.documents[0].last_viewed, "2026-12-10T19:39:30+08:00")
        self.assertEqual([r.url.params["page"] for r in portal.requests], ["1", "2"])

    async def test_only_listed_files_are_fetched(self):
        client, portal = self.client(
            {SHARED: self.documents_route(documents(document(template=22)))}
        )
        for file_id in ("template:23", "document:9"):
            with self.assertRaisesRegex(InPlaceError, "not among"):
                await client.read_file(file_id)
        with self.assertRaisesRegex(InPlaceError, "file_id from"):
            await client.read_file("template:../22")
        self.assertEqual(set(portal.paths()), {SHARED[1]})

    async def test_a_letter_inplace_cannot_fill_in_is_reported(self):
        client, portal = self.client(
            {
                SHARED: self.documents_route(documents(document(template=22))),
                at(
                    TEMPLATES, "attachments/student/processanddownloaddoc/22"
                ): httpx.Response(204),
            }
        )
        with self.assertRaisesRegex(InPlaceError, "returned no file"):
            await client.read_file("template:22")
        self.assertEqual(portal.requests[-1].url.host, TEMPLATES)

    async def test_an_uploaded_document_is_read_by_the_name_inplace_gives_it(self):
        client, portal = self.client(
            {
                SHARED: self.documents_route(
                    documents(), documents(document(document_id=7, fileName="old.doc"))
                ),
                at(STUDENT, "documents/download/7"): httpx.Response(
                    200,
                    content=b"Line one\nLine two\n",
                    headers={
                        "content-disposition": "attachment; filename*=UTF-8''..%2F%2Fnotes.txt"
                    },
                ),
            }
        )
        found = await client.read_file("document:7")
        self.assertEqual(found.name, "notes.txt")
        self.assertIn("Line two", found.text)

    async def test_an_old_word_file_cannot_be_read(self):
        client, _ = self.client(
            {
                SHARED: self.documents_route(documents(document(template=22))),
                at(
                    TEMPLATES, "attachments/student/processanddownloaddoc/22"
                ): httpx.Response(
                    200,
                    content=b"\xd0\xcf\x11\xe0",
                    headers={"content-type": "application/msword"},
                ),
            }
        )
        with self.assertRaisesRegex(InPlaceError, "cannot be read here"):
            await client.read_file("template:22")

    async def test_an_attachment_must_belong_to_the_opportunity_and_is_saved_privately(
        self,
    ):
        attachment = at(
            OPPORTUNITY,
            f"candidate/opportunities/{guid(1)}/attachment/{guid(50)}/download",
        )
        client, portal = self.client(
            {
                DETAIL_AT: DETAIL,
                attachment: httpx.Response(
                    200,
                    content=b"%PDF-1.4 example",
                    headers={
                        "content-disposition": 'attachment; filename="Schedule.pdf"'
                    },
                ),
            }
        )
        with self.assertRaisesRegex(InPlaceError, "not among"):
            await client.download_file(f"attachment:{guid(1)}:{guid(51)}", "x.pdf")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.dict(os.environ, {"NTU_DOWNLOAD_DIR": directory}),
                confined_downloads(),
            ):
                saved = await client.download_file(
                    f"attachment:{guid(1)}:{guid(50)}", "schedule.pdf"
                )
                self.assertEqual(
                    (saved.name, saved.bytes_written), ("Schedule.pdf", 16)
                )
                mode = stat.S_IMODE(os.stat(saved.path).st_mode)
                self.assertEqual(mode & 0o077, 0)
                with self.assertRaisesRegex(InPlaceError, "new local file"):
                    await client.download_file(
                        f"attachment:{guid(1)}:{guid(50)}", "schedule.pdf"
                    )
        self.assertEqual(portal.paths().count(attachment[1]), 1)


if __name__ == "__main__":
    unittest.main()
