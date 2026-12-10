import unittest

from all_abt_ntu.server import create_server

READ_ONLY = {
    "inplace_get_overview",
    "inplace_list_filters",
    "inplace_list_opportunities",
    "inplace_get_requirements",
    "inplace_list_placements",
    "inplace_list_calendar",
    "inplace_list_documents",
}
# Opening an opportunity or a shared document can leave a viewed mark in InPlace.
VIEWED = {"inplace_get_opportunity", "inplace_read_file"}
# The one change to InPlace itself: setting a state, so repeating it is safe.
SHORTLIST = "inplace_shortlist_opportunity"


class ToolRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def tools(self, profile):
        server = create_server(profile)
        self.addAsyncCleanup(server.ntu_application.close)
        return {tool.name: tool for tool in await server.list_tools()}

    async def test_the_personal_profile_has_the_inplace_tools_with_honest_hints(self):
        tools = await self.tools("personal")
        found = {name for name in tools if name.startswith("inplace_")}
        self.assertEqual(
            found, READ_ONLY | VIEWED | {SHORTLIST, "inplace_download_file"}
        )
        for name in found:
            hints = tools[name].annotations
            self.assertTrue(hints.open_world_hint, name)
            self.assertEqual(hints.read_only_hint, name in READ_ONLY, name)
            self.assertFalse(hints.destructive_hint, name)
        for name in VIEWED | {SHORTLIST}:
            self.assertTrue(tools[name].annotations.idempotent_hint, name)

    async def test_the_public_profile_has_none_of_them(self):
        self.assertFalse(
            [name for name in await self.tools("public") if name.startswith("inplace_")]
        )

    async def test_inputs_are_bounded_by_the_schema(self):
        tools = await self.tools("personal")
        listing = tools["inplace_list_opportunities"].input_schema["properties"]
        self.assertEqual(listing["limit"]["maximum"], 50)
        self.assertEqual(listing["query"]["anyOf"][0]["maxLength"], 100)
        self.assertIn("pattern", listing["type_id"]["anyOf"][0])
        file_id = tools["inplace_read_file"].input_schema["properties"]["file_id"]
        self.assertIn("attachment:", file_id["pattern"])
        self.assertEqual(file_id["maxLength"], 100)


if __name__ == "__main__":
    unittest.main()
