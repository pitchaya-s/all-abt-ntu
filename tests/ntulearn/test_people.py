import unittest
from unittest.mock import patch

from all_abt_ntu.services.ntulearn.client.client import LearnClient
from all_abt_ntu.services.ntulearn.services import people

from .fixtures import COURSE, SECRET, FixtureSession


class PeopleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = FixtureSession()
        self.client = LearnClient(self.session)

    async def test_users_groups_and_group_members_are_typed_and_private(self):
        users = await people.list_course_users(self.client, COURSE, limit=1)
        self.assertEqual(users.users[0].name, "Example Student")
        self.assertEqual(users.next_offset, 1)
        self.assertNotIn(SECRET, users.model_dump_json())
        groups = await people.list_course_groups(self.client, COURSE)
        self.assertIsNone(groups.groups[0].available)
        self.assertEqual(groups.groups[0].description, "Example tutorial")
        with patch.object(self.session, "get", wraps=self.session.get) as get:
            members = await people.get_group_members(self.client, COURSE, "_600_1")
        self.assertEqual(members.users[0].role, "Student")
        self.assertEqual(get.await_args.args[1]["groupId"], "_600_1")

    def test_placeholder_is_replaced_by_the_name_shown_in_the_class_register(self):
        user = {
            "id": "_1_1",
            "name": {
                "given": "Alex",
                "family": "Example",
                "preferredDisplayName": "GivenName",
            },
        }
        self.assertEqual(people.person(user).name, "Alex Example")
        user["name"] = {
            "given": "GivenName",
            "family": "FamilyName",
            "preferredDisplayName": "GivenName",
        }
        self.assertIsNone(people.person(user).name)
        # The message service names the same setting in capitals.
        for setting in ("GIVEN_NAME", "OTHER_NAME", "BOTH"):
            with self.subTest(setting=setting):
                sender = {
                    "id": "_1_1",
                    "preferredDisplayName": setting,
                    "givenName": "Alex",
                    "familyName": "Example",
                }
                self.assertEqual(people.person(sender).name, "Alex Example")
