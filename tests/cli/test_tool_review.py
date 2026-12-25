"""Tools added by a release stay off in the personal profile until reviewed."""

import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from all_abt_ntu.cli.cli import main
from all_abt_ntu.cli.config import (
    ConfigError,
    config_path,
    load_config,
    save_config,
    tool_profile,
)
from all_abt_ntu.cli.tools.commands import effective_disabled
from all_abt_ntu.cli.tools.reviewed import (
    record_review,
    review_record,
    reviewed_tools,
)


def tool(name, *, read_only=True, description="Fixture tool. More detail."):
    return SimpleNamespace(
        name=name,
        description=description,
        annotations=SimpleNamespace(read_only_hint=read_only),
    )


# "canvas" stands for a service that a later release adds.
CATALOGUE = [
    tool("news_search"),
    tool("outlook_search_messages"),
    tool("canvas_list_courses", description="List Canvas courses. More detail."),
    tool("canvas_submit", read_only=False),
]
NAMES = sorted(item.name for item in CATALOGUE)


class ToolReviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        environment = patch.dict(
            os.environ,
            dict.fromkeys(
                ("XDG_CONFIG_HOME", "APPDATA", "XDG_STATE_HOME", "LOCALAPPDATA"),
                self.directory.name,
            ),
        )
        environment.start()
        self.addCleanup(environment.stop)
        for target in (
            patch("all_abt_ntu.cli.tools.clients.configure_clients"),
            patch("all_abt_ntu.cli.manage.chromium_installed", return_value=True),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                return_value=CATALOGUE,
            ),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.choose({})

    def choose(self, tools, *, default="personal"):
        config = load_config()
        config["default_profile"] = default
        config["profiles"]["personal"] = {"access": "full", "tools": tools}
        save_config(config)

    def choices(self):
        return tool_profile(load_config(), "personal").tools

    def off(self, catalogue=CATALOGUE, profile="personal"):
        return effective_disabled(tool_profile(load_config(), profile), catalogue)

    def call(self, *args, terminal=True):
        out = StringIO()
        out.isatty = lambda: terminal
        with (
            patch("sys.argv", ["ntu", *args]),
            patch("sys.stdin.isatty", return_value=terminal),
            redirect_stdout(out),
            redirect_stderr(out),
        ):
            try:
                main()
            except SystemExit as error:
                if error.code != 0:
                    raise
        return out.getvalue()

    def test_tools_from_a_new_family_are_off_before_any_review(self):
        self.assertIsNone(reviewed_tools("personal"))
        self.assertEqual(self.off(), {"canvas_list_courses", "canvas_submit"})
        # The public profile has no account access and is not gated.
        self.assertEqual(self.off(profile="public"), set())

    def test_a_later_tool_of_an_original_family_is_off_without_a_recorded_review(self):
        catalogue = [*CATALOGUE, tool("outlook_empty_mailbox", read_only=False)]
        with patch(
            "all_abt_ntu.cli.tools.commands.registered_tools", return_value=catalogue
        ):
            # This saves a choice, but not which tools were reviewed.
            self.call("mcp", "tools", "disable", "news_search")
        self.assertIsNone(reviewed_tools("personal"))
        disabled = self.off(catalogue)
        self.assertIn("outlook_empty_mailbox", disabled)
        self.assertNotIn("outlook_search_messages", disabled)

    def test_after_a_review_any_tool_outside_it_is_off_unless_enabled_by_name(self):
        record_review("personal", ["news_search"])
        self.assertEqual(
            self.off(),
            {"outlook_search_messages", "canvas_list_courses", "canvas_submit"},
        )
        self.choose({"canvas_submit": "on"})
        self.assertEqual(self.off(), {"outlook_search_messages", "canvas_list_courses"})
        # Turning a family on does not accept the tools a later release adds to it.
        self.choose({"canvas": "on"})
        self.assertIn("canvas_submit", self.off())

    def test_a_lost_or_damaged_review_record_leaves_new_tools_off(self):
        record_review("personal", NAMES)
        record_review("work", ["news_search"])
        self.assertEqual(self.off(), set())
        self.assertEqual(reviewed_tools("work"), {"news_search"})
        for content in ("{broken", "[]", '{"personal": "everything"}'):
            with self.subTest(content):
                review_record().write_text(content)
                self.assertEqual(self.off(), {"canvas_list_courses", "canvas_submit"})
        review_record().unlink()
        self.assertEqual(self.off(), {"canvas_list_courses", "canvas_submit"})

    def test_naming_a_family_accepts_its_new_tools(self):
        self.call("mcp", "tools", "disable", "canvas_submit")
        self.call("mcp", "tools", "enable", "canvas")
        self.assertEqual(self.off(), set())

    def test_server_start_removes_unreviewed_tools_and_says_how_to_review(self):
        from all_abt_ntu.cli.mcp import run_server

        errors = StringIO()
        with patch("all_abt_ntu.server.main") as run, redirect_stderr(errors):
            run_server()
            select = run.call_args.kwargs["select_disabled_tools"]
            self.assertEqual(
                select(CATALOGUE), {"canvas_list_courses", "canvas_submit"}
            )
        self.assertIn("2 new tool(s)", errors.getvalue())
        self.assertIn("ntu update", errors.getvalue())

    def test_a_profile_that_is_not_the_saved_one_is_named_in_the_command_to_run(self):
        from all_abt_ntu.cli.mcp import run_server

        self.choose({}, default="public")
        errors = StringIO()
        with patch("all_abt_ntu.server.main") as run, redirect_stderr(errors):
            run_server("personal")
            run.call_args.kwargs["select_disabled_tools"](CATALOGUE)
        self.assertIn("Run `ntu update --profile personal`.", errors.getvalue())
        self.assertIn(
            "Run `ntu update --profile personal`.",
            self.call("mcp", "--profile", "personal", "tools", "list"),
        )
        output = self.call(
            "update", "--no-upgrade", "--profile", "personal", terminal=False
        )
        self.assertIn("`ntu mcp --profile personal tools enable <name>`", output)

    def test_list_marks_tools_waiting_for_review(self):
        listing = self.call("mcp", "tools", "list", "--all")
        self.assertIn("[ ] canvas_submit (new)", listing)
        self.assertIn("[x] outlook_search_messages\n", listing)
        self.assertIn("2 new tool(s)", listing)
        self.assertIn(
            "[ ] canvas (canvas; 0/2 tools; 2 new)", self.call("mcp", "tools", "list")
        )

    def review(self, *answers, catalogue=CATALOGUE):
        """Run `ntu update`, answering each checkbox in turn; return the prompts."""
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.side_effect = answers
        with (
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                return_value=catalogue,
            ),
        ):
            output = self.call("update", "--no-upgrade")
        return output, [call.kwargs for call in checkbox.call_args_list]

    def test_update_chooses_new_tools_in_the_setup_family_and_tool_lists(self):
        from all_abt_ntu.cli.tools.commands import _Opened

        output, prompts = self.review(
            _Opened("canvas", []), ["canvas_list_courses"], ["canvas"]
        )
        families, tools, again = prompts
        # Only families with new tools are offered, in the same list as setup.
        self.assertEqual(
            [(c.value, c.title, c.checked) for c in families["choices"]],
            [("canvas", "canvas (new)", False)],
        )
        self.assertIn("→ to pick tools", families["instruction"])
        self.assertEqual(
            families["style"].get_attrs_for_style_str("class:selected").color,
            "ansigreen",
        )
        self.assertEqual(
            [(c.value, c.title, c.checked) for c in tools["choices"]],
            [
                (
                    "canvas_list_courses",
                    "canvas_list_courses (new): List Canvas courses",
                    True,
                ),
                (
                    "canvas_submit",
                    "canvas_submit (new) [can change data or save files]: Fixture tool",
                    True,
                ),
            ],
        )
        self.assertEqual(
            {c.value: c.title for c in again["choices"]},
            {"canvas": "canvas (1 of 2 tools, new)"},
        )
        self.assertIn("This version adds 2 new tool(s)", output)
        self.assertIn("Enabled 1 of 2 new tool(s)", output)
        self.assertEqual(reviewed_tools("personal"), set(NAMES))
        self.assertEqual(self.choices(), {"canvas_submit": "off"})
        self.assertEqual(self.off(), {"canvas_submit"})
        output, prompts = self.review()
        self.assertIn("No new tools", output)
        self.assertEqual(prompts, [])
        # A declined tool can still be enabled by name later.
        self.call("mcp", "tools", "enable", "canvas_submit")
        self.assertEqual(self.off(), set())

    def test_checking_a_new_family_enables_all_its_tools(self):
        output, _ = self.review(["canvas"])
        self.assertIn("Enabled 2 of 2 new tool(s)", output)
        self.assertEqual(self.choices(), {})
        self.assertEqual(self.off(), set())

    def test_a_new_tool_in_a_family_already_on_starts_off(self):
        record_review("personal", NAMES)
        catalogue = [*CATALOGUE, tool("outlook_send_mail", read_only=False)]
        output, prompts = self.review(["outlook"], catalogue=catalogue)
        self.assertEqual(
            [(c.value, c.title, c.checked) for c in prompts[0]["choices"]],
            [("outlook", "Outlook (1 of 2 tools, 1 new)", True)],
        )
        # Confirming without opening the family leaves the new tool off.
        self.assertIn("Enabled 0 of 1 new tool(s)", output)
        self.assertEqual(self.choices(), {"outlook_send_mail": "off"})
        self.assertEqual(self.off(catalogue), {"outlook_send_mail"})

    def test_update_without_a_terminal_lists_new_tools_and_changes_nothing(self):
        before = config_path().read_text()
        output = self.call("update", "--no-upgrade", terminal=False)
        self.assertIn("canvas_list_courses", output)
        self.assertIn("stay off", output)
        self.assertEqual(config_path().read_text(), before)

    def test_update_names_a_chromium_build_the_upgrade_left_behind(self):
        with patch("all_abt_ntu.cli.manage.chromium_installed", return_value=False):
            output = self.call("update", "--no-upgrade", "--profile", "public")
        self.assertIn("ntu cli setup", output)
        self.assertNotIn(
            "Chromium", self.call("update", "--no-upgrade", "--profile", "public")
        )

    def test_nothing_is_new_in_the_first_personal_setup(self):
        config_path().unlink()
        radio = Mock()
        radio.return_value.unsafe_ask.return_value = "full"
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.side_effect = lambda: [
            choice.value
            for choice in checkbox.call_args.kwargs["choices"]
            if choice.checked
        ]
        with (
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={"credential_error": None, "credentials_configured": True},
            ),
        ):
            self.call("mcp", "setup")
        titles = [choice.title for choice in checkbox.call_args.kwargs["choices"]]
        self.assertFalse([title for title in titles if "new" in title.split("(")[-1]])
        self.assertEqual(self.off(), set())
        self.assertEqual(reviewed_tools("personal"), set(NAMES))

    def test_cancelled_review_changes_nothing(self):
        before = config_path().read_text()
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.return_value = None
        with patch("questionary.checkbox", checkbox), self.assertRaises(SystemExit):
            self.call("update", "--no-upgrade")
        self.assertEqual(config_path().read_text(), before)

    def test_new_tools_in_a_disabled_family_are_not_offered(self):
        self.call("mcp", "tools", "disable", "canvas")
        self.assertEqual(self.choices(), {"canvas": "off"})
        with patch("questionary.checkbox") as checkbox:
            output = self.call("update", "--no-upgrade")
        checkbox.assert_not_called()
        self.assertIn("2 new tool(s) belong to families you disabled", output)
        self.assertEqual(self.off(), {"canvas_list_courses", "canvas_submit"})

    def test_public_profile_has_nothing_to_review(self):
        self.assertIn(
            "nothing to review",
            self.call("update", "--no-upgrade", "--profile", "public"),
        )
        self.assertFalse(review_record().exists())

    def test_setup_leaves_a_new_family_unchecked_and_records_the_review(self):
        radio = Mock()
        radio.return_value.unsafe_ask.return_value = "full"
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.return_value = ["news", "outlook"]
        with (
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("all_abt_ntu.cli.tools.commands.tool_names", return_value=NAMES),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={"credential_error": None, "credentials_configured": True},
            ),
        ):
            self.call("mcp", "setup")
        choices = {
            choice.value: choice for choice in checkbox.call_args.kwargs["choices"]
        }
        self.assertFalse(choices["canvas"].checked)
        self.assertTrue(choices["canvas"].title.endswith("(new)"))
        self.assertTrue(choices["outlook"].checked)
        self.assertEqual(reviewed_tools("personal"), set(NAMES))
        self.assertEqual(self.choices(), {"canvas": "off"})
        self.assertEqual(self.off(), {"canvas_list_courses", "canvas_submit"})

    def test_setup_also_starts_a_new_tool_in_an_existing_family_off(self):
        record_review("personal", NAMES)
        catalogue = [*CATALOGUE, tool("outlook_send_mail", read_only=False)]
        radio, checkbox = Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "full"
        checkbox.return_value.unsafe_ask.return_value = ["news", "outlook"]
        with (
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                return_value=catalogue,
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={"credential_error": None, "credentials_configured": True},
            ),
        ):
            self.call("mcp", "setup")
        titles = {c.value: c.title for c in checkbox.call_args.kwargs["choices"]}
        self.assertEqual(titles["outlook"], "Outlook (1 of 2 tools, 1 new)")
        self.assertEqual(self.choices(), {"canvas": "off", "outlook_send_mail": "off"})


class UpgradeTests(unittest.TestCase):
    def test_uvx_and_other_installations_are_not_upgraded(self):
        from all_abt_ntu.cli import update

        with (
            patch.object(update, "runs_from_uvx_cache", return_value=True),
            patch.object(update.subprocess, "run") as run,
            redirect_stdout(StringIO()) as out,
        ):
            self.assertFalse(update.upgrade())
            self.assertIn("@latest", out.getvalue())
        with (
            tempfile.TemporaryDirectory() as prefix,
            patch.object(update, "runs_from_uvx_cache", return_value=False),
            patch.object(update.sys, "prefix", prefix),
            patch.object(update.subprocess, "run") as other,
            redirect_stdout(StringIO()) as out,
        ):
            self.assertFalse(update.upgrade())
            self.assertIn("not installed with `uv tool install`", out.getvalue())
        run.assert_not_called()
        other.assert_not_called()

    def installed(self, requirement, *, version="0.1.0-beta.5", latest="0.1.0b6"):
        """Run upgrade() for a uv tool copy installed with the given receipt entry."""
        from packaging.version import Version

        from all_abt_ntu.cli import update

        prefix = tempfile.TemporaryDirectory()
        self.addCleanup(prefix.cleanup)
        Path(prefix.name, "uv-receipt.toml").write_text(
            '[tool]\nrequirements = [{ name = "all-abt-ntu", ' + requirement + " }]\n"
        )
        out = StringIO()
        with (
            patch.object(update, "runs_from_uvx_cache", return_value=False),
            patch.object(update.sys, "prefix", prefix.name),
            patch.object(update.metadata, "version", return_value=version),
            patch.object(
                update,
                "latest_release",
                return_value=latest and Version(latest),
            ),
            patch.object(update.shutil, "which", return_value="/usr/bin/uv"),
            patch.object(update.subprocess, "run") as run,
            redirect_stdout(out),
        ):
            run.return_value.returncode = 0
            upgraded = update.upgrade()
        return upgraded, run, out.getvalue()

    def test_uv_tool_installation_is_upgraded_and_failures_stop_the_update(self):
        from all_abt_ntu.cli import update

        extras = 'extras = ["cli", "mcp", "personal"]'
        upgraded, run, output = self.installed(extras)
        self.assertTrue(upgraded)
        run.assert_called_once_with(
            ["/usr/bin/uv", "tool", "upgrade", "all-abt-ntu"], check=False
        )
        self.assertIn("Upgrading all-abt-ntu 0.1.0b5 to 0.1.0b6", output)
        # A range that admits the release, and PyPI out of reach, still go to uv.
        self.assertTrue(self.installed('specifier = ">=0.1.0b1"')[0])
        self.assertTrue(self.installed(extras, latest=None)[0])
        with (
            tempfile.TemporaryDirectory() as prefix,
            patch.object(update, "runs_from_uvx_cache", return_value=False),
            patch.object(update.sys, "prefix", prefix),
            patch.object(update, "latest_release", return_value=None),
            patch.object(update.shutil, "which", return_value="/usr/bin/uv"),
            patch.object(update.subprocess, "run") as failing,
            redirect_stdout(StringIO()),
        ):
            (Path(prefix) / "uv-receipt.toml").write_text("[tool]\n")
            failing.return_value.returncode = 2
            with self.assertRaisesRegex(ConfigError, "could not upgrade"):
                update.upgrade()

    def test_an_installed_latest_release_is_not_resolved_again(self):
        upgraded, run, output = self.installed("", latest="0.1.0b5")
        self.assertFalse(upgraded)
        run.assert_not_called()
        self.assertIn("all-abt-ntu 0.1.0b5 is up to date", output)
        upgraded, run, output = self.installed(
            'git = "https://example.invalid/all-abt-ntu.git"', latest="0.1.0b4"
        )
        self.assertFalse(upgraded)
        run.assert_not_called()
        self.assertIn("newer than the latest release, 0.1.0b4", output)

    def test_a_git_or_pinned_copy_is_told_how_to_install_the_release(self):
        for requirement, source in (
            (
                'extras = ["cli", "mcp", "personal"], '
                'git = "https://example.invalid/all-abt-ntu.git?rev=87f90f3"',
                "from Git",
            ),
            ('extras = ["cli"], specifier = "==0.1.0b5"', "pinned version ==0.1.0b5"),
            ('directory = "/home/me/all-abt-ntu", editable = true', "local directory"),
        ):
            with self.subTest(source):
                upgraded, run, output = self.installed(requirement)
                self.assertFalse(upgraded)
                run.assert_not_called()
                self.assertIn("Release 0.1.0b6 is available", output)
                self.assertIn(source, output)
                self.assertIn("uv tool install --force", output)
        output = self.installed(
            'extras = ["cli", "mcp", "personal"], git = "https://example.invalid/x.git"'
        )[2]
        self.assertIn(
            "`uv tool install --force --python '>=3.10,<3.15' 'all-abt-ntu[cli,mcp,personal]@latest'`",
            output,
        )
        output = self.installed('git = "https://example.invalid/x.git"', latest=None)[2]
        self.assertIn("Could not check PyPI", output)
        self.assertIn("`uv tool install --force all-abt-ntu@latest`", output)

    def test_latest_release_prefers_final_releases_and_skips_yanked_files(self):
        from all_abt_ntu.cli import update

        def latest(releases):
            response = Mock()
            response.json.return_value = {"releases": releases}
            with patch("httpx.get", return_value=response) as get:
                found = update.latest_release()
            self.assertEqual(get.call_args.args, (update.RELEASES,))
            return found and str(found)

        upload = {"yanked": False}
        self.assertEqual(
            latest(
                {
                    "0.1.0b4": [upload],
                    "0.1.0b5": [{"yanked": True}],
                    "0.1.0b6": [],
                    "not a version": [upload],
                }
            ),
            "0.1.0b4",
        )
        self.assertEqual(
            latest({"0.1.0": [upload], "0.2.0b1": [upload], "0.1.0b9": [upload]}),
            "0.1.0",
        )
        self.assertIsNone(latest({}))
        self.assertIsNone(latest({"0.1.0": "unexpected"}))
        import httpx

        with patch("httpx.get", side_effect=httpx.ConnectError("offline")):
            self.assertIsNone(update.latest_release())

    def test_review_runs_in_the_upgraded_installation(self):
        from all_abt_ntu.cli import update

        with (
            patch.object(update, "upgrade", return_value=True),
            patch.object(
                update, "mcp_launch_command", return_value=["/opt/bin/ntu", "mcp"]
            ),
            patch.object(update.subprocess, "run") as run,
            patch("all_abt_ntu.cli.tools.commands.review_new_tools") as review,
            patch("sys.argv", ["ntu", "update", "--profile", "personal"]),
        ):
            run.return_value.returncode = 0
            with self.assertRaises(SystemExit) as stopped:
                main()
        self.assertEqual(stopped.exception.code, 0)
        run.assert_called_once_with(
            ["/opt/bin/ntu", "update", "--no-upgrade", "--profile", "personal"],
            check=False,
        )
        review.assert_not_called()


if __name__ == "__main__":
    unittest.main()
