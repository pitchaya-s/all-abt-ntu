import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from all_abt_ntu.cli.cli import main
from all_abt_ntu.cli.config import config_path, load_config, save_config


def catalogue(names):
    """Stand in for the server's tool list, given the names for each profile."""
    return lambda profile: [
        SimpleNamespace(name=name, description="", annotations=None)
        for name in names(profile)
    ]


class ToolConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        environment = patch.dict(
            os.environ,
            {"XDG_CONFIG_HOME": self.directory.name, "APPDATA": self.directory.name},
        )
        environment.start()
        self.addCleanup(environment.stop)
        client_setup = patch("all_abt_ntu.cli.tools.clients.configure_clients")
        client_setup.start()
        self.addCleanup(client_setup.stop)

    def seed(self, profile, disabled, *, enabled=()):
        config = load_config()
        config["profile"] = profile
        config["tools"]["disabled"] = sorted(disabled)
        config["tools"]["enabled"] = sorted(enabled)
        save_config(config)

    def call(self, *args):
        out, err = StringIO(), StringIO()
        out.isatty = lambda: True
        err.isatty = lambda: True
        if not args:
            args = ("mcp",)
        elif args[0] in ("tools", "setup", "--profile"):
            args = ("mcp", *args)
        with (
            patch("sys.argv", ["ntu", *args]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            try:
                main()
            except SystemExit as error:
                if error.code != 0:
                    raise
        return out.getvalue()

    def test_enable_disable_and_list_persist(self):
        self.call("tools", "disable", "mazemap_list_campuses", "news_search")
        self.assertEqual(
            set(load_config()["tools"]["disabled"]),
            {"mazemap_list_campuses", "news_search"},
        )
        self.assertIn("[ ] mazemap_list_campuses", self.call("tools", "list", "--all"))
        self.call("tools", "enable", "mazemap_list_campuses")
        self.assertEqual(load_config()["tools"]["disabled"], ["news_search"])
        self.assertIn("[x] mazemap_list_campuses", self.call("tools", "list", "--all"))

    def test_invalid_name_does_not_modify_config(self):
        self.seed("public", {"news_search"})
        before = config_path().read_text()
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            self.call("tools", "disable", "not_a_real_tool")
        self.assertEqual(config_path().read_text(), before)

    def test_saved_profile_and_explicit_override_are_used(self):
        self.seed("personal", {"news_search"})
        with patch("all_abt_ntu.server.main") as run:
            self.call()
            self.assertEqual(run.call_args.args, ("personal",))
            select = run.call_args.kwargs["select_disabled_tools"]
            self.assertEqual(select([]), {"news_search"})
        with patch("all_abt_ntu.server.main") as run:
            self.call("--profile", "public")
            self.assertEqual(run.call_args.args, ("public",))
            select = run.call_args.kwargs["select_disabled_tools"]
            self.assertEqual(select([]), {"news_search"})

    def test_corrupt_config_fails_closed(self):
        path = config_path()
        path.parent.mkdir(parents=True)
        path.write_text("{broken", encoding="utf-8")
        with patch("all_abt_ntu.server.main") as run, self.assertRaises(SystemExit):
            self.call()
        run.assert_not_called()

    def test_setup_saves_and_cancel_preserves_previous_config(self):
        from unittest.mock import Mock

        self.seed("public", {"news_search"})
        radio = Mock()
        radio.return_value.unsafe_ask.return_value = "public"
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.return_value = ["news"]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(
                    lambda profile: ["news_search", "mazemap_list_campuses"]
                ),
            ),
        ):
            self.call("setup")
            self.assertEqual(
                {choice.value for choice in checkbox.call_args.kwargs["choices"]},
                {"news", "mazemap"},
            )
            profile_style = radio.call_args.kwargs["style"]
            for name in (
                "qmark",
                "answer",
                "pointer",
                "selected",
                "highlighted",
                "text",
            ):
                self.assertEqual(
                    profile_style.get_attrs_for_style_str(f"class:{name}").color,
                    "default",
                )
            family_style = checkbox.call_args.kwargs["style"]
            for name in ("text", "highlighted"):
                self.assertEqual(
                    family_style.get_attrs_for_style_str(f"class:{name}").color,
                    "a0a0a0",
                )
            selected = family_style.get_attrs_for_style_str("class:selected")
            self.assertEqual(selected.color, "ansigreen")
            self.assertTrue(selected.bold)
            self.assertFalse(selected.reverse)
            self.assertEqual(
                load_config()["tools"]["families"]["disabled"], ["mazemap"]
            )
            # Checking a family whose tools were all off turns them on.
            self.assertEqual(load_config()["tools"]["disabled"], [])
            checkbox.return_value.unsafe_ask.return_value = None
            with self.assertRaises(SystemExit):
                self.call("setup")
            self.assertEqual(
                load_config()["tools"]["families"]["disabled"], ["mazemap"]
            )

    def setup_with(self, *answers):
        """Run setup for the personal profile, answering each checkbox in turn."""
        from unittest.mock import Mock

        radio, checkbox = Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "personal"
        checkbox.return_value.unsafe_ask.side_effect = answers
        names = [
            "news_search",
            "outlook_list_inbox",
            "outlook_read_message",
            "outlook_send_message",
            "microsoft_auth_start",
        ]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(
                    lambda profile: names if profile == "personal" else names[:1]
                ),
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={"credential_error": None, "credentials_configured": True},
            ),
        ):
            self.call("setup")
        return [call.kwargs for call in checkbox.call_args_list]

    def test_right_arrow_on_a_family_chooses_its_tools(self):
        from all_abt_ntu.cli.tools.commands import _Opened, effective_disabled

        prompts = self.setup_with(
            _Opened("outlook", ["news", "outlook"]),
            ["outlook_list_inbox", "outlook_read_message"],
            ["news", "outlook"],
        )
        families, tools, again = prompts
        # Sign-in is not a family to choose.
        self.assertEqual([c.value for c in families["choices"]], ["news", "outlook"])
        self.assertIn("→ to pick tools", families["instruction"])
        self.assertEqual(
            [(c.value, c.checked) for c in tools["choices"]],
            [
                ("outlook_list_inbox", True),
                ("outlook_read_message", True),
                ("outlook_send_message", True),
            ],
        )
        self.assertEqual(again["initial_choice"], "outlook")
        self.assertEqual(
            {c.value: c.title for c in again["choices"]},
            {"news": "NTU News", "outlook": "Outlook (2 of 3 tools)"},
        )
        config = load_config()
        self.assertEqual(config["tools"]["disabled"], ["outlook_send_message"])
        self.assertEqual(config["tools"]["families"]["enabled"], ["news", "outlook"])
        self.assertEqual(
            effective_disabled(
                config,
                "personal",
                catalogue(
                    lambda _: [
                        "news_search",
                        "outlook_list_inbox",
                        "outlook_send_message",
                        "microsoft_auth_start",
                    ]
                )("personal"),
            ),
            {"outlook_send_message"},
        )
        # The next setup starts from the saved choice.
        prompts = self.setup_with(_Opened("outlook", ["news", "outlook"]), [], ["news"])
        self.assertEqual(
            [(c.value, c.checked) for c in prompts[1]["choices"]],
            [
                ("outlook_list_inbox", True),
                ("outlook_read_message", True),
                ("outlook_send_message", False),
            ],
        )
        # Unchecking every tool unchecks the family; its tools start on again.
        self.assertEqual(
            {c.value: (c.title, c.checked) for c in prompts[2]["choices"]},
            {"news": ("NTU News", True), "outlook": ("Outlook", False)},
        )
        config = load_config()
        self.assertEqual(config["tools"]["families"]["disabled"], ["outlook"])
        self.assertEqual(config["tools"]["disabled"], [])

    def test_arrow_keys_end_the_family_and_tool_prompts(self):
        import questionary
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.keys import Keys
        from prompt_toolkit.output import DummyOutput

        from all_abt_ntu.cli.tools.commands import _end_on_key, _Opened

        def ask(keys, key, answer):
            with create_pipe_input() as source:
                source.send_text(keys)
                question = questionary.checkbox(
                    "Choose",
                    choices=[
                        questionary.Choice("A", value="a", checked=True),
                        questionary.Choice("B", value="b"),
                        questionary.Choice("C", value="c"),
                    ],
                    input=source,
                    output=DummyOutput(),
                )
                return _end_on_key(question, key, answer).unsafe_ask()

        opened = lambda control: _Opened(
            control.get_pointed_at().value, list(control.selected_options)
        )
        # Down, space, right: open B with A and B checked.
        self.assertEqual(
            ask("\x1b[B \x1b[C", Keys.Right, opened), _Opened("b", ["a", "b"])
        )
        picked = lambda control: list(control.selected_options)
        self.assertEqual(ask(" \x1b[D", Keys.Left, picked), [])
        # Enter still answers with the checked values.
        self.assertEqual(ask("\x1b[B\x1b[B \r", Keys.Left, picked), ["a", "c"])

    def test_disabled_tool_cannot_be_listed_or_called(self):
        from all_abt_ntu import server

        instance = server.create_server("public")

        async def serve():
            async with Client(instance) as client:
                names = {tool.name for tool in (await client.list_tools()).tools}
                self.assertNotIn("mazemap_list_campuses", names)
                self.assertIn("news_search", names)
                result = await client.call_tool("mazemap_list_campuses", {})
                self.assertTrue(result.is_error)

        with (
            patch.object(server, "create_server", return_value=instance),
            patch.object(instance, "run_stdio_async", side_effect=serve),
        ):
            server.main(
                "public", disabled_tools=["mazemap_list_campuses", "obsolete_tool"]
            )

    def test_unchecked_family_clears_its_explicit_tool_exceptions(self):
        from unittest.mock import Mock

        config = load_config()
        config["tools"]["enabled"] = ["news_search"]
        config["tools"]["families"]["disabled"] = ["news"]
        save_config(config)
        radio, checkbox = Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "public"
        checkbox.return_value.unsafe_ask.return_value = ["mazemap"]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(
                    lambda profile: ["news_search", "mazemap_get_place"]
                ),
            ),
        ):
            self.call("setup")
        self.assertEqual(load_config()["tools"]["enabled"], [])
        self.assertIn("news", load_config()["tools"]["families"]["disabled"])

    def test_setup_reenables_family_disabled_by_cli(self):
        from unittest.mock import Mock

        self.call("tools", "disable", "news")
        radio, checkbox = Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "public"
        checkbox.return_value.unsafe_ask.return_value = ["news"]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
        ):
            self.call("setup")
        output = self.call("tools", "list", "--all")
        self.assertIn("[x] news_search", output)
        self.assertNotIn("news", load_config()["tools"]["families"]["disabled"])

    def test_personal_selection_offers_keyring_authentication(self):
        from unittest.mock import Mock

        radio = Mock()
        radio.return_value.unsafe_ask.return_value = "personal"
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.return_value = [
            "news",
            "ntulearn",
        ]
        auth_dialog = Mock()
        auth_dialog.return_value.unsafe_ask.return_value = True
        names = lambda profile: (
            ["news_search"]
            if profile == "public"
            else ["news_search", "ntulearn_list_courses"]
        )
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("questionary.confirm", auth_dialog),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(names),
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch(
                "all_abt_ntu.shared.credentials.credential_status",
                return_value={
                    "credential_error": None,
                    "credentials_configured": False,
                },
            ),
            patch("builtins.input", return_value="student001"),
            patch("all_abt_ntu.cli.manage.getpass", return_value="test-password"),
            patch("all_abt_ntu.cli.manage.save_credentials") as save,
        ):
            output = self.call("setup")
            auth_dialog.assert_called_once()
            save.assert_called_once_with("student001", "test-password")
            self.assertNotIn("test-password", output)
            self.assertEqual(load_config()["profile"], "personal")
            save.reset_mock()
            auth_dialog.return_value.unsafe_ask.return_value = False
            self.call("setup")
            save.assert_not_called()
            self.assertEqual(load_config()["profile"], "personal")

    def test_setup_does_not_prompt_when_credentials_exist_or_status_is_unknown(self):
        from unittest.mock import Mock

        radio, checkbox = Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "personal"
        checkbox.return_value.unsafe_ask.return_value = ["ntulearn"]
        names = lambda profile: [] if profile == "public" else ["ntulearn_list_courses"]
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("questionary.confirm") as auth_dialog,
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(names),
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
            patch("all_abt_ntu.shared.credentials.credential_status") as status,
        ):
            status.return_value = {
                "credential_error": None,
                "credentials_configured": True,
            }
            self.assertIn("credentials are already saved", self.call("setup"))
            auth_dialog.assert_not_called()
            status.return_value = {
                "credential_error": "Keyring unavailable",
                "credentials_configured": None,
            }
            self.call("setup")
            auth_dialog.assert_not_called()

    def test_personal_profile_with_only_public_tools_does_not_offer_auth(self):
        from unittest.mock import Mock

        radio = Mock()
        radio.return_value.unsafe_ask.return_value = "personal"
        checkbox = Mock()
        checkbox.return_value.unsafe_ask.return_value = ["news"]
        names = lambda profile: (
            ["news_search"]
            if profile == "public"
            else ["news_search", "ntulearn_list_courses"]
        )
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("questionary.confirm") as auth_dialog,
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(names),
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
        ):
            self.call("setup")
            auth_dialog.assert_not_called()

    def test_setup_creates_default_upload_directory_when_selected(self):
        from unittest.mock import Mock

        radio, checkbox, auth = Mock(), Mock(), Mock()
        radio.return_value.unsafe_ask.return_value = "personal"
        checkbox.return_value.unsafe_ask.return_value = ["onestop"]
        auth.return_value.unsafe_ask.return_value = False
        self.seed("public", set(), enabled={"onestop_upload_attachment"})
        with (
            patch.dict(os.environ, {}, clear=False),
            patch("sys.stdin.isatty", return_value=True),
            patch("questionary.select", radio),
            patch("questionary.checkbox", checkbox),
            patch("questionary.confirm", auth),
            patch(
                "all_abt_ntu.cli.tools.commands.registered_tools",
                side_effect=catalogue(
                    lambda profile: (
                        [] if profile == "public" else ["onestop_upload_attachment"]
                    )
                ),
            ),
            patch("all_abt_ntu.cli.tools.commands.ensure_chromium"),
        ):
            os.environ.pop("NTU_ONESTOP_UPLOAD_DIR", None)
            output = self.call("setup")
            directory = config_path().parent / "onestop-uploads"
            self.assertTrue(directory.is_dir())
            self.assertIn(str(directory), output)

    def test_personal_actions_default_on_and_can_be_disabled(self):
        output = self.call("--profile", "personal", "tools", "list", "--all")
        self.assertIn("[x] ntulearn_list_courses", output)
        self.assertIn("[x] onestop_upload_attachment", output)
        self.call(
            "--profile", "personal", "tools", "disable", "onestop_upload_attachment"
        )
        config = load_config()
        self.assertEqual(config["profile"], "public")
        self.assertIn("onestop_upload_attachment", config["tools"]["disabled"])
        output = self.call("--profile", "personal", "tools", "list", "--all")
        self.assertIn("[ ] onestop_upload_attachment", output)
        self.assertIn("[x] stars_save_stars_plan", output)

    def test_tools_write_is_saved_with_tool_selection_and_can_be_reset(self):
        from all_abt_ntu.cli.tools.commands import registered_tools

        self.call("config", "set", "tools.write", "false")
        self.assertIs(load_config()["tools"]["write"], False)
        with patch(
            "all_abt_ntu.cli.tools.commands.registered_tools", wraps=registered_tools
        ) as discover:
            listing = self.call("--profile", "personal", "tools", "list", "--all")
        discover.assert_called_once_with("personal")
        self.assertIn("[ ] outlook_send_message", listing)
        self.assertIn("[x] outlook_list_inbox", listing)
        self.call("--profile", "personal", "tools", "enable", "outlook_send_message")
        self.assertIn(
            "[ ] outlook_send_message",
            self.call("--profile", "personal", "tools", "list", "--all"),
        )
        self.call("config", "unset", "tools.write")
        self.assertIs(load_config()["tools"]["write"], True)
        self.assertIn(
            "[x] outlook_send_message",
            self.call("--profile", "personal", "tools", "list", "--all"),
        )

    def test_family_commands_and_future_family_tools(self):
        self.call("tools", "disable", "news")
        self.assertIn("[ ] news ", self.call("tools", "list"))
        self.assertIn("[ ] news_search", self.call("tools", "list", "--all"))
        with patch("all_abt_ntu.server.main") as run:
            self.call()
            select = run.call_args.kwargs["select_disabled_tools"]
            self.assertIn("news_search", select([SimpleNamespace(name="news_search")]))
        from all_abt_ntu.cli.tools.commands import effective_disabled

        with patch(
            "all_abt_ntu.cli.tools.commands.registered_tools",
            side_effect=catalogue(lambda profile: ["news_search", "news_new"]),
        ):
            self.assertTrue(
                {"news_search", "news_new"}.issubset(
                    effective_disabled(load_config(), "public")
                )
            )
        self.call("tools", "enable", "news_search")
        self.assertIn("[x] news_search", self.call("tools", "list", "--all"))
        self.call("tools", "enable", "news")
        self.assertIn("[x] news_search", self.call("tools", "list", "--all"))

    def test_microsoft_sign_in_follows_outlook(self):
        sign_in = (
            "microsoft_auth_start",
            "microsoft_auth_status",
            "microsoft_auth_logout",
        )

        def states():
            listing = self.call("tools", "list", "--all")
            return {
                name: f"[x] {name}" in listing
                for name in sign_in
                if f"[x] {name}" in listing or f"[ ] {name}" in listing
            }

        # Choices that earlier versions saved for sign-in tools no longer apply.
        self.seed(
            "personal",
            {
                "microsoft_auth_logout",
                "library_search_exam_papers",
                "library_read_exam_paper",
                "library_download_exam_paper",
                "library_get_facility_schedule",
            },
            enabled={"outlook_auth_start", "microsoft_auth_status"},
        )
        listing = self.call("tools", "list")
        self.assertNotIn("microsoft (", listing)
        self.assertIn(
            "Microsoft sign-in tools are on whenever any InPlace, Student Intranet, One Stop @ SAC, Outlook, Library exam paper or Library facility schedule tool is on.",
            listing,
        )
        self.assertEqual(states(), dict.fromkeys(sign_in, True))
        self.call("tools", "disable", "outlook")
        # One Stop signs in through Microsoft too.
        self.assertEqual(states(), dict.fromkeys(sign_in, True))
        self.call("tools", "disable", "onestop")
        self.assertEqual(states(), dict.fromkeys(sign_in, False))
        self.call("tools", "enable", "outlook_list_inbox")
        self.assertEqual(states(), dict.fromkeys(sign_in, True))
        before = config_path().read_text()
        for name in ("microsoft", "microsoft_auth_logout"):
            with self.subTest(name), self.assertRaises(SystemExit):
                self.call("tools", "disable", name)
        self.assertEqual(config_path().read_text(), before)
        # A read-only server keeps only the sign-in tool that reads.
        self.call("config", "set", "tools.write", "false")
        self.assertEqual(
            states(),
            {
                "microsoft_auth_start": False,
                "microsoft_auth_status": True,
                "microsoft_auth_logout": False,
            },
        )

    def test_microsoft_sign_in_follows_the_library_tools_that_need_it(self):
        for tool in ("library_search_exam_papers", "library_get_facility_schedule"):
            names = ("library_search", tool, "microsoft_auth_start")
            self.seed("personal", {tool})
            with (
                self.subTest(tool=tool),
                patch(
                    "all_abt_ntu.cli.tools.commands.registered_tools",
                    side_effect=catalogue(lambda profile, names=names: names),
                ),
            ):
                listing = self.call("tools", "list", "--all")
                self.assertIn("[x] library_search", listing)
                self.assertIn("[ ] microsoft_auth_start", listing)
                self.call("tools", "enable", tool)
                self.assertIn(
                    "[x] microsoft_auth_start", self.call("tools", "list", "--all")
                )

    def test_explicitly_enabling_personal_family_includes_its_actions(self):
        with patch(
            "all_abt_ntu.cli.tools.commands.prepare_upload_directory"
        ) as prepare:
            self.call("--profile", "personal", "tools", "enable", "onestop")
            prepare.assert_called_once()
        self.assertIn("onestop_upload_attachment", load_config()["tools"]["enabled"])
        self.assertIn(
            "[x] onestop_upload_attachment",
            self.call("--profile", "personal", "tools", "list", "--all"),
        )

    def test_service_settings_are_typed_and_survive_tool_changes(self):
        self.call("config", "set", "ntulearn.headless", "false")
        self.call("config", "set", "stars.cache_ttl_seconds", "120")
        self.call("config", "set", "onestop.upload_dir", self.directory.name)
        self.call("config", "set", "other.EXAMPLE_SETTING", "value")
        self.call("tools", "disable", "news")
        env = load_config()["env"]
        self.assertIs(env["ntulearn"]["headless"], False)
        self.assertEqual(env["stars"]["cache_ttl_seconds"], 120)
        self.assertEqual(env["onestop"]["upload_dir"], self.directory.name)
        self.assertEqual(env["other"]["EXAMPLE_SETTING"], "value")
        with self.assertRaises(SystemExit):
            self.call("config", "set", "ntulearn.headless", "no")
        with self.assertRaises(SystemExit):
            self.call("config", "set", "onestop.upload_dir", "relative")
        with (
            patch("pathlib.Path.expanduser", side_effect=RuntimeError("unknown home")),
            self.assertRaises(SystemExit),
        ):
            self.call("config", "set", "onestop.upload_dir", "~unknown/uploads")
        with self.assertRaises(SystemExit):
            self.call("config", "set", "public_http.concurrency", "999")
        with self.assertRaises(SystemExit):
            self.call("config", "set", "other.XDG_CONFIG_HOME", "elsewhere")
        self.call("config", "unset", "ntulearn.headless")
        self.assertNotIn("ntulearn", load_config()["env"])

    def test_ntulearn_session_cookie_cannot_be_saved_in_config(self):
        with self.assertRaises(SystemExit):
            self.call("config", "set", "other.NTULEARN_SESSION_COOKIE", "fake-cookie")
        self.assertFalse(config_path().exists())

    def test_minimal_handwritten_settings_keep_public_defaults(self):
        path = config_path()
        path.parent.mkdir(parents=True)
        path.write_text('{"env":{"stars":{"cache_ttl_seconds":120}}}', encoding="utf-8")
        config = load_config()
        self.assertEqual(config["profile"], "public")
        self.assertEqual(config["tools"]["enabled"], [])
        self.assertEqual(config["tools"]["families"]["disabled"], [])
        self.assertEqual(config["env"]["stars"]["cache_ttl_seconds"], 120)

    def test_settings_apply_after_import_and_process_environment_wins(self):
        import subprocess
        import sys

        config = load_config()
        config["env"] = {"stars": {"cache_ttl_seconds": 123}}
        save_config(config)
        command = [
            sys.executable,
            "-c",
            "from unittest.mock import patch\n"
            "from all_abt_ntu.cli.cli import create_app\n"
            "from all_abt_ntu.services.stars.client.cache import cache_ttl_seconds\n"
            "def show(*args, **kwargs): print('TTL:', cache_ttl_seconds())\n"
            "with patch('all_abt_ntu.cli.commands.stars.invoke', side_effect=show),\\\n"
            "     patch('all_abt_ntu.cli.tools.commands.tool_names', side_effect=lambda *_: show() or []),\\\n"
            "     patch('all_abt_ntu.cli.tools.commands.registered_tools', side_effect=lambda *_: show() or []):\n"
            "    create_app()(standalone_mode=False)\n",
        ]
        env = {**os.environ}
        env.pop("NTU_CACHE_TTL_SECONDS", None)
        for args in (
            ["mcp", "tools", "list"],
            ["stars", "course", "ZZ0001", "--year", "2026", "--semester", "1"],
        ):
            for override in ("", "42"):
                with self.subTest(command=args, override=override):
                    result = subprocess.run(
                        command + args,
                        env={**env, "NTU_CACHE_TTL_SECONDS": override}
                        if override
                        else env,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    self.assertIn(f"TTL: {override or '123'}", result.stdout)

    def test_duplicate_environment_setting_is_rejected_without_saving(self):
        self.call("config", "set", "ntulearn.headless", "false")
        before = config_path().read_text()
        with self.assertRaises(SystemExit):
            self.call("config", "set", "other.NTULEARN_HEADLESS", "true")
        self.assertEqual(config_path().read_text(), before)

    def test_chromium_install_asks_and_respects_answer(self):
        from all_abt_ntu.cli.tools.commands import ensure_chromium
        from unittest.mock import Mock

        with (
            patch(
                "all_abt_ntu.cli.tools.commands.chromium_installed",
                side_effect=[False, True],
            ),
            patch("builtins.input", side_effect=["invalid", ""]),
            patch(
                "all_abt_ntu.cli.tools.commands.run_module",
                return_value=Mock(returncode=0),
            ) as install,
            redirect_stdout(StringIO()),
        ):
            ensure_chromium()
            install.assert_called_once_with(
                "playwright", "install", "chromium", check=False
            )
        with (
            patch(
                "all_abt_ntu.cli.tools.commands.chromium_installed", return_value=False
            ),
            patch("builtins.input", return_value="n"),
            patch("all_abt_ntu.cli.tools.commands.run_module") as install,
            redirect_stdout(StringIO()),
        ):
            ensure_chromium()
            install.assert_not_called()
        with (
            patch(
                "all_abt_ntu.cli.tools.commands.chromium_installed", return_value=True
            ),
            patch("builtins.input") as prompt,
            patch("all_abt_ntu.cli.tools.commands.run_module") as install,
        ):
            ensure_chromium()
            prompt.assert_not_called()
            install.assert_not_called()
        with (
            patch(
                "all_abt_ntu.cli.tools.commands.chromium_installed", return_value=False
            ),
            patch("builtins.input", return_value="y"),
            patch(
                "all_abt_ntu.cli.tools.commands.run_module",
                return_value=Mock(returncode=1),
            ),
            redirect_stdout(StringIO()),
        ):
            from all_abt_ntu.cli.config import ConfigError

            with self.assertRaisesRegex(ConfigError, "choices were saved"):
                ensure_chromium()


class FamilyProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_family_is_not_exposed_over_stdio(self):
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "XDG_CONFIG_HOME": directory, "APPDATA": directory}
            command = [
                sys.executable,
                "-c",
                "from all_abt_ntu.cli.cli import main; main()",
            ]
            subprocess.run(
                [*command, "mcp", "tools", "disable", "news"],
                env=env,
                check=True,
                capture_output=True,
            )
            async with Client(
                StdioServerParameters(
                    command=command[0], args=[*command[1:], "mcp"], env=env
                )
            ) as client:
                names = {tool.name for tool in (await client.list_tools()).tools}
                self.assertTrue(names)
                self.assertFalse(any(name.startswith("news_") for name in names))
                self.assertIn("mazemap_list_campuses", names)
                result = await client.call_tool("news_search", {"query": "example"})
                self.assertTrue(result.is_error)


if __name__ == "__main__":
    unittest.main()
