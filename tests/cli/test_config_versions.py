"""Saved settings keep working when another version of the package wrote them."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from all_abt_ntu.cli.cli import main
from all_abt_ntu.cli.config import (
    ConfigError,
    config_path,
    load_config,
    notice,
    save_config,
    service_environment,
)


class ConfigVersionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(
            os.environ, {"XDG_CONFIG_HOME": directory.name, "APPDATA": directory.name}
        )
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("NTULEARN_HEADLESS", "NTULEARN_TIMEOUT_SECONDS"):
            os.environ.pop(name, None)
        notice.cache_clear()
        self.addCleanup(notice.cache_clear)

    def write(self, data):
        config_path().parent.mkdir(parents=True, exist_ok=True)
        config_path().write_text(json.dumps(data), encoding="utf-8")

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

    def test_settings_of_another_version_are_ignored_kept_and_removable(self):
        env = {
            "ntulearn": {"headless": False, "gone": 1},
            "canvas": {"api_token": "synthetic"},
        }
        self.write({"env": env})
        errors = StringIO()
        with redirect_stderr(errors), service_environment() as settings:
            self.assertEqual(settings["NTULEARN_HEADLESS"], "false")
            load_config()
        self.assertEqual(errors.getvalue().count("ntu config unset ntulearn.gone"), 1)
        self.assertIn("canvas.api_token", errors.getvalue())
        self.assertNotIn("synthetic", errors.getvalue())

        code, out, _ = self.call("config", "list")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["ntulearn"], env["ntulearn"])
        self.assertEqual(json.loads(out)["canvas"], {"api_token": "[hidden]"})
        self.assertEqual(self.call("mcp", "tools", "disable", "news")[0], 0)
        self.assertEqual(self.saved()["env"], env)
        self.assertEqual(self.call("config", "unset", "ntulearn.gone")[0], 0)
        self.assertEqual(self.call("config", "unset", "canvas.api_token")[0], 0)
        self.assertEqual(self.saved()["env"], {"ntulearn": {"headless": False}})
        # A mistyped name is still refused when it is set.
        code, _, err = self.call("config", "set", "ntulearn.gone", "1")
        self.assertEqual(code, 1)
        self.assertIn("Unknown setting ntulearn.gone", err)

    def test_an_invalid_setting_is_refused_with_the_command_that_corrects_it(self):
        env = {"ntulearn": {"timeout_seconds": 500, "headless": "no"}}
        self.write({"env": env})
        with self.assertRaisesRegex(
            ConfigError,
            r"Use a number, 1 to 120\. .*`ntu config unset ntulearn.timeout_seconds`",
        ):
            load_config(validate_mcp=False)
        self.assertEqual(self.call("config", "list")[0], 0)
        # Each can be corrected while the other is still invalid.
        code, _, err = self.call("config", "set", "ntulearn.timeout_seconds", "60")
        self.assertEqual((code, err), (0, ""))
        with self.assertRaisesRegex(ConfigError, "Use true or false"):
            load_config()
        self.assertEqual(self.call("config", "unset", "ntulearn.headless")[0], 0)
        self.assertEqual(load_config()["env"], {"ntulearn": {"timeout_seconds": 60.0}})

    def test_a_newer_layout_is_refused_and_left_alone(self):
        self.write({"version": 2, "profile": "personal"})
        before = config_path().read_text(encoding="utf-8")
        for args in (
            ("config", "set", "ntulearn.headless", "false"),
            ("config", "unset", "ntulearn.headless"),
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
        self.write({"version": 1})
        self.assertEqual(load_config()["profile"], "public")

    def test_an_invalid_tool_selection_is_refused_by_name(self):
        for data, name in (
            ({"profile": "team"}, "profile"),
            ({"tools": []}, "tools"),
            ({"tools": {"write": "false"}}, "tools.write"),
            ({"tools": {"disabled": "news_search"}}, "tools.disabled"),
            ({"tools": {"enabled": [""]}}, "tools.enabled"),
            ({"tools": {"enabled": ["a"], "disabled": ["a"]}}, "tools.enabled, which"),
            ({"tools": {"families": []}}, "tools.families"),
            ({"tools": {"families": {"disabled": [1]}}}, "tools.families.disabled"),
            ({"tools": {"known": "all"}}, "tools.known"),
        ):
            with self.subTest(name):
                self.write(data)
                with self.assertRaisesRegex(ConfigError, f"Invalid {name} "):
                    load_config()

    def test_an_unknown_tool_key_is_named(self):
        self.write({"tools": {"writes": False, "families": {"disable": ["news"]}}})
        errors = StringIO()
        with redirect_stderr(errors):
            load_config()
        self.assertIn("Ignoring tools.writes ", errors.getvalue())
        self.assertIn("Ignoring tools.families.disable ", errors.getvalue())

    def test_files_saved_by_earlier_betas_still_apply(self):
        families = {"disabled": ["drntu"], "enabled": ["news"]}
        beta_1 = {
            "env": {"ntulearn": {"headless": False}},
            "profile": "public",
            "tools": {
                "disabled": ["mazemap_list_campuses"],
                "enabled": ["news_search"],
                "families": families,
            },
        }
        beta_8 = json.loads(json.dumps(beta_1))
        beta_8["profile"] = "personal"
        beta_8["tools"] |= {"write": False, "known": ["news_search", "drntu_browse"]}
        from all_abt_ntu.cli.tools.commands import effective_disabled

        catalogue = [
            SimpleNamespace(
                name=name, annotations=SimpleNamespace(read_only_hint=read_only)
            )
            for name, read_only in (
                ("news_search", True),
                ("drntu_browse", True),
                ("mazemap_list_campuses", True),
                ("outlook_send_message", False),
            )
        ]
        off = {"drntu_browse", "mazemap_list_campuses"}
        for data, disabled in (
            (beta_1, off),
            (beta_8, off | {"outlook_send_message"}),
        ):
            with self.subTest(profile=data["profile"]):
                self.write(data)
                errors = StringIO()
                with redirect_stderr(errors):
                    config = load_config()
                self.assertEqual(errors.getvalue(), "")
                self.assertEqual(
                    effective_disabled(config, config["profile"], catalogue), disabled
                )
                save_config(config)
                self.assertEqual(
                    self.saved()["tools"]["families"], {"disabled": ["drntu"]}
                )


if __name__ == "__main__":
    unittest.main()
