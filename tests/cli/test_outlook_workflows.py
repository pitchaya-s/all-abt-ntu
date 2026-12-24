"""Check review, confirmation, and cleanup for guided Outlook commands."""

from contextlib import nullcontext
from importlib.util import find_spec
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

import typer
from typer.testing import CliRunner

from all_abt_ntu.cli.cli import create_app
from all_abt_ntu.cli.commands.outlook import compose, create_event
from all_abt_ntu.cli.renderers import outlook as outlook_views
from all_abt_ntu.services.outlook.models import OutlookEvent, OutlookEventPreview
from all_abt_ntu.services.outlook.browser.session import OutlookError


class OutlookWorkflowTests(unittest.TestCase):
    def test_interact_rejects_unreadable_and_oversized_json_before_sign_in(self):
        with (
            TemporaryDirectory() as local,
            patch("all_abt_ntu.cli.commands.outlook._call") as dispatch,
        ):
            path = Path(local) / "action.json"
            app = create_app(command="outlook")
            for body in (b"\xff", b" " * (1024 * 1024 + 1)):
                path.write_bytes(body)
                result = CliRunner().invoke(app, ["outlook", "interact", str(path)])
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn("Cannot read JSON file", result.stderr)
            dispatch.assert_not_called()

    def test_shell_keeps_running_after_a_command_error(self):
        with patch(
            "all_abt_ntu.cli.commands.outlook.session_scope", return_value=nullcontext()
        ):
            result = CliRunner().invoke(
                create_app(),
                ["outlook", "shell"],
                input="unknown-command\n--help\nexit\n",
            )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("unknown-command", result.stderr)
        self.assertIn("Work with Outlook mail", result.stdout)

    def test_mail_action_commands_dispatch_to_confirmed_outlook_operations(self):
        runner = CliRunner()
        app = create_app()
        message = {"message_id": "fixture1234"}
        with (
            TemporaryDirectory() as local,
            patch("all_abt_ntu.cli.commands.outlook._call") as invoke,
        ):
            path = Path(local) / "body.txt"
            path.write_text("Example body", encoding="utf-8")
            recipient = ["student@example.invalid"]
            cases = (
                (["mark-read", message["message_id"]], "mark_as_read", message),
                (["mark-unread", message["message_id"]], "mark_as_unread", message),
                (["pin", message["message_id"]], "pin_message", message),
                (["unpin", message["message_id"]], "unpin_message", message),
                (
                    ["move", message["message_id"], "Projects"],
                    "move_message",
                    {**message, "folder": "Projects"},
                ),
                (["archive", message["message_id"]], "archive_message", message),
                (["delete", message["message_id"]], "delete_message", message),
                (
                    ["reply", message["message_id"], "--body-file", str(path)],
                    "reply_message",
                    {**message, "body": "Example body"},
                ),
                (
                    [
                        "reply",
                        message["message_id"],
                        "--body-file",
                        str(path),
                        "--reply-all",
                    ],
                    "reply_message",
                    {**message, "body": "Example body", "reply_all": True},
                ),
                (
                    ["forward", message["message_id"], "--to", recipient[0]],
                    "forward_message",
                    {**message, "to": recipient, "body": ""},
                ),
                (
                    [
                        "draft",
                        "--to",
                        recipient[0],
                        "--subject",
                        "Example",
                        "--body-file",
                        str(path),
                    ],
                    "create_draft",
                    {"to": recipient, "subject": "Example", "body": "Example body"},
                ),
                (
                    [
                        "download-attachment",
                        message["message_id"],
                        "notes.txt",
                        str(path),
                    ],
                    "download_attachment",
                    {
                        **message,
                        "attachment_name": "notes.txt",
                        "destination": str(path),
                        "message_offset": None,
                        "item_id": None,
                    },
                ),
                (
                    [
                        "download-attachment",
                        message["message_id"],
                        "notes.txt",
                        str(path),
                        "--message-offset",
                        "3",
                    ],
                    "download_attachment",
                    {
                        **message,
                        "attachment_name": "notes.txt",
                        "destination": str(path),
                        "message_offset": 3,
                        "item_id": None,
                    },
                ),
                (
                    [
                        "download-attachment",
                        message["message_id"],
                        "notes.txt",
                        str(path),
                        "--item-id",
                        "AbC-dEf_123",
                    ],
                    "download_attachment",
                    {
                        **message,
                        "attachment_name": "notes.txt",
                        "destination": str(path),
                        "message_offset": None,
                        "item_id": "AbC-dEf_123",
                    },
                ),
            )
            for args, operation, arguments in cases:
                with self.subTest(command=args[0]):
                    invoke.reset_mock()
                    result = runner.invoke(app, ["outlook", *args, "--json"])
                    self.assertEqual(result.exit_code, 0, result.output)
                    invoke.assert_called_once_with(
                        operation, arguments, True, side_effect=True
                    )

    def test_dedicated_subcommands_dispatch_via_the_outlook_cli(self):
        runner = CliRunner()
        app = create_app()
        cases = (
            (
                [
                    "read",
                    "fixture1234",
                    "--message-offset",
                    "2",
                    "--message-limit",
                    "1",
                    "--body-offset",
                    "30000",
                ],
                call(
                    "read_message",
                    {
                        "message_id": "fixture1234",
                        "message_offset": 2,
                        "message_limit": 1,
                        "body_offset": 30000,
                        "body_limit": 30000,
                    },
                    True,
                    presenter=outlook_views.conversation,
                ),
            ),
            (
                # Marking the message changes the mailbox, so it is reported as an action.
                ["read", "fixture1234", "--mark-read"],
                call(
                    "read_message",
                    {
                        "message_id": "fixture1234",
                        "message_offset": 0,
                        "message_limit": 10,
                        "body_offset": 0,
                        "body_limit": 30000,
                        "mark_read": True,
                    },
                    True,
                    side_effect=True,
                    presenter=outlook_views.conversation,
                ),
            ),
            (
                ["inbox", "--limit", "25"],
                call(
                    "list_inbox",
                    {"limit": 25, "pinned": "include"},
                    True,
                    presenter=outlook_views.messages,
                ),
            ),
            (
                [
                    "inbox",
                    "--filter",
                    "unread",
                    "--view",
                    "other",
                    "--pinned",
                    "exclude",
                    "--cursor",
                    "12|32|conversation:fixture1234",
                ],
                call(
                    "list_inbox",
                    {
                        "limit": 10,
                        "pinned": "exclude",
                        "filter": "unread",
                        "view": "other",
                        "cursor": "12|32|conversation:fixture1234",
                    },
                    True,
                    presenter=outlook_views.messages,
                ),
            ),
            (
                ["messages", "Archive", "--filter", "has_files", "--cursor", "1||x"],
                call(
                    "list_messages",
                    {
                        "folder": "Archive",
                        "limit": 10,
                        "pinned": "include",
                        "filter": "has_files",
                        "cursor": "1||x",
                    },
                    True,
                    presenter=outlook_views.messages,
                ),
            ),
            (
                ["search", "isread:no", "--folder", "Inbox", "--limit", "5"],
                call(
                    "search_messages",
                    {"query": "isread:no", "limit": 5, "folder": "Inbox"},
                    True,
                    presenter=outlook_views.messages,
                ),
            ),
            (
                ["search", "isread:no"],
                call(
                    "search_messages",
                    {"query": "isread:no", "limit": 10},
                    True,
                    presenter=outlook_views.messages,
                ),
            ),
            (
                ["calendar", "show", "Workshop at 9 AM", "--title", "Workshop"],
                call(
                    "read_calendar_event",
                    {"target": {"label": "Workshop at 9 AM", "title": "Workshop"}},
                    True,
                    presenter=outlook_views.event,
                ),
            ),
            (
                ["people", "update", "Example Person", "--first-name", "Updated"],
                call(
                    "update_contact",
                    {"target": "Example Person", "contact": {"first_name": "Updated"}},
                    True,
                    side_effect=True,
                ),
            ),
            (
                ["tasks", "reopen", "Read notes", "--list", "Work"],
                call(
                    "set_task_completion",
                    {"title": "Read notes", "completed": False, "list_name": "Work"},
                    True,
                    side_effect=True,
                ),
            ),
        )
        for args, expected in cases:
            with (
                self.subTest(command=args),
                patch("all_abt_ntu.cli.commands.outlook._call") as invoke,
            ):
                result = runner.invoke(app, ["outlook", *args, "--json"])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(invoke.mock_calls, [expected])

    def test_compose_collects_a_multiline_body_for_confirmation(self):
        with (
            patch(
                "all_abt_ntu.cli.commands.outlook.session_scope",
                return_value=nullcontext(),
            ),
            patch(
                "typer.prompt",
                side_effect=[
                    "first@example.com, second@example.com",
                    "Example message",
                ],
            ),
            patch(
                "builtins.input",
                side_effect=["First paragraph", "", "Second paragraph", "."],
            ),
            patch("all_abt_ntu.cli.commands.outlook.Console"),
            patch("all_abt_ntu.cli.commands.outlook._call") as call,
        ):
            compose(None, False)

        call.assert_called_once_with(
            "send_message",
            {
                "to": ["first@example.com", "second@example.com"],
                "subject": "Example message",
                "body": "First paragraph\n\nSecond paragraph",
            },
            False,
            side_effect=True,
        )

    def test_calendar_decline_discards_the_preview_without_saving(self):
        event = OutlookEvent.model_validate(
            {
                "title": "Review event",
                "start": "2026-12-10 14:20",
                "end": "2026-12-10 15:30",
            }
        )
        review = OutlookEventPreview(
            event=event, start_zone="UTC+08:00", end_zone="UTC+08:00"
        )
        client = SimpleNamespace(save_prepared_event=object())
        session = SimpleNamespace(discard_prepared_event=object())
        with (
            patch(
                "all_abt_ntu.cli.commands.outlook.session_scope",
                return_value=nullcontext(
                    SimpleNamespace(outlook=client, outlook_session=session)
                ),
            ),
            patch(
                "typer.prompt",
                side_effect=["Review event", "2026-12-10 14:20", "2026-12-10 15:30"],
            ),
            patch(
                "all_abt_ntu.cli.commands.outlook._call", return_value=review
            ) as prepare,
            patch("all_abt_ntu.cli.commands.outlook.Console"),
            patch("all_abt_ntu.cli.services.sys.stdin.isatty", return_value=True),
            patch("all_abt_ntu.cli.services.sys.stderr.isatty", return_value=True),
            patch("typer.confirm", return_value=False),
            patch("all_abt_ntu.cli.services.run") as save,
            patch("all_abt_ntu.cli.commands.outlook.run") as cleanup,
            self.assertRaises(typer.Exit),
        ):
            create_event(False)

        prepare.assert_called_once_with(
            "prepare_event", {"event": event}, False, show_result=False
        )
        save.assert_not_called()
        cleanup.assert_called_once_with(session.discard_prepared_event, {})


@unittest.skipUnless(find_spec("playwright"), "Outlook calendar uses Playwright")
class OutlookCalendarSaveTests(unittest.IsolatedAsyncioTestCase):
    async def test_changed_calendar_review_is_rejected_before_save(self):
        from all_abt_ntu.services.outlook.browser.calendar import save_prepared_event

        event = OutlookEvent.model_validate(
            {
                "title": "Review event",
                "start": "2026-12-10 14:20",
                "end": "2026-12-10 15:30",
            }
        )
        review = OutlookEventPreview(
            event=event, start_zone="UTC+08:00", end_zone="UTC+08:00"
        )
        changed = review.model_copy(update={"end_zone": "UTC+09:00"})
        editor = Mock()
        with (
            patch(
                "all_abt_ntu.services.outlook.browser.calendar._editor",
                return_value=editor,
            ),
            patch(
                "all_abt_ntu.services.outlook.browser.calendar._readback",
                AsyncMock(return_value=changed),
            ),
            self.assertRaisesRegex(OutlookError, "changed after review"),
        ):
            await save_prepared_event(Mock(), review)

        editor.get_by_role.assert_not_called()
