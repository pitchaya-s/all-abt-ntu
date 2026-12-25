"""An upgrade keeps the names people's settings, scripts and MCP clients depend on."""

import unittest

from tests.interface import (
    SCHEMA,
    breaking_changes,
    current_interface,
    recorded_interface,
    render,
    render_schema,
)


class InterfaceTests(unittest.TestCase):
    maxDiff = None

    def test_nothing_people_depend_on_was_removed_or_became_required(self):
        recorded, current = recorded_interface(), current_interface()
        self.assertEqual(
            breaking_changes(recorded, current),
            [],
            "This breaks people who upgrade. See 'Keeping upgrades safe' in docs/contributing.md.",
        )
        self.assertEqual(
            render(recorded),
            render(current),
            "Record the additions with `uv run python -m tests.interface`.",
        )

    def test_editors_get_the_current_configuration_schema(self):
        self.assertEqual(
            SCHEMA.read_text(encoding="utf-8"),
            render_schema(),
            "Write it with `uv run python -m tests.interface`.",
        )

    def test_a_tool_and_a_family_never_share_a_name(self):
        # Their choices share one map in the configuration.
        names = [
            entry.split()[-1] for entry in recorded_interface() if " tool " in entry
        ]
        self.assertGreater(len(names), 100)
        self.assertEqual([name for name in names if "_" not in name], [])

    def test_only_changes_that_stop_something_working_are_breaking(self):
        before = {"tool a": {"x", "x:integer", "!x", "y"}, "tool b": set()}
        after = {"tool a": {"x", "x:integer", "x:null", "y", "z"}, "tool c": {"!q"}}
        self.assertEqual(
            breaking_changes(before, after | {"tool b": set()}),
            [],
        )
        self.assertEqual(
            breaking_changes(before, {"tool a": {"x", "x:string", "!x", "!y"}}),
            [
                "tool a: x:integer was removed or changed",
                "tool a: y was removed or changed",
                "tool a: y became required",
                "tool b was removed",
            ],
        )


if __name__ == "__main__":
    unittest.main()
