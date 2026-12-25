"""The saved configuration stays readable, and stays strict, across versions."""

import json
import os
import re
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
    former_config_path,
    load_config,
    notice,
    service_environment,
    tool_profile,
)
from all_abt_ntu.shared.settings import FORMER_VARIABLES, setting_value

GUIDE = Path(__file__).parents[2] / "docs" / "mcp" / "configuration.md"


def tool(name, *, read_only=True):
    return SimpleNamespace(
        name=name,
        description="",
        annotations=SimpleNamespace(read_only_hint=read_only),
    )


CATALOGUE = [
    tool("news_search"),
    tool("outlook_list_inbox"),
    tool("outlook_send_message", read_only=False),
]


class ConfigTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(
            os.environ,
            dict.fromkeys(
                ("XDG_CONFIG_HOME", "APPDATA", "XDG_STATE_HOME", "LOCALAPPDATA"),
                directory.name,
            ),
        )
        environment.start()
        self.addCleanup(environment.stop)
        for name in (
            *FORMER_VARIABLES,
            "NTU_BROWSER_HEADLESS",
            "NTULEARN_TIMEOUT_SECONDS",
        ):
            os.environ.pop(name, None)
        notice.cache_clear()
        self.addCleanup(notice.cache_clear)

    def write(self, data, path=None):
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def saved(self):
        return json.loads(config_path().read_text(encoding="utf-8"))

    def call(self, *args):
        """Run a command and return its exit code, output and messages."""
        out, err = StringIO(), StringIO()
        code = 0
        with (
            patch("sys.argv", ["ntu", *args]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            try:
                main()
            except SystemExit as error:
                code = error.code
        return code or 0, out.getvalue(), " ".join(err.getvalue().split())

    def start(self, *args):
        """Start the MCP server; return its messages, catalogue and tools, if any."""
        with patch("all_abt_ntu.server.main") as run:
            code, _, err = self.call("mcp", *args)
            if not run.called:
                self.assertEqual(code, 1)
                return err, None, None
            errors = StringIO()
            with redirect_stderr(errors):
                off = run.call_args.kwargs["select_disabled_tools"](CATALOGUE)
        on = {item.name for item in CATALOGUE} - off
        return err + errors.getvalue(), run.call_args.args[0], on


class ConfigVersionTests(ConfigTestCase):
    def test_settings_of_another_version_are_ignored_kept_and_removable(self):
        settings = {
            "browser": {"headless": False, "gone": 1},
            "canvas": {"api_token": "synthetic"},
        }
        self.write({"settings": settings})
        errors = StringIO()
        with redirect_stderr(errors), service_environment() as resolved:
            self.assertEqual(resolved["NTU_BROWSER_HEADLESS"], "false")
            load_config()
        self.assertEqual(errors.getvalue().count("ntu config unset browser.gone"), 1)
        self.assertIn("canvas.api_token", errors.getvalue())
        self.assertNotIn("synthetic", errors.getvalue())

        code, out, _ = self.call("config", "list")
        self.assertEqual(code, 0)
        listed = json.loads(out)["settings"]
        self.assertEqual(listed["browser"], settings["browser"])
        self.assertEqual(listed["canvas"], {"api_token": "[hidden]"})
        self.assertEqual(self.call("mcp", "tools", "disable", "news")[0], 0)
        self.assertEqual(self.saved()["settings"], settings)
        self.assertEqual(self.call("config", "unset", "browser.gone")[0], 0)
        self.assertEqual(self.call("config", "unset", "canvas.api_token")[0], 0)
        self.assertEqual(self.saved()["settings"], {"browser": {"headless": False}})
        # A mistyped name is still refused when it is set.
        code, _, err = self.call("config", "set", "browser.gone", "1")
        self.assertEqual(code, 1)
        self.assertIn("Unknown setting browser.gone", err)

    def test_an_invalid_setting_is_refused_with_the_command_that_corrects_it(self):
        self.write(
            {
                "settings": {
                    "ntulearn": {"timeout_seconds": 500},
                    "browser": {"headless": "no"},
                }
            }
        )
        with self.assertRaisesRegex(
            ConfigError,
            r"Use a number, 1 to 120\. .*`ntu config unset ntulearn.timeout_seconds`",
        ):
            load_config()
        self.assertEqual(self.call("config", "list")[0], 0)
        # Each can be corrected while the other is still invalid.
        code, _, err = self.call("config", "set", "ntulearn.timeout_seconds", "60")
        self.assertEqual((code, err), (0, ""))
        with self.assertRaisesRegex(ConfigError, "Use true or false"):
            load_config()
        self.assertEqual(self.call("config", "unset", "browser.headless")[0], 0)
        self.assertEqual(
            load_config()["settings"], {"ntulearn": {"timeout_seconds": 60.0}}
        )

    def test_a_newer_layout_is_refused_and_left_alone(self):
        self.write({"version": 2, "default_profile": "personal"})
        before = config_path().read_text(encoding="utf-8")
        for args in (
            ("config", "set", "browser.headless", "false"),
            ("config", "unset", "browser.headless"),
            ("mcp", "tools", "disable", "news"),
            ("mcp",),
        ):
            with self.subTest(args), patch("all_abt_ntu.server.main") as run:
                code, _, err = self.call(*args)
                self.assertEqual(code, 1)
                self.assertIn("newer version of all-abt-ntu", err)
                run.assert_not_called()
        self.assertEqual(config_path().read_text(encoding="utf-8"), before)
        for version in (0, "1", True, None):
            with self.subTest(version=version):
                self.write({"version": version})
                with self.assertRaisesRegex(ConfigError, "Invalid version"):
                    load_config()
        # A file written by hand can leave it out.
        self.write({})
        self.assertEqual(tool_profile(load_config()).name, "public")

    def test_a_malformed_file_is_refused_by_name(self):
        for data, name in (
            ({"profiles": []}, "profiles"),
            ({"settings": {"ntulearn": 1}}, "settings"),
            ({"environment": []}, "environment"),
            ({"default_profile": 1}, "default_profile"),
            ({"profiles": {"public": []}}, "profiles.public"),
            (
                {"default_profile": "personal", "profiles": {"personal": None}},
                "profiles.personal",
            ),
            ({"profiles": {"public": {"tools": ["news"]}}}, "profiles.public.tools"),
            (
                {"profiles": {"public": {"tools": {"news": False}}}},
                "profiles.public.tools",
            ),
        ):
            with self.subTest(name):
                self.write(data)
                with self.assertRaisesRegex(ConfigError, f"Invalid {name} "):
                    tool_profile(load_config())

    def test_names_from_earlier_releases_reach_the_current_setting(self):
        for name in ("ntulearn.headless", "careeraxis.headless", "browser.headless"):
            with self.subTest(name):
                self.assertEqual(self.call("config", "set", name, "false")[0], 0)
                self.assertEqual(
                    self.saved()["settings"], {"browser": {"headless": False}}
                )
                self.assertEqual(self.call("config", "unset", name)[0], 0)
                self.assertNotIn("settings", self.saved())
        self.write({"settings": {"careeraxis": {"headless": False}}})
        self.assertEqual(load_config()["settings"], {"browser": {"headless": False}})
        self.call("config", "set", "other.EXAMPLE", "value")
        self.assertEqual(self.saved()["environment"], {"EXAMPLE": "value"})

    def test_former_environment_variables_apply_and_still_go_before_the_file(self):
        self.assertEqual(setting_value("NTU_BROWSER_HEADLESS", "true"), "true")
        for variables, expected in (
            ({"NTULEARN_HEADLESS": "false"}, "false"),
            ({"CAREERAXIS_HEADLESS": "false", "NTULEARN_HEADLESS": "true"}, "false"),
            ({"NTULEARN_HEADLESS": "false", "NTU_BROWSER_HEADLESS": "true"}, "true"),
        ):
            with self.subTest(variables), patch.dict(os.environ, variables):
                self.assertEqual(setting_value("NTU_BROWSER_HEADLESS", ""), expected)
        self.write({"settings": {"browser": {"headless": False}}})
        with patch.dict(os.environ, {"NTULEARN_HEADLESS": "true"}):
            with service_environment():
                self.assertEqual(setting_value("NTU_BROWSER_HEADLESS", ""), "true")
        # A setting in the file goes before a variable in the same file.
        self.write(
            {
                "settings": {"ntulearn": {"timeout_seconds": 60}},
                "environment": {
                    "NTULEARN_TIMEOUT_SECONDS": "90",
                    "CAREERAXIS_HEADLESS": "false",
                },
            }
        )
        with service_environment() as settings:
            self.assertEqual(settings["NTULEARN_TIMEOUT_SECONDS"], "60")
            self.assertEqual(settings["NTU_BROWSER_HEADLESS"], "false")

    def test_a_byte_order_mark_is_read_and_a_link_is_kept(self):
        kept = config_path().parent / "dotfiles" / "ntu.json"
        kept.parent.mkdir(parents=True)
        kept.write_text('{"default_profile": "personal"}', encoding="utf-8-sig")
        try:
            config_path().symlink_to(kept)
        except OSError:
            self.skipTest("Links need a permission here")
        self.assertEqual(
            self.call("config", "set", "browser.idle_seconds", "300")[0], 0
        )
        self.assertTrue(config_path().is_symlink())
        self.assertEqual(
            json.loads(kept.read_text(encoding="utf-8")),
            {
                "default_profile": "personal",
                "settings": {"browser": {"idle_seconds": 300}},
            },
        )

    def test_the_documented_file_is_valid_and_matches_the_schema(self):
        import jsonschema

        from tests.interface import config_schema

        example = json.loads(
            re.search(r"```json\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)[1]
        )
        schema = config_schema()
        jsonschema.Draft7Validator.check_schema(schema)
        validator = jsonschema.Draft7Validator(schema)
        self.assertEqual(list(validator.iter_errors(example)), [])
        # The path in the guide is not absolute on Windows.
        example["settings"]["onestop"]["upload_dir"] = str(config_path().parent)
        self.write(example)
        errors = StringIO()
        with redirect_stderr(errors):
            config = load_config()
            for name in example["profiles"]:
                tool_profile(config, name)
            tool_profile(config)
        self.assertEqual(errors.getvalue(), "")
        # What the commands write is valid too, and mistakes are not.
        config_path().unlink()
        self.call("config", "set", "tools.write", "false")
        self.call("mcp", "tools", "disable", "news")
        self.call("config", "set", "downloads.dir", str(config_path().parent))
        self.assertEqual(list(validator.iter_errors(self.saved())), [])
        for mistake in (
            {"profiles": {"personal": {"tools": {}}}},
            {"profiles": {"personal": {"access": "full", "tools": {"outlok": "off"}}}},
            {"settings": {"ntulearn": {"timeout_seconds": 500}}},
            {"env": {}},
        ):
            with self.subTest(mistake):
                self.assertFalse(validator.is_valid(mistake))


class ProfileTests(ConfigTestCase):
    def test_what_this_version_does_not_understand_is_the_strictest_choice(self):
        inbox = {"news_search", "outlook_list_inbox"}
        for saved, catalogue, on, message in (
            ({"access": "full"}, "personal", inbox | {"outlook_send_message"}, ""),
            ({"access": "read"}, "personal", inbox, ""),
            ({"access": "download"}, "public", None, "profiles.personal.access"),
            ({"acess": "read"}, "public", None, "profiles.personal.acess"),
            (
                {"access": "full", "tool": {"outlook": "off"}},
                "public",
                None,
                "This version does not have profiles.personal.tool,",
            ),
            (
                {"access": "full", "tools": {"outlook_send_message": "ask"}},
                "personal",
                inbox,
                'outlook_send_message in {path} is not "on" or "off"',
            ),
            (
                {"access": "full", "tools": {"outlok": "off"}},
                "personal",
                inbox | {"outlook_send_message"},
                "profiles.personal.tools.outlok in {path} does nothing",
            ),
        ):
            with self.subTest(saved):
                notice.cache_clear()
                self.write({"profiles": {"personal": saved}})
                errors, started, tools = self.start("--profile", "personal")
                self.assertEqual(started, catalogue)
                if on is not None:
                    self.assertEqual(tools, on)
                expected = message.replace("{path}", str(config_path()))
                self.assertIn(expected, " ".join(errors.split()))
                if not message:
                    self.assertEqual(errors, "")

    def test_the_public_profile_never_offers_personal_tools(self):
        self.write({"profiles": {"public": {"access": "full"}}})
        errors, started, _ = self.start()
        self.assertEqual(started, "public")
        self.assertIn('is not "public"', errors)
        code, _, err = self.call("config", "set", "profiles.public.access", "full")
        self.assertEqual(code, 1)
        self.assertIn("Use public for profiles.public.access", err)

    def test_a_named_profile_has_its_own_access_and_choices(self):
        self.call("config", "set", "profiles.chatgpt.access", "read")
        self.call("mcp", "--profile", "chatgpt", "tools", "disable", "news")
        self.assertEqual(
            self.start("--profile", "chatgpt"), ("", "personal", {"outlook_list_inbox"})
        )
        self.assertEqual(len(self.start("--profile", "personal")[2]), 3)
        self.assertIn(
            "Profile: chatgpt (read access)",
            self.call("mcp", "--profile", "chatgpt", "tools", "list")[1],
        )
        self.assertEqual(self.start()[1], "public")
        self.call("config", "set", "default_profile", "chatgpt")
        self.assertEqual(self.start()[2], {"outlook_list_inbox"})

        code, _, err = self.call("config", "unset", "profiles.chatgpt")
        self.assertEqual(code, 1)
        self.assertIn("is the default profile", err)
        self.call("config", "unset", "default_profile")
        self.assertEqual(self.call("config", "unset", "profiles.chatgpt")[0], 0)
        self.assertEqual(self.saved().keys(), {"$schema", "version"})

    def test_a_profile_that_was_never_saved_is_refused(self):
        for args in (
            ("mcp", "--profile", "chatgtp"),
            ("mcp", "--profile", "chatgtp", "tools", "list"),
            ("update", "--no-upgrade", "--profile", "chatgtp"),
            ("config", "set", "default_profile", "chatgtp"),
        ):
            with self.subTest(args), patch("all_abt_ntu.server.main") as run:
                code, _, err = self.call(*args)
                self.assertEqual(code, 1)
                self.assertIn("`ntu mcp --profile chatgtp setup`", err)
                run.assert_not_called()
        for name in ("a b", "-x", "../x"):
            with self.subTest(name):
                code, _, err = self.call(
                    "config", "set", "--", f"profiles.{name}.access", "read"
                )
                self.assertEqual(code, 1)
        for name in ("profiles.work", "profiles.work.tools.news", "profiles.work.x"):
            with self.subTest(name):
                self.assertEqual(self.call("config", "set", name, "read")[0], 1)
        self.assertFalse(config_path().exists())

    def test_what_a_later_version_added_to_a_profile_is_kept(self):
        self.write(
            {
                "profiles": {
                    "personal": {
                        "access": "download",
                        "account": "second",
                        "tools": {"outlook_send_message": "ask"},
                    }
                }
            }
        )
        self.assertEqual(
            self.call("mcp", "--profile", "personal", "tools", "disable", "news")[0], 0
        )
        self.assertEqual(
            self.saved()["profiles"]["personal"],
            {
                "access": "download",
                "account": "second",
                "tools": {"news": "off", "outlook_send_message": "ask"},
            },
        )

    def test_setup_creates_a_named_profile_without_changing_the_others(self):
        self.call("config", "set", "profiles.personal.access", "full")
        select, checkbox = Mock(), Mock()
        select.return_value.unsafe_ask.return_value = "read"
        checkbox.return_value.unsafe_ask.return_value = ["outlook"]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", select),
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=lambda kind: CATALOGUE[: 1 if kind == "public" else 3],
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch("all_abt_ntu.cli.tools.clients.configure_clients") as clients,
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={"credential_error": None, "credentials_configured": True},
            ),
            patch("sys.argv", ["ntu", "mcp", "--profile", "chatgpt", "setup"]),
            redirect_stdout(StringIO()) as out,
        ):
            out.isatty = lambda: True
            try:
                main()
            except SystemExit as error:
                self.assertFalse(error.code)
        self.assertEqual(select.call_args.kwargs["default"], "public")
        clients.assert_called_once_with("chatgpt")
        saved = self.saved()
        self.assertNotIn("default_profile", saved)
        self.assertEqual(
            saved["profiles"],
            {
                "personal": {"access": "full"},
                "chatgpt": {"access": "read", "tools": {"news": "off"}},
            },
        )


class FormerFileTests(ConfigTestCase):
    """0.1.0-beta.8 and earlier saved another layout in tools.json."""

    FORMER = {
        "profile": "personal",
        "tools": {
            "write": False,
            "enabled": [],
            "disabled": ["news_search"],
            "families": {"disabled": ["outlook"]},
            "known": ["news_search"],
        },
        "env": {"ntulearn": {"headless": False}},
    }

    def test_it_is_left_alone_and_its_choices_must_be_made_again(self):
        self.write(self.FORMER, former_config_path())
        before = former_config_path().read_bytes()
        errors, started, on = self.start()
        self.assertEqual((started, on), ("public", {item.name for item in CATALOGUE}))
        self.assertIn("is no longer read", errors)
        self.assertIn("configuration/#move-from-toolsjson", errors)
        # The defaults would turn on what was turned off, such as sending mail.
        for args in (
            ("mcp", "--profile", "personal"),
            ("mcp", "--profile", "personal", "tools", "list"),
            ("update", "--no-upgrade", "--profile", "personal"),
        ):
            with self.subTest(args), patch("all_abt_ntu.server.main") as run:
                code, _, err = self.call(*args)
                self.assertEqual(code, 1)
                self.assertIn("`ntu mcp --profile personal setup`", err)
                run.assert_not_called()
        # Another setting does not answer for the tools.
        self.call("config", "set", "browser.headless", "false")
        self.assertIsNone(self.start("--profile", "personal")[1])
        self.call("config", "set", "profiles.personal.access", "read")
        notice.cache_clear()
        self.assertEqual(
            self.start("--profile", "personal"),
            ("", "personal", {"news_search", "outlook_list_inbox"}),
        )
        self.assertEqual(former_config_path().read_bytes(), before)

    def test_it_is_refused_when_renamed_to_the_new_file(self):
        self.write(self.FORMER)
        for args in (("mcp",), ("config", "list"), ("mcp", "--profile", "personal")):
            with self.subTest(args), patch("all_abt_ntu.server.main") as run:
                code, _, err = self.call(*args)
                self.assertEqual(code, 1)
                self.assertIn("layout of an earlier version (env, profile, tools)", err)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
