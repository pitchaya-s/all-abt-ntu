"""Local Microsoft profile isolation and ownership tests."""

import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile, MicrosoftProfileError


class MicrosoftProfileTests(unittest.TestCase):
    def test_remembered_profile_is_bound_to_the_saved_account_revision(self):
        with (
            TemporaryDirectory() as local,
            patch.dict(os.environ, {"XDG_STATE_HOME": local, "LOCALAPPDATA": local}),
        ):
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
                    first.forget()
                self.assertTrue(first.remembered())
            first.forget()
            self.assertFalse(first.remembered())
            self.assertFalse(first.directory.exists())
