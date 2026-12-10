"""Local Microsoft profile isolation and ownership tests."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from all_abt_ntu.shared.microsoft.profile import (
    MicrosoftProfile,
    MicrosoftProfileError,
    forget_saved_profiles,
)


def saved_profile(revision: str) -> MicrosoftProfile:
    profile = MicrosoftProfile(revision)
    with profile.own():
        profile.prepare()
        (profile.directory / "Cookies").write_text("cookie")
        profile.mark_remembered()
    return profile


class MicrosoftProfileTests(unittest.TestCase):
    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.local = Path(local.name)
        environment = patch.dict(
            os.environ, {"XDG_STATE_HOME": local.name, "LOCALAPPDATA": local.name}
        )
        environment.start()
        self.addCleanup(environment.stop)

    def test_remembered_profile_is_bound_to_the_saved_account_revision(self):
        first = MicrosoftProfile("first")
        second = MicrosoftProfile("second")
        self.assertFalse(first.remembered())
        with first.own():
            first.prepare()
            self.assertFalse(first.remembered())
            first.mark_remembered()
            self.assertTrue(MicrosoftProfile("first").remembered())
            self.assertFalse(second.remembered())
            with self.assertRaisesRegex(MicrosoftProfileError, "already in use"):
                forget_saved_profiles()
            self.assertTrue(first.remembered())
        self.assertTrue(forget_saved_profiles())
        self.assertFalse(first.remembered())
        self.assertFalse(first.directory.exists())

    def test_forgetting_removes_every_account_profile_and_nothing_else(self):
        self.assertFalse(forget_saved_profiles())
        self.assertFalse((self.local / "all-abt-ntu").exists())

        previous, current = saved_profile("previous"), saved_profile("current")
        root = current.root
        (root / "notes.txt").write_text("kept")
        outside = self.local / "outside"
        outside.mkdir()
        (outside / "kept").write_text("kept")
        (root / ("a" * 64)).symlink_to(outside, target_is_directory=True)

        self.assertTrue(forget_saved_profiles())
        self.assertEqual(
            sorted(entry.name for entry in root.iterdir()),
            ["notes.txt", "profile-lock.sqlite3"],
        )
        for profile in (previous, current):
            self.assertFalse(profile.remembered())
        # A link is removed, never followed.
        self.assertTrue((outside / "kept").is_file())
        self.assertFalse(forget_saved_profiles())
