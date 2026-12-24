import unittest
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

from all_abt_ntu.services.ntulearn.client.client import LearnClient
from all_abt_ntu.services.ntulearn.models import LearnError
from all_abt_ntu.services.ntulearn.services import messages

from .fixtures import COURSE, NOW, RESPONSES, SECRET, USER, FixtureSession


class MessageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = FixtureSession()
        self.client = LearnClient(self.session)

    async def test_mailbox_inbox_sent_and_read_with_published_recipients(self):
        result = await messages.list_messages(self.client)
        self.assertTrue(result.complete)
        self.assertEqual([row.id for row in result.messages], ["_801_1"])
        self.assertEqual(
            [
                row.id
                for row in (
                    await messages.list_messages(self.client, folder="sent")
                ).messages
            ],
            ["_802_1"],
        )
        self.assertEqual(
            len((await messages.list_messages(self.client, unread_only=True)).messages),
            1,
        )
        self.assertEqual(
            (
                await messages.list_messages(
                    self.client, since=NOW + timedelta(seconds=1)
                )
            ).messages,
            [],
        )
        for scope in ({}, {"course_id": COURSE, "conversation_id": "_800_1"}):
            result = await messages.read_message(self.client, "_801_1", **scope)
            self.assertEqual(result.body, "Full example message")
            self.assertEqual(result.recipients[0].id, USER)
            self.assertEqual(result.recipients_scope, "conversation_participants")
            self.assertFalse(result.message.read)
            self.assertNotIn(SECRET, result.model_dump_json())

    async def test_mailbox_budget_partial_conversations_and_unknown_read_status(self):
        self.assertFalse(
            (await messages.list_messages(self.client, max_requests=1)).complete
        )
        path = f"/learn/api/v1/courses/{COURSE}/conversations"
        preview = deepcopy(RESPONSES[path])
        preview["results"][0]["messages"] = preview["results"][0]["messages"][:1]
        with patch.dict(RESPONSES, {path: preview}):
            self.assertEqual(
                len(
                    (await messages.list_messages(self.client, folder="sent")).messages
                ),
                1,
            )
            detail_path = f"/learn/api/v1/courses/{COURSE}/conversations/_800_1"
            with patch.dict(RESPONSES, {detail_path: preview["results"][0]}):
                partial = await messages.list_messages(self.client)
                self.assertFalse(partial.complete)
                self.assertEqual(partial.messages[0].id, "_801_1")
                self.assertEqual(
                    (
                        await messages.read_message(
                            self.client, "_801_1", COURSE, "_800_1"
                        )
                    ).body,
                    "Full example message",
                )
        with self.assertRaises(LearnError):
            await messages.read_message(self.client, "_801_1", course_id=COURSE)
        with self.assertRaises(LearnError):
            await messages.read_message(self.client, "_missing_1")
        self.assertIsNone(
            (await messages.list_messages(self.client, folder="sent")).messages[0].read
        )

    async def test_non_advancing_mailbox_cursors_keep_unique_rows_and_stop_safely(self):
        for loop_path in (
            "/learn/api/v1/messages/summary",
            f"/learn/api/v1/courses/{COURSE}/conversations",
        ):

            class RepeatingCursorSession(FixtureSession):
                def __init__(self):
                    super().__init__()
                    self.offsets = []

                async def get(self, path, params=None, refresh=False):
                    params = params or {}
                    if path == loop_path:
                        self.offsets.append(params.get("offset", 0))
                    data, freshness = await super().get(path, params, refresh)
                    if path == loop_path and params.get("offset", 0) == 0:
                        data["paging"] = {"nextPage": f"{path}?limit=100&offset=0"}
                    return data, freshness

            session = RepeatingCursorSession()
            result = await messages.list_messages(LearnClient(session))
            self.assertEqual([row.id for row in result.messages], ["_801_1"])
            self.assertFalse(result.complete)
            self.assertIn("non-advancing mailbox cursor", result.issues[0].message)
            self.assertEqual(session.offsets, [0, 1])

    async def test_mailbox_keeps_cursor_parameters_and_skips_unavailable_memberships(
        self,
    ):
        summary_path = "/learn/api/v1/messages/summary"

        class CursorSession(FixtureSession):
            def __init__(self):
                super().__init__()
                self.requests = []

            async def get(self, path, params=None, refresh=False):
                self.requests.append((path, params))
                if path != summary_path:
                    return await super().get(path, params, refresh)
                next_page = f"{path}?limit=50&offset=3&cursor=next&include=enabled&include=unread"
                rows = (
                    []
                    if params["offset"]
                    else [
                        {"courseId": COURSE},
                        {"courseId": "_disabled_1", "isCourseMessagesEnabled": False},
                        {"courseId": "_unavailable_1", "isUserAvailable": False},
                    ]
                )
                return {"results": rows, "paging": {"nextPage": next_page}}, {
                    "retrieved_at": NOW,
                    "from_cache": False,
                    "cache_age_seconds": 0,
                }

        session = CursorSession()
        result = await messages.list_messages(LearnClient(session), max_requests=5)
        self.assertTrue(result.complete)
        self.assertEqual([row.id for row in result.messages], ["_801_1"])
        self.assertEqual(
            session.requests[3],
            (
                summary_path,
                {
                    "limit": 50,
                    "offset": 3,
                    "cursor": "next",
                    "include": ("enabled", "unread"),
                },
            ),
        )
        self.assertEqual(
            session.requests[-1][0], f"/learn/api/v1/courses/{COURSE}/conversations"
        )

    async def test_messages_of_closed_courses_are_reported_once_and_not_requested(self):
        summary = "/learn/api/v1/messages/summary"
        requested = []
        get = self.session.get

        async def record(path, *args, **kwargs):
            requested.append(path)
            return await get(path, *args, **kwargs)

        rows = {"results": [{"courseId": COURSE}, {"courseId": "_101_1"}]}
        with (
            patch.dict(RESPONSES, {summary: rows}),
            patch.object(self.session, "get", side_effect=record),
        ):
            result = await messages.list_messages(self.client)
        self.assertEqual([row.id for row in result.messages], ["_801_1"])
        self.assertFalse(result.complete)
        self.assertEqual(len(result.issues), 1)
        self.assertIn("closed to you", result.issues[0].message)
        self.assertNotIn("/learn/api/v1/courses/_101_1/conversations", requested)

    async def test_a_message_to_everyone_lists_only_the_people_with_a_name(self):
        path = f"/learn/api/v1/courses/{COURSE}/conversations/_800_1"
        conversation = deepcopy(RESPONSES[path])
        conversation["includesAllMembers"] = True
        conversation["participantIds"] += [f"_{n}_1" for n in range(2000, 2050)]
        conversation["participantsNotInACategory"] = [
            {"id": "_2000_1", "givenName": "Alex", "familyName": "Example"}
        ]
        scope = {"course_id": COURSE, "conversation_id": "_800_1"}
        before = await messages.read_message(self.client, "_801_1", **scope)
        self.assertEqual(before.recipient_count, len(before.recipients))
        with patch.dict(RESPONSES, {path: conversation}):
            result = await messages.read_message(self.client, "_801_1", **scope)
        self.assertTrue(result.includes_all_course_members)
        self.assertEqual([p.name for p in result.recipients], ["Alex Example"])
        self.assertEqual(result.recipient_count, before.recipient_count + 50)
