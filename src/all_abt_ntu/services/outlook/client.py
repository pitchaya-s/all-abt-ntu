"""Outlook operations backed by the application's authenticated browser session."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import Field

from all_abt_ntu.shared.chromium import browser_operations

from .browser import calendar, people, tasks
from .browser.calendar import prepare_event, save_prepared_event
from .browser.mail import actions as mail_actions
from .browser.mail.dates import date_order
from .browser.mail.inbox import read_inbox, row_state, rows_on_screen
from .browser.mail.messages import (
    conversation,
    exit_search,
    folders,
    listed_folder,
    messages_in_folder,
    open_mail,
    read_again,
    search,
    send_mail,
    show_message,
)
from .models import (
    BodyLimit,
    InboxLimit,
    InboxSnapshot,
    InboxTab,
    ItemID,
    ListCursor,
    ListFilter,
    MailRecipients,
    MessageID,
    MessageOffset,
    ThreadLimit,
    WorkspaceLimit,
    OutlookAction,
    OutlookAttachmentDownload,
    OutlookArea,
    OutlookBatchRead,
    OutlookContact,
    OutlookContactList,
    OutlookConversation,
    OutlookConversations,
    OutlookDraftResult,
    OutlookEvent,
    OutlookEventPreview,
    OutlookEventResult,
    OutlookEventTarget,
    OutlookFolders,
    OutlookForwardResult,
    OutlookItemResult,
    OutlookMessageUpdate,
    OutlookName,
    OutlookReplyResult,
    OutlookSendResult,
    OutlookWorkspace,
    PinnedFilter,
)
from .browser.session import OutlookBrowser, OutlookError, OutlookSession
from .browser.workspace import interact, open_area, snapshot

if TYPE_CHECKING:
    from playwright.async_api import Page


@asynccontextmanager
async def _unread_if_it_fails(
    page: "Page", message_id: str
) -> AsyncIterator[bool | None]:
    """Yield whether the message is unread, and leave it so when the work on it fails.

    Outlook marks a message as read once it is open, so work that opens one and then
    fails would otherwise change it for nothing. None is a message whose row is not
    on screen.
    """
    before = await row_state(page, message_id)
    unread = before["unread"] if before else None
    try:
        yield unread
    except BaseException:
        if unread:
            await mail_actions.settle_read_state(page, message_id, True, False)
        raise


async def _show(browser: OutlookBrowser, message_id: str) -> bool:
    """Display the list that holds a message, wherever it was listed or moved to."""
    moved = browser.moved.get(message_id)
    return await show_message(
        browser.page,
        message_id,
        browser.listed.get(message_id),
        arriving=moved is not None and time.monotonic() - moved < 30,
    )


def _listed_in(place: str, shown: ListFilter) -> str:
    """Name a list for show_message, with the filter that narrowed it."""
    return place if shown == "all" else f"{place}\n{shown}"


@browser_operations
class OutlookClient:
    def __init__(self, session: OutlookSession) -> None:
        self.session = session
        self.browser_owner = session.browser_owner

    @asynccontextmanager
    async def _message(
        self, message_id: str, *, opens: bool = False
    ) -> "AsyncIterator[Page]":
        """Open the mailbox on the list that holds a message from an earlier listing.

        An action that opens the message says so. When it fails, an unread message is
        left unread, as it was found.
        """
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            page = browser.page
            await _show(browser, message_id)
            if not opens:
                yield page
                return
            async with _unread_if_it_fails(page, message_id):
                yield page

    async def list_inbox(
        self,
        limit: InboxLimit = 10,
        pinned: PinnedFilter = "include",
        filter: ListFilter = "all",
        view: InboxTab = "focused",
        cursor: ListCursor | None = None,
    ) -> InboxSnapshot:
        """List Outlook inbox rows up to the limit. Outlook puts pinned rows first: set pinned to exclude for the newest mail. Set filter to unread for unread mail only, view to other for the Other tab, and pass next_cursor as cursor for the rows that follow."""
        async with self.session.operation() as browser:
            await open_mail(browser.page)
            await exit_search(browser.page)
            browser.active_area = "mail"
            listing = await read_inbox(
                browser.page, limit, pinned=pinned, tab=view, shown=filter, after=cursor
            )
            return browser.remember(listing, ("inbox", _listed_in(view, filter)))

    async def list_folders(self) -> OutlookFolders:
        """List Outlook folders with their item and unread counts."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await folders(browser.page)

    async def list_messages(
        self,
        folder: str,
        limit: InboxLimit = 10,
        pinned: PinnedFilter = "include",
        filter: ListFilter = "all",
        cursor: ListCursor | None = None,
    ) -> InboxSnapshot:
        """List message rows in an Outlook folder up to the limit. Give the folder's name, or its path when two folders share a name. Set filter to unread for unread mail only, and pass next_cursor as cursor for the rows that follow."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            listing = await messages_in_folder(
                browser.page, folder, limit, pinned=pinned, shown=filter, after=cursor
            )
            return browser.remember(
                listing, ("folder", _listed_in(listing.folder or folder, filter))
            )

    async def search_messages(
        self,
        query: str,
        limit: InboxLimit = 10,
        folder: str | None = None,
        cursor: ListCursor | None = None,
    ) -> InboxSnapshot:
        """Search Outlook mail in every folder, or in one folder when folder is given, and list result rows up to the limit. The query takes Outlook's search words, such as received:2026-12-01..2026-12-07 for a range of dates. Pass next_cursor as cursor for the rows that follow."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            listing = await search(
                browser.page, query, limit, folder=folder, after=cursor
            )
            return browser.remember(
                listing, ("search", f"{listing.folder or ''}\n{query}")
            )

    async def read_message(
        self,
        message_id: MessageID,
        message_offset: MessageOffset = 0,
        message_limit: ThreadLimit = 10,
        body_offset: MessageOffset = 0,
        body_limit: BodyLimit = 30_000,
        mark_read: bool = False,
    ) -> OutlookConversation:
        """Read every message of a conversation with its rendered body. Follow next_message_offset or next_body_offset for continuations. An unread message stays unread unless mark_read is set."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            page = browser.page
            origin = browser.listed.get(message_id)
            await _show(browser, message_id)
            rows = await rows_on_screen(page)
            before = next(
                (row for row in rows if row["message_id"] == message_id), None
            )
            reading: dict[str, Any] = {
                "message_offset": message_offset,
                "message_limit": message_limit,
                "body_offset": body_offset,
                "body_limit": body_limit,
                # The list's dates tell whether this mailbox writes the day or the month first.
                "order": date_order([row["received"] for row in rows], date.today()),
            }
            unread = before["unread"] if before else None
            try:
                result = await conversation(page, message_id, **reading)
                if result.undisplayed_messages and not await browser.has_open_editor():
                    result = await read_again(
                        page, message_id, origin, result, **reading
                    )
            except BaseException:
                # Nothing was read, so the message is not marked as read either.
                await mail_actions.settle_read_state(page, message_id, unread, False)
                raise
            result.unread = await mail_actions.settle_read_state(
                page, message_id, unread, mark_read
            )
            return result

    async def read_messages(
        self,
        message_ids: Annotated[list[MessageID], Field(min_length=1, max_length=10)],
        message_limit: ThreadLimit = 5,
        body_limit: BodyLimit = 4000,
    ) -> OutlookConversations:
        """Read up to 10 conversations in one call, each as outlook_read_message returns it. Bodies are cut at body_limit and conversations at message_limit: follow next_body_offset and next_message_offset with outlook_read_message. Unread messages stay unread. One that cannot be read is reported with its error and does not stop the others."""
        results = []
        for message_id in message_ids:
            try:
                read = await self.read_message(
                    message_id, message_limit=message_limit, body_limit=body_limit
                )
            except OutlookError as error:
                if not self.session.signed_in:
                    # No other message can be read either.
                    raise
                results.append(
                    OutlookBatchRead(message_id=message_id, error=str(error))
                )
            else:
                results.append(
                    OutlookBatchRead(message_id=message_id, conversation=read)
                )
        return OutlookConversations(results=results)

    async def send_message(
        self, to: MailRecipients, subject: str, body: str
    ) -> OutlookSendResult:
        """Send a plain-text Outlook email to the reviewed recipients."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await send_mail(browser.page, to, subject, body)

    async def mark_as_read(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Mark an Outlook message or conversation as read from its list row."""
        async with self._message(message_id) as page:
            return await mail_actions.mark_read_state(page, message_id, "read")

    async def mark_as_unread(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Mark an Outlook message or conversation as unread from its list row."""
        async with self._message(message_id) as page:
            return await mail_actions.mark_read_state(page, message_id, "unread")

    async def pin_message(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Pin an Outlook message or conversation to the top of its folder."""
        async with self._message(message_id) as page:
            return await mail_actions.set_pinned(page, message_id, True)

    async def unpin_message(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Unpin an Outlook message or conversation, returning it to its place by date."""
        async with self._message(message_id) as page:
            return await mail_actions.set_pinned(page, message_id, False)

    async def move_message(
        self, message_id: MessageID, folder: OutlookName
    ) -> OutlookMessageUpdate:
        """Move the selected Outlook message to a folder of the mailbox, given by its name from outlook_list_folders. An unread message is left unread where it goes, and unread in the result says how it was left. A folder that does not exist is refused and is not created."""
        return await self._move(message_id, folder)

    async def archive_message(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Move the selected Outlook message or conversation to Archive."""
        return await self._move(message_id, "Archive")

    async def delete_message(self, message_id: MessageID) -> OutlookMessageUpdate:
        """Move the selected Outlook message or conversation to Deleted Items."""
        return await self._move(message_id, "Deleted Items")

    async def _move(self, message_id: str, folder: str) -> OutlookMessageUpdate:
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            page = browser.page
            found = await _show(browser, message_id)
            to_inbox = folder.casefold() == "inbox"
            if found and await listed_folder(page, folder):
                # Its row is in that folder's list, so there is nothing to move.
                there = await row_state(page, message_id)
                return OutlookMessageUpdate(
                    message_id=message_id,
                    outcome="moved",
                    folder=folder,
                    unread=there["unread"] if there else None,
                )
            async with _unread_if_it_fails(page, message_id) as unread:
                result = await mail_actions.move_message(page, message_id, folder)
            if result.outcome == "moved":
                # From now on the message is found in the folder it went to.
                origin = ("inbox", "focused") if to_inbox else ("folder", folder)
                browser.listed.pop(message_id, None)
                browser.listed[message_id] = origin
                browser.moved.pop(message_id, None)
                browser.moved[message_id] = time.monotonic()
                while len(browser.moved) > 200:
                    del browser.moved[next(iter(browser.moved))]
                result.unread = unread
                if unread:
                    # Outlook can mark the open message as read as it leaves, where
                    # moving a row by hand leaves it unread. It is made unread again
                    # where it went, once it is listed there.
                    result.unread = (
                        await mail_actions.settle_read_state(
                            page, message_id, True, False
                        )
                        if await _show(browser, message_id)
                        else None
                    )
            return result

    async def reply_message(
        self, message_id: MessageID, body: str, reply_all: bool = False
    ) -> OutlookReplyResult:
        """Send a plain-text reply. Set reply_all to use Outlook's Reply all action."""
        async with self._message(message_id, opens=True) as page:
            return await mail_actions.reply(page, message_id, body, reply_all=reply_all)

    async def forward_message(
        self, message_id: MessageID, to: MailRecipients, body: str = ""
    ) -> OutlookForwardResult:
        """Forward the selected Outlook message to the reviewed recipients."""
        async with self._message(message_id, opens=True) as page:
            return await mail_actions.forward(page, message_id, to, body)

    async def create_draft(
        self, to: MailRecipients, subject: str, body: str
    ) -> OutlookDraftResult:
        """Save a new plain-text message to Outlook Drafts."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await mail_actions.create_draft(browser.page, to, subject, body)

    async def download_attachment(
        self,
        message_id: MessageID,
        attachment_name: str,
        destination: str,
        message_offset: MessageOffset | None = None,
        item_id: ItemID | None = None,
    ) -> OutlookAttachmentDownload:
        """Download the named attachment from the selected message to a new local file. When several messages of a conversation carry a file of that name, choose the message by its item_id from read_message, or by message_offset, its place in read_message's messages."""
        if message_offset is not None and item_id is not None:
            raise OutlookError("Give message_offset or item_id, not both.")
        async with self._message(message_id) as page:
            before = await row_state(page, message_id)
            try:
                return await mail_actions.download_attachment(
                    page,
                    message_id,
                    attachment_name,
                    destination,
                    message_offset,
                    item_id,
                )
            finally:
                # Opening the message for its file leaves an unread one unread.
                await mail_actions.settle_read_state(
                    page, message_id, before["unread"] if before else None, False
                )

    async def prepare_event(self, event: OutlookEvent) -> OutlookEventPreview:
        """Prepare an Outlook event for review in this local browser session."""
        async with self.session.operation() as browser:
            await browser.discard_event()
            editor = await browser.page.context.new_page()
            try:
                preview = await prepare_event(editor, event)
            except BaseException:
                await editor.close()
                raise
            browser.event_draft = (editor, preview)
            return preview

    async def save_prepared_event(self) -> OutlookEventResult:
        """Save the reviewed event in the Outlook calendar."""
        async with self.session.operation() as browser:
            if browser.event_draft is None:
                raise OutlookError("Prepare the Outlook event before saving.")
            try:
                return await save_prepared_event(*browser.event_draft)
            finally:
                await browser.discard_event()

    async def calendar_view(self) -> OutlookWorkspace:
        """Open the calendar and return the visible event labels and calendar controls."""
        return await self.workspace("calendar")

    async def read_calendar_event(
        self, target: OutlookEventTarget
    ) -> OutlookEventPreview:
        """Read a visible appointment's current title, dates, times, and time zones."""
        async with self.session.operation() as browser:
            browser.active_area = "calendar"
            return await calendar.read_event(browser.page, target)

    async def create_calendar_event(self, event: OutlookEvent) -> OutlookEventResult:
        """Create a personal Outlook appointment in the calendar's time zone."""
        async with self.session.operation() as browser:
            editor = await browser.page.context.new_page()
            try:
                preview = await prepare_event(editor, event)
                return await save_prepared_event(editor, preview)
            finally:
                await editor.close()

    async def update_calendar_event(
        self, target: OutlookEventTarget, event: OutlookEvent
    ) -> OutlookEventResult:
        """Update the title and times of a selected personal Outlook appointment."""
        async with self.session.operation() as browser:
            browser.active_area = "calendar"
            return await calendar.update_event(browser.page, target, event)

    async def delete_calendar_event(
        self, target: OutlookEventTarget
    ) -> OutlookEventResult:
        """Delete a selected personal Outlook appointment."""
        async with self.session.operation() as browser:
            browser.active_area = "calendar"
            return await calendar.delete_event(browser.page, target)

    async def list_contacts(self) -> OutlookContactList:
        """List the visible personal contact names in Outlook People."""
        async with self.session.operation() as browser:
            browser.active_area = "people"
            return await people.list_contacts(browser.page)

    async def create_contact(self, contact: OutlookContact) -> OutlookItemResult:
        """Create a personal Outlook contact from the reviewed name and email."""
        async with self.session.operation() as browser:
            browser.active_area = "people"
            return await people.create_contact(browser.page, contact)

    async def update_contact(
        self, target: OutlookName, contact: OutlookContact
    ) -> OutlookItemResult:
        """Update a named personal contact using the supplied fields."""
        async with self.session.operation() as browser:
            browser.active_area = "people"
            return await people.update_contact(browser.page, target, contact)

    async def delete_contact(self, target: OutlookName) -> OutlookItemResult:
        """Delete the selected personal Outlook contact."""
        async with self.session.operation() as browser:
            browser.active_area = "people"
            return await people.delete_contact(browser.page, target)

    async def list_tasks(
        self, list_name: OutlookName | None = None
    ) -> OutlookWorkspace:
        """Open a Microsoft To Do list and show its visible tasks and controls."""
        async with self.session.operation() as browser:
            browser.active_area = "tasks"
            return await tasks.list_tasks(browser.page, list_name)

    async def create_task(
        self, title: OutlookName, list_name: OutlookName | None = None
    ) -> OutlookItemResult:
        """Create a task in the selected Microsoft To Do list."""
        async with self.session.operation() as browser:
            browser.active_area = "tasks"
            return await tasks.create_task(browser.page, title, list_name)

    async def rename_task(
        self,
        title: OutlookName,
        new_title: OutlookName,
        list_name: OutlookName | None = None,
    ) -> OutlookItemResult:
        """Rename a task identified by its title in a Microsoft To Do list."""
        async with self.session.operation() as browser:
            browser.active_area = "tasks"
            return await tasks.rename_task(browser.page, title, new_title, list_name)

    async def set_task_completion(
        self, title: OutlookName, completed: bool, list_name: OutlookName | None = None
    ) -> OutlookItemResult:
        """Mark a selected Microsoft To Do task as complete or reopen it."""
        async with self.session.operation() as browser:
            browser.active_area = "tasks"
            return await tasks.set_task_completion(
                browser.page, title, completed, list_name
            )

    async def delete_task(
        self, title: OutlookName, list_name: OutlookName | None = None
    ) -> OutlookItemResult:
        """Delete a selected task from its Microsoft To Do list."""
        async with self.session.operation() as browser:
            browser.active_area = "tasks"
            return await tasks.delete_task(browser.page, title, list_name)

    async def workspace(
        self,
        area: OutlookArea | None = None,
        controls_offset: MessageOffset = 0,
        controls_limit: WorkspaceLimit = 300,
    ) -> OutlookWorkspace:
        """Open an Outlook workspace and inspect named controls. Follow next_controls_offset to inspect more controls."""
        async with self.session.operation() as browser:
            if area is not None:
                await open_area(browser.page, area)
                browser.active_area = area
            return await snapshot(
                browser.page,
                browser.active_area,
                offset=controls_offset,
                limit=controls_limit,
            )

    async def workspace_action(self, action: OutlookAction) -> OutlookWorkspace:
        """Operate one named Outlook control and read the result."""
        async with self.session.operation() as browser:
            path = await interact(browser.page, action)
            result = await snapshot(
                browser.page, "settings" if browser.active_area == "settings" else None
            )
            return result.model_copy(update={"file_saved": path})
