"""Exercise native Outlook mail actions against an offline browser fixture."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from mcp import Client

from all_abt_ntu.server import create_server
from all_abt_ntu.services.outlook.browser.session import OutlookBrowser
from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.microsoft.login import microsoft_browser


MAIL_HOST = "https://outlook.cloud.microsoft"
MESSAGE_ID = "fixture1234"
MAILBOX = """
<button onclick="compose()">New mail</button>
<button id="saved-draft" hidden onclick="reopenDraft()"></button>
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
  <div role="listbox" aria-label="Download attachments">
    <div role="option" aria-label="notes.txt 25 bytes" oncontextmenu="attachmentMenu(event)">
      <span title="notes.txt">notes.txt</span>
    </div>
  </div>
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
  const to = draft.dataset.kind === 'forward' ? recipients().join(';') + '|' : '';
  await record(draft.dataset.kind || "send", to + draft.querySelector('[aria-label="Message body"]').innerText);
  draft.innerHTML = "";
  status.innerText = "Message sent";
}
function recipientPicker() {
  return '<div role="group"><div contenteditable="true" aria-label="To" oninput="showContact()"></div></div>' +
    '<div role="listbox" aria-label="Suggested contacts" hidden><button></button></div>';
}
function compose() {
  delete draft.dataset.kind;
  draft.innerHTML = recipientPicker() +
    '<div><input type="text" aria-label="Subject"><span id="draft-status"></span></div>' +
    '<div contenteditable="true" role="textbox" aria-label="Message body"></div>' +
    '<button role="tab" onclick="draft.querySelector(\\'#save\\').hidden=false">Options</button>' +
    '<button id="save" hidden onclick="save()">Save draft</button>' +
    '<button onclick="draft.replaceChildren()">Discard</button>' +
    '<button onclick="send()">Send</button>';
}
function showContact() {
  const editor = draft.querySelector('[aria-label="To"]');
  const pending = document.createRange();
  pending.selectNodeContents(editor);
  const lastChip = editor.querySelector('span[id^="REK"]:last-of-type');
  if (lastChip) pending.setStartAfter(lastChip);
  const address = pending.toString().trim();
  const suggestions = draft.querySelector('[aria-label="Suggested contacts"]');
  const button = suggestions.querySelector('button');
  const directory = address === 'student@example.invalid';
  button.role = directory ? 'option' : 'button';
  button.innerText = directory ? 'Student ' + address : 'Use this address: ' + address;
  button.onclick = () => chooseContact(address === 'mismatch@example.invalid' ? 'wrong@example.invalid' : address);
  suggestions.hidden = !address;
}
function chooseContact(address) {
  const editor = draft.querySelector('[aria-label="To"]');
  const previous = [...editor.querySelectorAll('span[id^="REK"]')];
  const chip = document.createElement('span');
  chip.id = 'REK' + previous.length;
  chip.contentEditable = 'false';
  chip.textContent = address === 'student@example.invalid' ? 'Student' : address;
  chip.setAttribute('aria-label', address === 'student@example.invalid' ? 'Student' : '<' + address + '>');
  chip.dataset.address = address;
  editor.replaceChildren(...previous, chip);
  draft.querySelector('[aria-label="Suggested contacts"]').hidden = true;
  if (!draft.dataset.kind && !previous.length) {
    sessionStorage.setItem('fixture-first-autosave', JSON.stringify(readDraft()));
  }
}
function recipients() {
  return [...draft.querySelectorAll('span[id^="REK"]')].map(chip => chip.dataset.address);
}
function readDraft() {
  return {
    to: recipients(),
    subject: draft.querySelector('[aria-label="Subject"]').value,
    body: draft.querySelector('[aria-label="Message body"]').innerText
  };
}
async function save() {
  const saved = readDraft();
  await record("draft", [saved.to.join(';'), saved.subject, saved.body].join('|'));
  sessionStorage.setItem('fixture-draft', JSON.stringify(saved));
  showSavedDraft();
  draft.querySelector('#draft-status').textContent = 'Draft saved at 1:23 PM';
}
function showSavedDraft() {
  const saved = JSON.parse(sessionStorage.getItem('fixture-draft'));
  if (!saved) return;
  const button = document.querySelector('#saved-draft');
  button.textContent = saved.subject;
  button.hidden = false;
}
function reopenDraft() {
  const saved = JSON.parse(sessionStorage.getItem('fixture-draft'));
  compose();
  saved.to.forEach(chooseContact);
  draft.querySelector('[aria-label="Subject"]').value = saved.subject;
  draft.querySelector('[aria-label="Message body"]').innerText = saved.body;
}
showSavedDraft();
</script>
"""


class OutlookMailActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_calls_use_the_selected_mail_and_native_actions(self):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for Outlook mail actions")
            self.skipTest("Optional Chromium is unavailable")

        server = create_server("personal")
        self.addAsyncCleanup(server.ntu_application.close)
        await server.ntu_application.chromium.run(self.exercise_mail, server)

    async def exercise_mail(self, server):
        performed = []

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
                # MCP downloads may only be saved inside this directory.
                patch.dict(
                    server.ntu_application._settings, {"NTU_DOWNLOAD_DIR": local}
                ),
            ):
                async with Client(server) as client:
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
                                "to": [
                                    "recipient@example.invalid",
                                    "student@example.invalid",
                                ],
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

                    self.assertEqual(
                        await page.evaluate(
                            "() => JSON.parse(sessionStorage.getItem('fixture-first-autosave'))"
                        ),
                        {
                            "to": ["recipient@example.invalid"],
                            "subject": "Example draft",
                            "body": "Draft body",
                        },
                    )
                    await page.reload()
                    await page.get_by_role("button", name="Example draft").click()
                    self.assertEqual(
                        await page.locator('span[id^="REK"]').evaluate_all(
                            "chips => chips.map(chip => chip.dataset.address)"
                        ),
                        ["recipient@example.invalid", "student@example.invalid"],
                    )
                    self.assertEqual(
                        await page.get_by_role("textbox", name="Subject").input_value(),
                        "Example draft",
                    )
                    self.assertEqual(
                        await page.get_by_role(
                            "textbox", name="Message body"
                        ).inner_text(),
                        "Draft body",
                    )

                    async def workspace(kind, role, name, **fields):
                        result = await client.call_tool(
                            "outlook_workspace_action",
                            {
                                "action": {
                                    "kind": kind,
                                    "role": role,
                                    "name": name,
                                    **fields,
                                }
                            },
                        )
                        self.assertFalse(result.is_error, result.content)
                        return result.structured_content["controls"]

                    controls = await workspace("click", "button", "New mail")
                    self.assertIn(
                        {"role": "textbox", "name": "To", "occurrence": 1}, controls
                    )
                    address = "recipient@example.invalid"
                    await workspace("fill", "textbox", "To", value=address)
                    await workspace("click", "button", f"Use this address: {address}")
                    self.assertEqual(
                        await page.locator('span[id^="REK"]').inner_text(), address
                    )
                    await workspace(
                        "fill", "textbox", "To", value="another@example.invalid"
                    )
                    self.assertEqual(
                        await page.locator('span[id^="REK"]').inner_text(), address
                    )
                    await workspace("click", "button", "Discard")

                    mismatch = await client.call_tool(
                        "outlook_create_draft",
                        {
                            "to": ["mismatch@example.invalid"],
                            "subject": "Unverified draft",
                            "body": "Recipient verification fixture.",
                        },
                    )
                    self.assertTrue(mismatch.is_error)
                    self.assertIn(
                        "could not verify recipient 1 in the To field",
                        mismatch.content[0].text,
                    )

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
        self.assertEqual(
            performed[8:],
            [
                "draft|recipient@example.invalid;student@example.invalid|Example draft|Draft body"
            ],
        )
