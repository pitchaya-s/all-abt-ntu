"""An upgrade keeps the names people's settings, scripts and MCP clients depend on."""

import unittest

from tests.interface import (
    breaking_changes,
    current_interface,
    recorded_interface,
    render,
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
