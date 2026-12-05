"""Exercise native Outlook mail actions against an offline browser fixture."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from mcp import Client
from mcp.types import ElicitResult

from server import create_server
from services.outlook.browser.session import OutlookBrowser
from shared.browser import chromium_installed
from shared.microsoft.login import microsoft_browser


MAIL_HOST = "https://outlook.cloud.microsoft"
MESSAGE_ID = "fixture1234"
MAILBOX = """
<button onclick="compose()">New mail</button>
<div role="listbox" aria-label="Message list">
  <div role="option" data-convid="fixture1234" aria-label="Unread Example">
    Example <button title="Mark as read" onclick="toggleRead(this)">Mark as read</button>
  </div>
</div>
<section aria-label="Email message">
  <div aria-label="Message body">Example original mail</div>
  <button onclick="followup('send')">Reply</button>
  <button onclick="followup('reply-all')">Reply all</button>
  <button onclick="followup('forward')">Forward</button>
  <button aria-label="Attachment notes.txt" oncontextmenu="attachmentMenu(event)">notes.txt</button>
</section>
<button onclick="document.querySelector('#folders').hidden = false">Move to</button>
<button onclick="record('wrong-delete')">Delete</button>
<div role="menu" id="folders" hidden>
  <button role="menuitem" onclick="move('Archive')">Archive</button>
  <button role="menuitem" onclick="move('Deleted Items')">Deleted Items</button>
  <button role="menuitem" onclick="move('Projects')">Projects</button>
</div>
<div role="menu" id="attachment" hidden>
  <a role="menuitem" id="download" download="notes.txt">Download</a>
</div>
<div id="draft"></div>
<div role="status"></div>
<script>
const draft = document.querySelector("#draft");
const status = document.querySelector('[role="status"]');
async function record(action, body = "") {
  await fetch("/fixture-action", {method: "POST", body: action + "|" + body});
}
function readState(button, read) {
  button.title = button.innerText = read ? "Mark as unread" : "Mark as read";
  button.parentElement.ariaLabel = read ? "Read Example" : "Unread Example";
}
async function toggleRead(button) {
  const read = button.title === "Mark as read";
  await record(read ? "read" : "unread");
  sessionStorage.setItem("fixture-read", String(read));
  readState(button, read);
}
readState(document.querySelector('[data-convid] button'), sessionStorage.getItem('fixture-read') === 'true');
async function move(folder) {
  document.querySelector("#folders").hidden = true;
  await record("move", folder);
  status.innerText = "Message moved to " + folder;
}
function attachmentMenu(event) {
  event.preventDefault();
  document.querySelector("#download").href = URL.createObjectURL(
    new Blob(["Attachment fixture"], { type: "text/plain" })
  );
  document.querySelector("#attachment").hidden = false;
}
function followup(kind) {
  draft.dataset.kind = kind;
  draft.innerHTML = (kind === 'forward' ? recipientPicker() : '') +
    '<div contenteditable="true" role="textbox" aria-label="Message body">' +
    'Original quote</div><button onclick="send()">Send</button>';
}
async function send() {
  const to = draft.dataset.kind === 'forward' ? draft.querySelector('[aria-label="To"]').innerText + '|' : '';
  await record(draft.dataset.kind || "send", to + draft.querySelector('[aria-label="Message body"]').innerText);
  draft.innerHTML = "";
  status.innerText = "Message sent";
}
function recipientPicker() {
  return '<div contenteditable="true" aria-label="To" oninput="showContact()"></div>' +
    '<button role="option" hidden onclick="chooseContact()">student@example.invalid</button>';
}
function compose() {
  delete draft.dataset.kind;
  draft.innerHTML = recipientPicker() + '<input type="text" aria-label="Subject">' +
    '<div contenteditable="true" role="textbox" aria-label="Message body"></div>' +
    '<button role="tab" onclick="draft.querySelector(\\'#save\\').hidden=false">Options</button>' +
    '<button id="save" hidden onclick="save()">Save draft</button>' +
    '<button onclick="send()">Send</button>';
}
function showContact() { draft.querySelector('[role="option"]').hidden = false; }
function chooseContact() {
  draft.querySelector('[aria-label="To"]').innerText = "student@example.invalid";
  draft.querySelector('[role="option"]').hidden = true;
}
async function save() {
  await record("draft", draft.querySelector('[aria-label="Message body"]').innerText);
  draft.innerHTML = "";
  status.innerText = "Draft saved";
}
</script>
"""


class OutlookMailActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_confirmed_tool_calls_use_the_selected_mail_and_native_actions(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for Outlook mail actions")
            self.skipTest("Optional Chromium is unavailable")

        performed = []
        confirmations = []
        approved = False

        async def confirm(context, request):
            confirmations.append(request.message)
            return ElicitResult(action="accept", content={"confirm": approved})

        async def route_mail(route):
            path = urlsplit(route.request.url).path
            if not route.request.url.startswith(MAIL_HOST + "/"):
                await route.abort()
            elif path.startswith("/mail/"):
                await route.fulfill(content_type="text/html", body=MAILBOX)
            elif path == "/fixture-action":
                performed.append(route.request.post_data)
                await route.fulfill(status=204)
            else:
                await route.abort()

        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        message = {"message_id": MESSAGE_ID}
        async with microsoft_browser(headless=True) as context:
            await context.route("**/*", route_mail)
            page = await context.new_page()
            await page.goto(MAIL_HOST + "/mail/0/")
            browser = OutlookBrowser(page)

            @asynccontextmanager
            async def operation():
                yield browser

            with (
                patch.object(
                    server.ntu_application.outlook_session, "operation", operation
                ),
                TemporaryDirectory() as local,
            ):
                async with Client(server, elicitation_callback=confirm) as client:
                    declined = await client.call_tool("outlook_delete_message", message)
                    self.assertTrue(declined.is_error)
                    self.assertEqual(performed, [])
                    approved = True
                    opened = await client.call_tool("outlook_read_message", message)
                    self.assertFalse(opened.is_error, opened.content)
                    self.assertEqual(
                        opened.structured_content["attachments"], ["notes.txt"]
                    )

                    output_file = Path(local) / "chosen-name.txt"
                    calls = [
                        ("outlook_mark_as_read", message, "read"),
                        ("outlook_mark_as_unread", message, "unread"),
                        ("outlook_archive_message", message, "moved"),
                        ("outlook_delete_message", message, "moved"),
                        (
                            "outlook_move_message",
                            {**message, "folder": "Projects"},
                            "moved",
                        ),
                        (
                            "outlook_reply_message",
                            {**message, "body": "My reply"},
                            "sent",
                        ),
                        (
                            "outlook_reply_message",
                            {**message, "body": "My reply to all", "reply_all": True},
                            "sent",
                        ),
                        (
                            "outlook_forward_message",
                            {
                                **message,
                                "to": ["student@example.invalid"],
                                "body": "My forwarded note",
                            },
                            "sent",
                        ),
                        (
                            "outlook_create_draft",
                            {
                                "to": ["student@example.invalid"],
                                "subject": "Example draft",
                                "body": "Draft body",
                            },
                            "saved",
                        ),
                        (
                            "outlook_download_attachment",
                            {
                                **message,
                                "attachment_name": "notes.txt",
                                "destination": str(output_file),
                            },
                            None,
                        ),
                    ]
                    for name, arguments, outcome in calls:
                        with self.subTest(tool=name):
                            result = await client.call_tool(name, arguments)
                            self.assertFalse(result.is_error, result.content)
                            if outcome is not None:
                                self.assertEqual(
                                    result.structured_content["outcome"], outcome
                                )
                            if name == "outlook_download_attachment":
                                self.assertEqual(
                                    result.structured_content["file_saved"],
                                    str(output_file),
                                )

                    self.assertEqual(output_file.read_text(), "Attachment fixture")
                    existing = await client.call_tool(
                        "outlook_download_attachment",
                        {
                            **message,
                            "attachment_name": "notes.txt",
                            "destination": str(output_file),
                        },
                    )
                    self.assertTrue(existing.is_error)
                    self.assertEqual(output_file.read_text(), "Attachment fixture")

        self.assertIn(MESSAGE_ID, confirmations[0])
        self.assertEqual(
            performed[:5],
            ["read|", "unread|", "move|Archive", "move|Deleted Items", "move|Projects"],
        )
        self.assertRegex(performed[5], r"^send\|My reply\n+Original quote$")
        self.assertRegex(performed[6], r"^reply-all\|My reply to all\n+Original quote$")
        self.assertRegex(
            performed[7],
            r"^forward\|student@example.invalid\|My forwarded note\n+Original quote$",
        )
        self.assertEqual(performed[8:], ["draft|Draft body"])
