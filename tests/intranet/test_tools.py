import unittest

from all_abt_ntu.server import create_server

EXPECTED = {
    "intranet_search",
    "intranet_list_filters",
    "intranet_list_sites",
    "intranet_list_eservices",
    "intranet_get_navigation",
    "intranet_list_pages",
    "intranet_list_documents",
    "intranet_read_page",
    "intranet_read_document",
    "intranet_list_events",
    "intranet_download_file",
}


class ToolRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def tools(self, profile):
        server = create_server(profile)
        self.addAsyncCleanup(server.ntu_application.close)
        return {tool.name: tool for tool in await server.list_tools()}

    async def test_the_personal_profile_has_the_intranet_tools_and_only_one_writes(
        self,
    ):
        tools = await self.tools("personal")
        found = {name for name in tools if name.startswith("intranet_")}
        self.assertEqual(found, EXPECTED)
        for name in found:
            hints = tools[name].annotations
            self.assertTrue(hints.open_world_hint, name)
            self.assertEqual(
                hints.read_only_hint, name != "intranet_download_file", name
            )
        self.assertFalse(tools["intranet_download_file"].annotations.destructive_hint)

    async def test_the_public_profile_has_none_of_them(self):
        self.assertFalse(
            [
                name
                for name in await self.tools("public")
                if name.startswith("intranet_")
            ]
        )

    async def test_inputs_are_bounded_by_the_schema(self):
        search = (await self.tools("personal"))["intranet_search"].input_schema[
            "properties"
        ]
        self.assertEqual(search["limit"]["maximum"], 25)
        self.assertEqual(search["query"]["maxLength"], 200)
        self.assertIn("pattern", search["modified_after"]["anyOf"][0])


if __name__ == "__main__":
    unittest.main()
