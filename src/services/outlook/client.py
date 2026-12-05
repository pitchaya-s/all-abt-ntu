"""Outlook operations backed by the application's authenticated browser session."""

from .calendar import prepare_event, save_prepared_event
from .inbox import read_inbox
from .mail import (
    conversation,
    exit_search,
    folders,
    messages_in_folder,
    open_mail,
    search,
    send_mail,
)
from .models import (
    InboxLimit,
    InboxSnapshot,
    MailRecipients,
    MessageID,
    OutlookAction,
    OutlookArea,
    OutlookConversation,
    OutlookEvent,
    OutlookEventPreview,
    OutlookEventResult,
    OutlookFolders,
    OutlookSendResult,
    OutlookWorkspace,
)
from .session import OutlookError, OutlookSession
from .workspace import interact, open_area, snapshot


class OutlookClient:
    def __init__(self, session: OutlookSession) -> None:
        self.session = session

    async def list_inbox(self, limit: InboxLimit = 10) -> InboxSnapshot:
        """List the message rows loaded in the selected Outlook inbox view."""
        async with self.session.operation() as browser:
            await open_mail(browser.page)
            await exit_search(browser.page)
            browser.active_area = "mail"
            return await read_inbox(browser.page, limit)

    async def list_folders(self) -> OutlookFolders:
        """List Outlook folders from the visible folder tree."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await folders(browser.page)

    async def list_messages(self, folder: str, limit: InboxLimit = 10) -> InboxSnapshot:
        """List loaded messages in a visible Outlook folder by name."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await messages_in_folder(browser.page, folder, limit)

    async def search_messages(
        self, query: str, limit: InboxLimit = 10
    ) -> InboxSnapshot:
        """Search the Outlook mailbox using Outlook's search box."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await search(browser.page, query, limit)

    async def read_message(self, message_id: MessageID) -> OutlookConversation:
        """Open and read a returned Outlook conversation. Outlook may mark it as read."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await conversation(browser.page, message_id)

    async def send_message(
        self, to: MailRecipients, subject: str, body: str
    ) -> OutlookSendResult:
        """Send a plain-text Outlook email to the reviewed recipients."""
        async with self.session.operation() as browser:
            browser.active_area = "mail"
            return await send_mail(browser.page, to, subject, body)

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

    async def workspace(self, area: OutlookArea | None = None) -> OutlookWorkspace:
        """Read the current workspace or open mail, calendar, people, tasks, or settings."""
        async with self.session.operation() as browser:
            if area is not None:
                await open_area(browser.page, area)
                browser.active_area = area
            return await snapshot(browser.page, browser.active_area)

    async def workspace_action(self, action: OutlookAction) -> OutlookWorkspace:
        """Operate one named Outlook control after confirmation and read the result."""
        async with self.session.operation() as browser:
            path = await interact(browser.page, action)
            result = await snapshot(
                browser.page, "settings" if browser.active_area == "settings" else None
            )
            return result.model_copy(update={"file_saved": path})
