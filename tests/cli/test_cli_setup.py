import unittest
import sys
from unittest.mock import Mock, patch

from typer.testing import CliRunner

from all_abt_ntu.cli.cli import create_app


class CLISetupTests(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()
        self.app = create_app()
        status = patch(
            "all_abt_ntu.cli.manage.credential_status",
            return_value={"credentials_configured": False, "credential_error": None},
        )
        status.start()
        self.addCleanup(status.stop)

    def invoke(self):
        terminal = Mock(executable=sys.executable)
        with patch("all_abt_ntu.cli.manage.sys", terminal):
            return self.runner.invoke(self.app, ["cli", "setup"])

    def test_setup_can_save_credentials_and_install_chromium(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.side_effect = [True, True]
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.save_auth") as save,
            patch(
                "all_abt_ntu.cli.manage.chromium_installed", side_effect=[False, True]
            ),
            patch("all_abt_ntu.cli.manage.find_spec", return_value=object()),
            patch(
                "all_abt_ntu.cli.manage.subprocess.run", return_value=Mock(returncode=0)
            ) as run,
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        save.assert_called_once_with()
        self.assertEqual(
            run.call_args.args[0][1:], ["-m", "playwright", "install", "chromium"]
        )

    def test_declining_both_steps_has_no_side_effects(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.return_value = False
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.save_auth") as save,
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=False),
            patch("all_abt_ntu.cli.manage.subprocess.run") as run,
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        save.assert_not_called()
        run.assert_not_called()

    def test_noninteractive_setup_is_refused(self):
        with patch("questionary.confirm") as prompt:
            result = self.runner.invoke(self.app, ["cli", "setup"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("interactive terminal", result.output)
        prompt.assert_not_called()

    def test_missing_personal_extra_reports_how_to_install_it(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.side_effect = [False, True]
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=False),
            patch("all_abt_ntu.cli.manage.find_spec", return_value=None),
            patch("all_abt_ntu.cli.manage.subprocess.run") as run,
        ):
            result = self.invoke()
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("all-abt-ntu[cli,personal]", result.output)
        run.assert_not_called()

    def test_setup_without_the_personal_extra_asks_nothing(self):
        with (
            patch.dict(sys.modules, {"keyring": None}),
            patch("questionary.confirm") as prompt,
        ):
            result = self.invoke()
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("all-abt-ntu[cli,personal]", result.output)
        prompt.assert_not_called()

    def test_install_failure_is_reported(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.side_effect = [False, True]
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=False),
            patch("all_abt_ntu.cli.manage.find_spec", return_value=object()),
            patch(
                "all_abt_ntu.cli.manage.subprocess.run", return_value=Mock(returncode=1)
            ),
        ):
            result = self.invoke()
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Chromium installation failed", result.output)

    def test_existing_chromium_skips_install_prompt(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.return_value = False
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=True),
            patch("all_abt_ntu.cli.manage.subprocess.run") as run,
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Chromium is already installed", result.output)
        self.assertEqual(prompt.call_count, 1)
        run.assert_not_called()

    def test_credential_prompt_defaults_depend_on_saved_state(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.return_value = False
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=True),
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(prompt.call_args.kwargs["default"])
        self.assertIn("Save", prompt.call_args.args[0])
        prompt.reset_mock()
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=True),
            patch(
                "all_abt_ntu.cli.manage.credential_status",
                return_value={"credentials_configured": True, "credential_error": None},
            ),
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertFalse(prompt.call_args.kwargs["default"])
        self.assertIn("Replace", prompt.call_args.args[0])

    def test_keyring_error_does_not_assume_credentials_are_absent(self):
        prompt = Mock()
        prompt.return_value.unsafe_ask.return_value = False
        with (
            patch("questionary.confirm", prompt),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=True),
            patch(
                "all_abt_ntu.cli.manage.credential_status",
                return_value={
                    "credentials_configured": None,
                    "credential_error": "keyring unavailable",
                },
            ),
        ):
            result = self.invoke()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertFalse(prompt.call_args.kwargs["default"])
