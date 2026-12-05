"""Exercise the Outlook MCP operations through an intercepted Chromium session."""

from contextlib import asynccontextmanager
from html import escape
import os
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from mcp import Client

from server import create_server
from services.outlook.browser.session import OutlookBrowser
from shared.browser import chromium_installed


SEARCH = """
<button>New mail</button>
<div role="treeitem" aria-label="Inbox folder, 17 unread messages" aria-selected="true">Inbox</div>
<input role="combobox" aria-label="Search for email" aria-expanded="false">
<button id="exit" hidden onclick="showInbox()">Exit search</button>
<main id="view"></main>
<script>
const view = document.querySelector('#view');
const searchBox = document.querySelector('input');
const exit = document.querySelector('#exit');
let firstSubmit = true;
function showInbox() {
  exit.hidden = true;
  view.innerHTML = '<div role="listbox" aria-label="Message list">' +
    '<div role="option" data-convid="old-inbox-row">Old inbox row</div></div>';
}
function showResults() {
  view.innerHTML = '<div role="listbox" aria-label="Message list">' +
    '<div data-testid="virtuoso-scroller" style="height:200px;overflow-y:auto">' +
    '<div style="position:relative;height:650px"></div></div></div>';
  const scroller = view.querySelector('[data-testid="virtuoso-scroller"]');
  const content = scroller.firstElementChild;
  const ids = [0, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
  function mount() {
    const offset = Math.floor(scroller.scrollTop / 50);
    content.innerHTML = ids.slice(offset, offset + 4).map((id, index) =>
      '<div role="option" aria-setsize="0" data-convid="result-' + id +
      '" aria-label="Collapsed search result ' + id +
      '" style="position:absolute; height:50px;top:' + ((offset + index) * 50) + 'px">Result ' + id + '</div>'
    ).join('');
  }
  scroller.addEventListener('scroll', mount);
  mount();
}
searchBox.addEventListener('keydown', event => {
  if (event.key !== 'Enter') return;
  if (firstSubmit) { firstSubmit = false; return; }
  const query = searchBox.value;
  exit.hidden = false;
  setTimeout(() => {
    if (query.includes('folder:')) view.innerHTML = "<p>We didn't find anything</p>";
    else showResults();
  }, 250);
});
showInbox();
</script>
"""


CALENDAR = """
<button onclick="openEvent(true)">New event</button>
<div role="grid"><button id="event" aria-label="Workshop, Monday at 9 AM"
  onclick="openEvent(false)">Workshop</button></div>
<div id="pane"></div><div role="status"></div>
<script>
const pane = document.querySelector("#pane");
const status = document.querySelector('[role="status"]');
let title = "Workshop";
function openEvent(fresh) {
  pane.innerHTML = '<div role="dialog">' +
    '<input placeholder="Add a title for the event">' +
    '<input role="combobox" aria-label="Start date" value="12/07/2026">' +
    '<input role="combobox" aria-label="End date" value="12/07/2026">' +
    '<input role="combobox" aria-label="Start time" value="9:00 AM">' +
    '<input role="combobox" aria-label="End time" value="10:00 AM">' +
    '<input role="combobox" aria-label="Start Time Zone" value="Singapore">' +
    '<input role="combobox" aria-label="End Time Zone" value="Singapore">' +
    '<button onclick="saveEvent()">Save</button>' +
    '<button onclick="askDelete()">Delete</button></div>';
  pane.querySelector('input').value = fresh ? '' : title;
}
function saveEvent() {
  title = pane.querySelector('input').value;
  document.querySelector('#event').ariaLabel = title + ', Monday at 9 AM';
  pane.innerHTML = "";
  status.textContent = "Event saved";
}
function askDelete() {
  pane.innerHTML = '<div role="alertdialog"><button onclick="dropEvent()">Delete event</button></div>';
}
function dropEvent() {
  document.querySelector('#event').remove();
  pane.innerHTML = "";
  status.textContent = "Event deleted";
}
document.addEventListener('keydown', event => { if (event.key === 'Escape') pane.innerHTML = ''; });
</script>
"""

PEOPLE = """
<button onclick="edit(false)">New contact</button>
<div role="listbox" aria-label="Your contacts"></div>
<div id="panel"></div><div id="editor"></div><div role="status"></div>
<script>
const contacts = [{first:"Example", last:"Person", email:"example@example.invalid"}];
const list = document.querySelector('[role="listbox"]');
const panel = document.querySelector('#panel');
const editor = document.querySelector('#editor');
const status = document.querySelector('[role="status"]');
let selected = 0;
function draw() {
  list.innerHTML = '';
  contacts.forEach((contact, index) => {
    const row = document.createElement('button');
    row.setAttribute('role', 'option');
    row.textContent = contact.first + ' ' + contact.last;
    row.onclick = () => {
      selected = index;
      row.setAttribute('aria-selected', 'true');
      panel.innerHTML = '<button onclick="edit(true)">Edit contact</button>' +
        '<button onclick="askDelete()">Delete contact</button>';
    };
    list.append(row);
  });
}
function edit(existing) {
  status.textContent = '';
  editor.innerHTML = '<div role="dialog"><input aria-label="First name">' +
    '<input aria-label="Last name"><input aria-label="Email address">' +
    '<button>SAVE_LABEL</button></div>'.replace('SAVE_LABEL', existing ? 'Save' : 'Create');
  const fields = editor.querySelectorAll('input');
  if (existing) {
    const item = contacts[selected];
    [fields[0].value, fields[1].value, fields[2].value] = [item.first, item.last, item.email];
  }
  editor.querySelector('button').onclick = () => {
    const item = {first:fields[0].value, last:fields[1].value, email:fields[2].value};
    if (existing) contacts[selected] = item; else contacts.push(item);
    draw();
    editor.innerHTML = "";
    status.textContent = existing ? "Contact updated" : "Contact created";
  };
}
function askDelete() {
  editor.innerHTML = '<div role="alertdialog"><button onclick="dropContact()">Delete contact</button></div>';
}
function dropContact() {
  contacts.splice(selected, 1);
  editor.innerHTML = panel.innerHTML = "";
  status.textContent = "Contact deleted";
  draw();
}
draw();
</script>
"""

TASKS = """
<nav aria-label="Lists"><button onclick="this.setAttribute('aria-current', 'true')">Work</button></nav>
<input aria-label="Add a task" onkeydown="if (event.key === 'Enter') add(this)">
<div id="items"></div><div id="details"></div><div role="status"></div>
<script>
const items = document.querySelector("#items");
const details = document.querySelector("#details");
const status = document.querySelector('[role="status"]');
let selected;
function add(input) {
  const row = document.createElement("div");
  row.setAttribute("role", "listitem");
  const button = document.createElement("button");
  button.textContent = input.value;
  button.onclick = () => openTask(row);
  const check = document.createElement("input");
  check.type = "checkbox";
  check.setAttribute("aria-label", "Mark as completed");
  row.append(button, check);
  items.append(row);
  input.value = "";
}
function openTask(row) {
  selected = row;
  const button = row.querySelector("button");
  details.innerHTML = '<section role="region"><input aria-label="Task title">' +
    '<button onclick="askDelete()">Delete task</button></section>';
  details.firstElementChild.ariaLabel = "Details for task " + button.textContent;
  const field = details.querySelector('input');
  field.value = button.textContent;
  field.onkeydown = event => {
    if(event.key === "Enter") {
      button.textContent = field.value;
      details.innerHTML = "";
    }
  };
}
function askDelete() {
  details.innerHTML = '<div role="alertdialog"><button onclick="dropTask()">Delete task</button></div>';
}
function dropTask() {
  selected.remove();
  details.innerHTML = "";
  status.textContent = "Task deleted";
}
</script>
"""


class DedicatedOutlookTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self, pages):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for Outlook operations")
            self.skipTest("Optional Chromium is unavailable")
        from playwright.async_api import async_playwright

        async def respond(route):
            url = urlsplit(route.request.url)
            body = pages.get((url.hostname, url.path))
            if body is not None:
                await route.fulfill(content_type="text/html", body=body)
            else:
                await route.abort()

        application = create_server("personal")
        self.addAsyncCleanup(application.ntu_application.close)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            try:
                context = await browser.new_context()
                await context.route("**/*", respond)
                page = await context.new_page()
                await page.goto("https://outlook.cloud.microsoft/mail/0/")
                workspace = OutlookBrowser(page)

                @asynccontextmanager
                async def operation():
                    yield workspace

                with patch.object(
                    application.ntu_application.outlook_session, "operation", operation
                ):
                    async with Client(application) as client:
                        yield client
            finally:
                await browser.close()

    async def invoke(self, client, name, **args):
        result = await client.call_tool("outlook_" + name, args)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_search_reads_fresh_virtualized_rows_and_handles_no_matches(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            result = await self.invoke(
                client, "search_messages", query="isread:no", limit=25
            )
            self.assertEqual(result["view"], "search")
            self.assertTrue(result["complete"])
            self.assertIsNone(result["total_in_view"])
            self.assertEqual(result["inbox_unread_count"], 17)
            self.assertEqual(
                [row["message_id"] for row in result["messages"]],
                [f"result-{index}" for index in range(12)],
            )
            self.assertTrue(result["messages"][0]["conversation_collapsed"])

            limited = await self.invoke(
                client, "search_messages", query="isread:no", limit=5
            )
            self.assertEqual(len(limited["messages"]), 5)
            self.assertFalse(limited["complete"])

            empty = await self.invoke(
                client, "search_messages", query="isread:no folder:inbox", limit=25
            )
            self.assertEqual(empty["view"], "search")
            self.assertEqual(empty["messages"], [])
            self.assertEqual(empty["total_in_view"], 0)
            self.assertTrue(empty["complete"])

    async def test_full_body_continuation_and_collapsed_conversation(self):
        body = "Long email content. " * 1900 + "This is the exact end of the email."
        fixture = f"""
        <div aria-label="Email message">
            <iframe title="Message body" srcdoc="{escape("<p>" + body + "</p>", quote=True)}"></iframe>
        </div>
        <div aria-label="Email message">
            <button aria-expanded="false" onclick="this.nextElementSibling.hidden = false; this.ariaExpanded = 'true'">
                Expand message
            </button>
            <div aria-label="Message body" hidden>Full second email body.</div>
        </div>
        """
        message_id = "fixture1234"
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.cloud.microsoft", f"/mail/0/inbox/id/{message_id}"): fixture,
        }
        async with self.connect(pages) as client:
            first = await self.invoke(
                client, "read_message", message_id=message_id, message_limit=1
            )
            self.assertEqual(first["next_message_offset"], 1)
            message = first["messages"][0]
            self.assertEqual(message["body_length"], len(body))
            remainder = await self.invoke(
                client,
                "read_message",
                message_id=message_id,
                message_limit=1,
                body_offset=message["next_body_offset"],
            )
            self.assertEqual(message["body"] + remainder["messages"][0]["body"], body)
            self.assertIsNone(remainder["messages"][0]["next_body_offset"])
            second = await self.invoke(
                client, "read_message", message_id=message_id, message_offset=1
            )
            self.assertEqual(second["messages"][0]["body"], "Full second email body.")

    async def test_calendar_contacts_and_tasks_use_verified_visible_targets(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/calendar/"): CALENDAR,
            ("outlook.office.com", "/people/"): PEOPLE,
            ("to-do.office.com", "/tasks/"): TASKS,
        }
        async with self.connect(pages) as client:
            event = {
                "title": "New workshop",
                "start": "2026-12-07T09:15",
                "end": "2026-12-07T10:15",
            }
            created = await self.invoke(client, "create_calendar_event", event=event)
            self.assertEqual(created["outcome"], "created")
            target = {"label": "Workshop, Monday at 9 AM", "title": "Workshop"}
            current = await self.invoke(client, "read_calendar_event", target=target)
            self.assertEqual(current["event"]["title"], "Workshop")
            wrong = await client.call_tool(
                "outlook_update_calendar_event",
                {
                    "target": {**target, "title": "Another event"},
                    "event": event,
                },
            )
            self.assertTrue(wrong.is_error)
            await self.invoke(client, "calendar_view")
            updated = await self.invoke(
                client, "update_calendar_event", target=target, event=event
            )
            self.assertEqual(updated["outcome"], "updated")
            deleted = await self.invoke(
                client,
                "delete_calendar_event",
                target={
                    "label": "New workshop, Monday at 9 AM",
                    "title": "New workshop",
                },
            )
            self.assertEqual(deleted["outcome"], "deleted")

            self.assertEqual(
                (await self.invoke(client, "list_contacts"))["contacts"],
                ["Example Person"],
            )
            contact = {
                "first_name": "New",
                "last_name": "Contact",
                "email": "new@example.invalid",
            }
            self.assertEqual(
                (await self.invoke(client, "create_contact", contact=contact))[
                    "outcome"
                ],
                "created",
            )
            updated = await self.invoke(
                client,
                "update_contact",
                target="New Contact",
                contact={"first_name": "Updated"},
            )
            self.assertEqual(updated["name"], "Updated Contact")
            self.assertEqual(updated["outcome"], "updated")
            self.assertEqual(
                (await self.invoke(client, "delete_contact", target="Updated Contact"))[
                    "outcome"
                ],
                "deleted",
            )
            self.assertEqual(
                (await self.invoke(client, "list_contacts"))["contacts"],
                ["Example Person"],
            )

            args = {"title": "Read notes", "list_name": "Work"}
            self.assertEqual(
                (await self.invoke(client, "create_task", **args))["outcome"], "created"
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "set_task_completion", **args, completed=True
                    )
                )["outcome"],
                "completed",
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "set_task_completion", **args, completed=False
                    )
                )["outcome"],
                "reopened",
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "rename_task", **args, new_title="Review notes"
                    )
                )["outcome"],
                "updated",
            )
            view = await self.invoke(client, "workspace", controls_limit=1)
            self.assertEqual(view["next_controls_offset"], 1)
            self.assertNotEqual(
                view["controls"],
                (
                    await self.invoke(
                        client, "workspace", controls_offset=1, controls_limit=1
                    )
                )["controls"],
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "delete_task", title="Review notes", list_name="Work"
                    )
                )["outcome"],
                "deleted",
            )
