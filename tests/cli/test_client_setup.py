import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from typer.testing import CliRunner

from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.cli.config import ConfigError
from all_abt_ntu.cli.tools import clients


class ClientSetupTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        environment = patch.dict(os.environ, {"XDG_CONFIG_HOME": self.directory.name})
        environment.start()
        self.addCleanup(environment.stop)

    def test_cached_tool_uses_uvx_even_with_a_launcher_file(self):
        cache = Path(self.directory.name) / "custom cache"
        prefix = cache / "archive-v12" / "temporary"
        launcher = prefix / "bin" / "ntu"
        launcher.parent.mkdir(parents=True)
        launcher.touch()
        (cache / "CACHEDIR.TAG").touch()
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.prefix", str(prefix)),
            patch(
                "all_abt_ntu.cli.tools.clients.sys.argv",
                [str(launcher), "mcp", "setup"],
            ),
        ):
            self.assertEqual(
                clients.mcp_launch_command(),
                [
                    "uvx",
                    "--python",
                    ">=3.10,<3.15",
                    "--from",
                    "all-abt-ntu[mcp,personal]@latest",
                    "ntu",
                    "mcp",
                ],
            )

    def test_installed_launcher_keeps_its_absolute_entrypoint(self):
        root = Path(self.directory.name)
        tool = root / "tools" / "all-abt-ntu"
        launcher = root / "user bin" / "ntu"
        launcher.parent.mkdir()
        launcher.touch()
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "linux"),
            patch("all_abt_ntu.cli.tools.clients.sys.prefix", str(tool)),
            patch(
                "all_abt_ntu.cli.tools.clients.sys.argv",
                [str(launcher), "mcp", "setup"],
            ),
        ):
            self.assertEqual(clients.mcp_launch_command(), [str(launcher), "mcp"])

    def test_windows_launcher_recovers_the_console_script_extension(self):
        launcher = Path(self.directory.name) / "ntu.exe"
        launcher.touch()
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "win32"),
            patch(
                "all_abt_ntu.cli.tools.clients.sys.argv",
                [str(launcher.with_suffix(""))],
            ),
        ):
            self.assertEqual(clients.mcp_launch_command(), [str(launcher), "mcp"])

    def test_bare_command_uses_the_current_environments_scripts_directory(self):
        scripts = Path(self.directory.name) / ".venv" / "bin"
        scripts.mkdir(parents=True)
        launcher = scripts / "ntu"
        launcher.touch()
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "linux"),
            patch("all_abt_ntu.cli.tools.clients.sys.argv", ["ntu", "mcp", "setup"]),
            patch(
                "all_abt_ntu.cli.tools.clients.sysconfig.get_path",
                return_value=str(scripts),
            ),
        ):
            self.assertEqual(clients.mcp_launch_command(), [str(launcher), "mcp"])

    def test_codex_linux_forwards_dbus_dynamically(self):
        missing = SimpleNamespace(returncode=1, stdout="", stderr="not found")
        success = SimpleNamespace(returncode=0, stdout="", stderr="")
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "linux"),
            patch.dict(
                os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/example/bus"}
            ),
            patch(
                "all_abt_ntu.cli.tools.clients.subprocess.run",
                side_effect=[missing, success],
            ) as run,
            patch(
                "all_abt_ntu.cli.tools.clients.configure_codex_forwarding"
            ) as forwarding,
        ):
            clients.register_command("codex", clients.UVX_COMMAND)
        command = run.call_args.args[0]
        self.assertNotIn("--env", command)
        self.assertEqual(command[command.index("--") + 1 :], clients.UVX_COMMAND)
        forwarding.assert_called_once_with()

    def test_claude_does_not_receive_dbus(self):
        missing = SimpleNamespace(returncode=1, stdout="", stderr="not found")
        success = SimpleNamespace(returncode=0, stdout="", stderr="")
        launcher = [str(Path(self.directory.name) / "user bin" / "ntu"), "mcp"]
        with patch(
            "all_abt_ntu.cli.tools.clients.subprocess.run",
            side_effect=[missing, success],
        ) as run:
            clients.register_command("claude", launcher)
        command = run.call_args.args[0]
        self.assertIn("--scope", command)
        self.assertNotIn("--env", command)
        self.assertEqual(command[command.index("--") + 1 :], launcher)

    def test_codex_forwarding_preserves_config_and_does_not_freeze_bus_address(self):
        import tomlkit

        path = Path(self.directory.name) / "config.toml"
        path.write_text(
            '# keep this comment\nmodel = "example"\n'
            '[mcp_servers.all-abt-ntu-mcp]\ncommand = "uvx"\n'
            'env_vars = ["EXISTING"]\n',
            encoding="utf-8",
        )
        with (
            patch.dict(
                os.environ,
                {
                    "CODEX_HOME": self.directory.name,
                    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/example/session-a",
                },
            ),
        ):
            clients.configure_codex_forwarding()
        written = path.read_text(encoding="utf-8")
        config = tomlkit.parse(written)
        server = config["mcp_servers"][clients.NAME]
        self.assertIn("# keep this comment", written)
        self.assertEqual(config["model"], "example")
        self.assertNotIn("/example/session-a", written)
        self.assertEqual(
            list(server["env_vars"]),
            ["EXISTING", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"],
        )
        self.assertEqual(server["startup_timeout_sec"], 120)
        self.assertEqual(server["tool_timeout_sec"], 240)

    def test_codex_forwarding_rejects_invalid_config_without_overwriting(self):
        path = Path(self.directory.name) / "config.toml"
        path.write_text("invalid = [", encoding="utf-8")
        with (
            patch.dict(os.environ, {"CODEX_HOME": self.directory.name}),
            self.assertRaises(ConfigError),
        ):
            clients.configure_codex_forwarding()
        self.assertEqual(path.read_text(encoding="utf-8"), "invalid = [")

    def test_windows_batch_launchers_receive_a_quoted_version_range(self):
        shim = r"C:\Users\A Student\npm\codex.CMD"
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "win32"),
            patch("all_abt_ntu.cli.tools.clients.shutil.which") as which,
        ):
            which.return_value = shim
            self.assertEqual(
                clients.client_command("codex", "mcp", "add", "--", ">=3.10,<3.15"),
                f'"{shim}" "mcp" "add" "--" ">=3.10,<3.15"',
            )
            which.return_value = r"C:\bin\claude.exe"
            self.assertEqual(
                clients.client_command("claude", "mcp", "list"),
                [r"C:\bin\claude.exe", "mcp", "list"],
            )
            which.return_value = None
            self.assertEqual(clients.client_command("codex", "mcp"), ["codex", "mcp"])

    @unittest.skipUnless(sys.platform == "win32", "Runs a Windows batch file")
    def test_windows_runs_an_npm_style_launcher(self):
        folder = Path(self.directory.name) / "npm folder"
        folder.mkdir()
        script = folder / "echo.py"
        script.write_text("import json, sys; print(json.dumps(sys.argv[1:]))")
        (folder / "codex.cmd").write_text(
            f'@ECHO off\r\n"{sys.executable}" "{script}" %*\r\n'
        )
        path = os.pathsep.join([str(folder), os.environ["PATH"]])
        with patch.dict(os.environ, {"PATH": path}):
            command = clients.client_command("codex", "--", *clients.UVX_COMMAND)
            result = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), ["--", *clients.UVX_COMMAND])

    def test_existing_codex_requires_confirmation(self):
        existing = SimpleNamespace(returncode=0, stdout="", stderr="")
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = False
        with (
            patch(
                "all_abt_ntu.cli.tools.clients.subprocess.run", return_value=existing
            ) as run,
            patch("questionary.confirm", dialog),
        ):
            clients.register_command("codex", clients.UVX_COMMAND)
        self.assertEqual(run.call_count, 1)

    def test_opencode_preserves_other_settings_and_is_repeatable(self):
        path = Path(self.directory.name) / "opencode" / "opencode.json"
        path.parent.mkdir()
        path.write_text(
            json.dumps({"model": "example", "mcp": {"other": {"type": "local"}}})
        )
        launcher = [str(Path(self.directory.name) / "user bin" / "ntu"), "mcp"]
        clients.register_opencode(launcher)
        data = json.loads(path.read_text())
        self.assertEqual(data["model"], "example")
        self.assertIn("other", data["mcp"])
        self.assertEqual(data["mcp"][clients.NAME]["command"], launcher)
        clients.register_opencode(launcher)

    def test_opencode_jsonc_preserves_comments_and_other_servers(self):
        directory = Path(self.directory.name) / "opencode"
        directory.mkdir()
        jsonc = directory / "opencode.jsonc"
        jsonc.write_text("""{
  // model comment
  "model": "https://example.test/model",
  "mcp": {
    "other": {"type": "local"}, // server comment
  },
}
""")
        clients.register_opencode(clients.UVX_COMMAND)
        from json5.loader import loads

        content = jsonc.read_text()
        self.assertIn("// model comment", content)
        self.assertIn("// server comment", content)
        data = loads(content)
        self.assertEqual(data["model"], "https://example.test/model")
        self.assertIn("other", data["mcp"])
        self.assertEqual(data["mcp"][clients.NAME]["command"], clients.UVX_COMMAND)
        clients.register_opencode(clients.UVX_COMMAND)
        self.assertEqual(jsonc.read_text(), content)

    def test_opencode_jsonc_replace_requires_confirmation(self):
        directory = Path(self.directory.name) / "opencode"
        directory.mkdir()
        path = directory / "opencode.jsonc"
        original = '{ /* keep */ "mcp": {"all-abt-ntu-mcp": {"type":"local"}} }'
        path.write_text(original)
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = False
        with patch("questionary.confirm", dialog):
            clients.register_opencode(clients.UVX_COMMAND)
        self.assertEqual(path.read_text(), original)
        dialog.return_value.unsafe_ask.return_value = True
        with patch("questionary.confirm", dialog):
            clients.register_opencode(clients.UVX_COMMAND)
        self.assertIn("/* keep */", path.read_text())
        from json5.loader import loads

        self.assertEqual(
            loads(path.read_text())["mcp"][clients.NAME]["command"], clients.UVX_COMMAND
        )

    def test_opencode_jsonc_without_mcp_preserves_comments(self):
        directory = Path(self.directory.name) / "opencode"
        directory.mkdir()
        path = directory / "opencode.jsonc"
        path.write_text('{ // keep\n model: "example",\n}')
        clients.register_opencode(clients.UVX_COMMAND)
        from json5.loader import loads

        content = path.read_text()
        self.assertIn("// keep", content)
        self.assertEqual(
            loads(content)["mcp"][clients.NAME]["command"], clients.UVX_COMMAND
        )

    def test_opencode_invalid_and_conflicting_configs_are_not_overwritten(self):
        directory = Path(self.directory.name) / "opencode"
        directory.mkdir()
        jsonc = directory / "opencode.jsonc"
        jsonc.write_text('{ /* keep */ "mcp": {} }')
        path = directory / "opencode.json"
        path.write_text("{broken")
        with self.assertRaises(ConfigError):
            clients.register_opencode(clients.UVX_COMMAND)
        self.assertIn("/* keep */", jsonc.read_text())
        self.assertEqual(path.read_text(), "{broken")
        jsonc.unlink()
        with self.assertRaises(ConfigError):
            clients.register_opencode(clients.UVX_COMMAND)
        self.assertEqual(path.read_text(), "{broken")

    def desktop_config(self):
        path = Path(self.directory.name) / "Claude" / "claude_desktop_config.json"
        patcher = patch(
            "all_abt_ntu.cli.tools.clients.claude_desktop_config_path",
            return_value=path,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return path

    def test_claude_desktop_config_paths_follow_platform(self):
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "darwin"),
            patch("pathlib.Path.home", return_value=Path("/home/example")),
        ):
            self.assertEqual(
                clients.claude_desktop_config_path(),
                Path(
                    "/home/example/Library/Application Support/Claude/"
                    "claude_desktop_config.json"
                ),
            )
        with (
            patch("all_abt_ntu.cli.tools.clients.sys.platform", "win32"),
            patch.dict(os.environ, {"APPDATA": self.directory.name}),
        ):
            self.assertEqual(
                clients.claude_desktop_config_path(),
                Path(self.directory.name) / "Claude" / "claude_desktop_config.json",
            )
        with patch("all_abt_ntu.cli.tools.clients.sys.platform", "linux"):
            self.assertEqual(
                clients.claude_desktop_config_path(),
                Path(self.directory.name) / "Claude" / "claude_desktop_config.json",
            )
        with patch("all_abt_ntu.cli.tools.clients.sys.platform", "freebsd14"):
            self.assertIsNone(clients.claude_desktop_config_path())

    def test_claude_desktop_preserves_other_settings_and_is_repeatable(self):
        path = self.desktop_config()
        path.parent.mkdir()
        path.write_text(
            json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}})
        )
        launcher = [str(Path(self.directory.name) / "user bin" / "ntu"), "mcp"]
        clients.register_claude_desktop(launcher)
        data = json.loads(path.read_text())
        self.assertEqual(data["theme"], "dark")
        self.assertIn("other", data["mcpServers"])
        self.assertEqual(
            data["mcpServers"][clients.NAME],
            {"command": launcher[0], "args": ["mcp"]},
        )
        content = path.read_text()
        dialog = Mock()
        with patch("questionary.confirm", dialog):
            clients.register_claude_desktop(launcher)
        dialog.assert_not_called()
        self.assertEqual(path.read_text(), content)

    def test_claude_desktop_creates_missing_config(self):
        path = self.desktop_config()
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        clients.register_claude_desktop(launcher)
        self.assertEqual(
            json.loads(path.read_text()),
            {"mcpServers": {clients.NAME: {"command": launcher[0], "args": ["mcp"]}}},
        )

    def test_claude_desktop_records_absolute_uvx(self):
        path = self.desktop_config()
        uvx = str(Path(self.directory.name) / "bin" / "uvx")
        with patch("all_abt_ntu.cli.tools.clients.shutil.which", return_value=uvx):
            clients.register_claude_desktop(clients.UVX_COMMAND)
        entry = json.loads(path.read_text())["mcpServers"][clients.NAME]
        self.assertEqual(entry, {"command": uvx, "args": clients.UVX_COMMAND[1:]})

    def test_claude_desktop_missing_uvx_is_reported_without_writing(self):
        path = self.desktop_config()
        with (
            patch("all_abt_ntu.cli.tools.clients.shutil.which", return_value=None),
            self.assertRaisesRegex(ConfigError, "Could not find uvx"),
        ):
            clients.register_claude_desktop(clients.UVX_COMMAND)
        self.assertFalse(path.exists())

    def test_claude_desktop_replace_requires_confirmation(self):
        path = self.desktop_config()
        path.parent.mkdir()
        original = json.dumps({"mcpServers": {clients.NAME: {"command": "old"}}})
        path.write_text(original)
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = False
        with patch("questionary.confirm", dialog):
            clients.register_claude_desktop(launcher)
        self.assertEqual(path.read_text(), original)
        dialog.return_value.unsafe_ask.return_value = True
        with patch("questionary.confirm", dialog):
            clients.register_claude_desktop(launcher)
        self.assertEqual(
            json.loads(path.read_text())["mcpServers"][clients.NAME]["command"],
            launcher[0],
        )

    def test_claude_desktop_invalid_config_is_not_overwritten(self):
        path = self.desktop_config()
        path.parent.mkdir()
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        for original in ("{broken", '{"mcpServers": []}'):
            path.write_text(original)
            with self.assertRaisesRegex(ConfigError, "Claude Desktop"):
                clients.register_claude_desktop(launcher)
            self.assertEqual(path.read_text(), original)

    def test_claude_desktop_is_offered_only_where_it_exists(self):
        for location, offered in ((None, False), (Path("config.json"), True)):
            dialog = Mock()
            dialog.return_value.unsafe_ask.return_value = []
            with (
                patch("questionary.checkbox", dialog),
                patch(
                    "all_abt_ntu.cli.tools.clients.claude_desktop_config_path",
                    return_value=location,
                ),
            ):
                clients.configure_clients()
            values = [choice.value for choice in dialog.call_args.kwargs["choices"]]
            self.assertEqual("claude-desktop" in values, offered)

    def test_selection_configures_claude_desktop(self):
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = ["claude-desktop"]
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        with (
            patch("questionary.checkbox", dialog),
            patch(
                "all_abt_ntu.cli.tools.clients.mcp_launch_command",
                return_value=launcher,
            ),
            patch("all_abt_ntu.cli.tools.clients.register_command") as command,
            patch("all_abt_ntu.cli.tools.clients.register_claude_desktop") as desktop,
        ):
            clients.configure_clients()
        command.assert_not_called()
        desktop.assert_called_once_with(launcher)

    def test_selection_configures_requested_clients(self):
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = ["codex", "claude", "opencode"]
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        with (
            patch("questionary.checkbox", dialog),
            patch(
                "all_abt_ntu.cli.tools.clients.mcp_launch_command",
                return_value=launcher,
            ) as select_launcher,
            patch("all_abt_ntu.cli.tools.clients.register_command") as command,
            patch("all_abt_ntu.cli.tools.clients.register_opencode") as opencode,
        ):
            clients.configure_clients()
        select_launcher.assert_called_once_with()
        self.assertEqual(
            [call.args for call in command.call_args_list],
            [("codex", launcher), ("claude", launcher)],
        )
        opencode.assert_called_once_with(launcher)

    def test_a_named_profile_is_started_by_the_clients_chosen_for_it(self):
        launcher = [str(Path(self.directory.name) / "ntu"), "mcp"]
        for profile, options in (
            (None, []),
            ("personal", []),
            ("chatgpt", ["--profile", "chatgpt"]),
        ):
            dialog = Mock()
            dialog.return_value.unsafe_ask.return_value = ["opencode"]
            with (
                self.subTest(profile),
                patch("all_abt_ntu.cli.tools.commands.setup", return_value=False),
                patch("questionary.checkbox", dialog),
                patch(
                    "all_abt_ntu.cli.tools.clients.mcp_launch_command",
                    return_value=launcher,
                ),
                patch("all_abt_ntu.cli.tools.clients.register_opencode") as register,
            ):
                selected = ["--profile", profile] if profile else []
                result = CliRunner().invoke(create_app(), ["mcp", *selected, "setup"])
                self.assertEqual(result.exit_code, 0, result.output)
                register.assert_called_once_with([*launcher, *options])

    def test_partial_failure_reports_error_after_other_clients(self):
        dialog = Mock()
        dialog.return_value.unsafe_ask.return_value = ["codex", "opencode"]
        with (
            patch("questionary.checkbox", dialog),
            patch(
                "all_abt_ntu.cli.tools.clients.mcp_launch_command",
                return_value=clients.UVX_COMMAND,
            ),
            patch(
                "all_abt_ntu.cli.tools.clients.register_command",
                side_effect=ConfigError("missing client"),
            ),
            patch("all_abt_ntu.cli.tools.clients.register_opencode") as opencode,
            self.assertRaisesRegex(ConfigError, "missing client"),
        ):
            clients.configure_clients()
        opencode.assert_called_once_with(clients.UVX_COMMAND)
