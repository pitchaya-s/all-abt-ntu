from contextlib import redirect_stderr, redirect_stdout
from getpass import GetPassWarning
from io import StringIO
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings

from all_abt_ntu.cli.cli import main
from all_abt_ntu.shared.credentials import credential_status, read_credentials
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile
from tests.shared.credential_fixtures import MemoryKeyring, stored_credentials
from tests.shared.microsoft.test_profile import saved_profile


class CredentialCLITests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # The state directory holds the saved Microsoft profiles these commands remove.
        environment = patch.dict(
            os.environ,
            dict.fromkeys(
                ("XDG_CONFIG_HOME", "APPDATA", "XDG_STATE_HOME", "LOCALAPPDATA"),
                directory.name,
            ),
        )
        environment.start()
        self.addCleanup(environment.stop)

    def call(self, *arguments):
        output, errors = StringIO(), StringIO()
        errors.isatty = lambda: True
        with (
            patch("sys.argv", ["ntu", *arguments]),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            try:
                main()
            except SystemExit as error:
                if error.code != 0:
                    raise
        return output.getvalue() + errors.getvalue()

    def test_hidden_password_save_status_and_management(self):
        with (
            stored_credentials(),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="student001") as prompt,
            patch(
                "all_abt_ntu.cli.manage.getpass", return_value="hidden-test-secret"
            ) as password,
            patch("typer.confirm", return_value=True),
        ):
            output = self.call("auth", "save")
            self.assertEqual(read_credentials().password, "hidden-test-secret")
            prompt.assert_called_once_with("NTU network username or email: ")
            password.assert_called_once_with("NTU password: ")
            for arguments in [("status",), ("delete",)]:
                output += self.call("auth", *arguments)
            self.assertFalse(credential_status()["credentials_configured"])
            self.assertNotIn("hidden-test-secret", output)
            self.assertNotIn("student001", output)

    def failure(self, *arguments):
        errors = StringIO()
        with (
            patch("sys.argv", ["ntu", *arguments]),
            redirect_stdout(StringIO()),
            redirect_stderr(errors),
            self.assertRaises(SystemExit),
        ):
            main()
        return " ".join(errors.getvalue().split())

    def test_saved_microsoft_sign_in_goes_with_the_saved_account(self):
        with (
            stored_credentials(),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="student001"),
            patch("all_abt_ntu.cli.manage.getpass", return_value="new-test-secret"),
            patch("typer.confirm", return_value=True),
        ):
            previous = saved_profile(read_credentials().revision)
            output = self.call("auth", "save")
            self.assertIn(
                "Removed the Microsoft sign-in saved for the previous", output
            )
            self.assertFalse(previous.directory.exists())
            self.assertFalse(MicrosoftProfile(read_credentials().revision).remembered())

            # A profile in use stays, but the new account is saved anyway.
            busy = saved_profile(read_credentials().revision)
            with busy.own():
                output = " ".join(self.call("auth", "save").split())
                revision = read_credentials().revision
                self.assertIn("Credentials saved in the OS keyring.", output)
                self.assertIn("was not removed: The Microsoft browser profile", output)
                self.assertIn("Run `ntu auth microsoft logout` to retry.", output)
                self.assertTrue(busy.remembered())
                # Deleting keeps the account while its sign-in cannot be removed.
                error = self.failure("auth", "delete")
                self.assertIn("already in use", error)
                self.assertIn("The credentials were not deleted.", error)
                self.assertEqual(read_credentials().revision, revision)

            output = self.call("auth", "delete")
            self.assertIn("Credentials deleted from the OS keyring.", output)
            self.assertIn("Saved Microsoft sign-in removed.", output)
            self.assertFalse(busy.directory.exists())
            self.assertFalse(credential_status()["credentials_configured"])
            output = self.call("auth", "delete")
            self.assertNotIn("Microsoft", output)

    def test_microsoft_logout_removes_leftovers_without_saved_credentials(self):
        leftover = saved_profile("deleted-account")
        with (
            patch(
                "all_abt_ntu.shared.credentials._backend", return_value=MemoryKeyring()
            ),
            patch("sys.stdin.isatty", return_value=True),
            patch("typer.confirm", return_value=True),
        ):
            output = self.call("auth", "microsoft", "logout")
        self.assertIn("Saved Microsoft browser profile removed.", output)
        self.assertFalse(leftover.directory.exists())

    def test_piped_setup_is_refused_without_prompting(self):
        with (
            patch("sys.stdin.isatty", return_value=False),
            patch("builtins.input") as prompt,
            patch("all_abt_ntu.cli.manage.getpass") as password,
        ):
            with self.assertRaises(SystemExit):
                self.call("auth", "save")
            prompt.assert_not_called()
            password.assert_not_called()

    def test_missing_personal_extra_is_reported_before_any_prompt(self):
        errors = StringIO()
        errors.isatty = lambda: True
        with (
            patch.dict(sys.modules, {"keyring": None}),
            patch("sys.argv", ["ntu", "auth", "save"]),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input") as prompt,
            patch("all_abt_ntu.cli.manage.getpass") as password,
            redirect_stderr(errors),
        ):
            with self.assertRaises(SystemExit):
                main()
            prompt.assert_not_called()
            password.assert_not_called()
        self.assertIn("needs the personal extra", errors.getvalue())

    def test_cancelled_input_never_saves_partial_credentials(self):
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="student001"),
            patch("all_abt_ntu.cli.manage.getpass", side_effect=EOFError),
            patch("all_abt_ntu.cli.manage.save_credentials") as save,
        ):
            with self.assertRaises(SystemExit):
                self.call("auth", "save")
            save.assert_not_called()

    def test_password_echo_fallback_is_refused_without_saving(self):
        def echo_fallback(prompt):
            warnings.warn("Password input may be echoed.", GetPassWarning)
            return "must-not-be-saved"

        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="student001"),
            patch("all_abt_ntu.cli.manage.getpass", side_effect=echo_fallback),
            patch("all_abt_ntu.cli.manage.save_credentials") as save,
        ):
            with self.assertRaises(SystemExit):
                self.call("auth", "save")
            save.assert_not_called()

    def test_invalid_arguments_are_not_echoed_to_logs(self):
        output, errors = StringIO(), StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "ntu",
                    "auth",
                    "save",
                    "--password",
                    "secret-in-invalid-argument",
                ],
            ),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            with self.assertRaises(SystemExit):
                main()
        self.assertNotIn(
            "secret-in-invalid-argument", output.getvalue() + errors.getvalue()
        )

    def test_no_command_shows_help_without_credential_prompts(self):
        with (
            patch("all_abt_ntu.server.main") as server,
            patch("builtins.input") as prompt,
            patch("all_abt_ntu.cli.manage.getpass") as password,
        ):
            self.assertIn("NTU services", self.call())
            server.assert_not_called()
            prompt.assert_not_called()
            password.assert_not_called()
