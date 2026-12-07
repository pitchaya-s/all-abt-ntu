"""Read Outlook folders, searches and conversations through the web UI."""

from __future__ import annotations

import re
from asyncio import gather
from typing import TYPE_CHECKING, Literal
from urllib.parse import quote, unquote, urlsplit

from all_abt_ntu.shared.microsoft.login import _https_host

from ..controls import named, unique_control, visible, wait_visible
from .inbox import (
    FOLDER_TREE,
    list_baseline,
    message_row,
    new_list,
    read_inbox,
    read_search_results,
    seek_message_row,
)
from ...models import (
    InboxSnapshot,
    OutlookConversation,
    OutlookFolders,
    OutlookMessageBody,
    OutlookSendResult,
    PinnedFilter,
)
from ..session import OutlookError, _ENTRY_URL, _OUTLOOK_HOSTS
from ..workspace import area_of

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


ATTACHMENT_SIZE = r"(?:[,\s]+\d+(?:[.,]\d+)?\s*(?:bytes?|[KMGT]?B))?"
ATTACHMENT_OPTIONS = '[role="listbox"][aria-label*="attachment" i] [role="option"]'
_ATTACHMENT_LABEL = re.compile(rf"^Attachment[\s,:]+(.+?){ATTACHMENT_SIZE}$", re.I)
_MESSAGE = '[aria-label="Email message"]'
_BODY = '[aria-label="Message body"], [data-testid="message-body"], iframe[title="Message body" i]'
_RENDERED_BODY = f':is({_BODY}):not([role="textbox"], [contenteditable="true"])'
_READER = f"{_MESSAGE}, {_RENDERED_BODY}"
_THREAD = '[data-app-section="ConversationContainer"]'
# An automatic reply is displayed beside the message it answers, outside that message's pane.
_REPLY_BLOCK = (
    'div:has(button[aria-label="Delete automatic replies" i])'
    f':has([aria-label="Message body"]):not(:has({_MESSAGE}))'
)
_AUTOMATIC_REPLY = f"{_THREAD} {_REPLY_BLOCK}:not({_REPLY_BLOCK} *)"
_COUNT_SUFFIX = re.compile(r"\s+-\s+[\d,]+\s+items?(?:\s+\([\d,]+\s+unread\))?$", re.I)
NOT_LISTED = (
    "Outlook could not find that message. List the folder or repeat the search "
    "that contains it, then use the message_id from that result."
)

_CONVERSATION_READY = """({selector, previous, messageId}) => {
    if (!location.pathname.startsWith('/mail/') ||
        !decodeURIComponent(location.pathname).endsWith('/id/' + messageId)) return false;
    return [...document.querySelectorAll(selector)].some(node =>
        !previous.has(node) && node.getClientRects().length &&
        getComputedStyle(node).visibility === 'visible'
    );
}"""

# Outlook drops the message from the address when it cannot open a link to it.
_LINK_SETTLED = """({selector, messageId}) => {
    if (!decodeURIComponent(location.pathname).endsWith('/id/' + messageId)) return 'refused';
    return [...document.querySelectorAll(selector)].some(node =>
        node.getClientRects().length && getComputedStyle(node).visibility === 'visible'
    ) && 'opened';
}"""

# Outlook states how many messages a conversation holds and renders them in turn.
_THREAD_RENDERED = """({thread, message, reply}) => {
    const shown = node => node.getClientRects().length > 0;
    const box = [...document.querySelectorAll(thread)].find(shown);
    const stated = box && (box.getAttribute('aria-label') || '').match(/^(\\d+) messages?$/i);
    if (!stated) return true;
    const rendered = [...document.querySelectorAll(message + ', ' + reply)].filter(shown).length;
    return rendered >= Number(stated[1]);
}"""


async def open_mail(page: Page) -> None:
    host = _https_host(page.url)
    if (
        host not in _OUTLOOK_HOSTS
        or area_of(page) != "mail"
        or not urlsplit(page.url).path.startswith("/mail/")
    ):
        url = f"https://{host}/mail/" if host in _OUTLOOK_HOSTS else _ENTRY_URL
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)


async def exit_search(page: Page) -> None:
    exit_button = page.get_by_role("button", name="Exit search", exact=True).first
    if await exit_button.is_visible():
        await exit_button.click(timeout=8000)
        await exit_button.wait_for(state="hidden", timeout=8000)


async def _folder_tree(page: Page) -> list[dict]:
    await page.locator('[role="treeitem"][aria-selected]:visible').first.wait_for(
        timeout=10_000
    )
    return await page.evaluate(FOLDER_TREE)


async def folders(page: Page) -> OutlookFolders:
    await open_mail(page)
    return OutlookFolders.model_validate({"folders": (await _folder_tree(page))[:200]})


async def messages_in_folder(
    page: Page, name: str, limit: int, *, pinned: PinnedFilter = "include"
) -> InboxSnapshot:
    from playwright.async_api import TimeoutError as BrowserTimeout
    from playwright.async_api import expect

    await open_mail(page)
    await exit_search(page)
    tree = await _folder_tree(page)
    # The folder list's old labels carried the item counts, so accept them as well.
    wanted = " ".join(_COUNT_SUFFIX.sub("", name.strip()).split()).casefold()
    matches = [folder for folder in tree if folder["path"].casefold() == wanted] or [
        folder for folder in tree if folder["name"].casefold() == wanted
    ]
    if not matches:
        raise OutlookError(
            f"Outlook has no folder named {name.strip()}. Its folders are: "
            + ", ".join(folder["path"] for folder in tree[:60])
            + "."
        )
    if len(matches) > 1:
        raise OutlookError(
            f"More than one Outlook folder is named {name.strip()}. Use one of these paths: "
            + ", ".join(folder["path"] for folder in matches)
            + "."
        )
    folder = matches[0]
    target = page.locator('[role="treeitem"]').nth(folder["index"])
    if not folder["selected"]:
        previous = await list_baseline(page)
        try:
            await target.click(timeout=8000)
            await expect(target).to_have_attribute(
                "aria-selected", "true", timeout=8000
            )
            # The previous folder's rows stay on screen until the new ones arrive.
            count = folder["item_count"]
            try:
                await new_list(
                    page,
                    previous,
                    timeout=8000 if count else 3000,
                    known_empty=count == 0,
                )
            except BrowserTimeout:
                pass
        finally:
            await previous.dispose()
    snapshot = await read_inbox(page, limit, current_list=True, pinned=pinned)
    snapshot.folder = folder["path"]
    if snapshot.view == "inbox" and folder["name"].casefold() != "inbox":
        snapshot.view = "folder"
    return snapshot


async def search(page: Page, query: str, limit: int) -> InboxSnapshot:
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import TimeoutError as BrowserTimeout

    if not query.strip():
        raise OutlookError("Enter an Outlook search query.")
    try:
        await open_mail(page)
        await page.bring_to_front()
        box = visible(
            page.get_by_role(
                "combobox", name=re.compile(r"^Search for email", re.I)
            ).or_(page.get_by_role("searchbox", name=re.compile(r"Search", re.I)))
        ).first
        submit = named(page.get_by_role("search"), "Search", "button")
        exit_button = page.get_by_role("button", name="Exit search", exact=True)
        for attempt in range(2):
            await exit_search(page)
            if attempt:
                await box.blur(timeout=8000)
            await box.click(timeout=8000)
            await box.fill(query, timeout=8000)
            previous = await list_baseline(page)
            try:
                if not attempt and await submit.count() == 1:
                    await submit.click(timeout=8000)
                else:
                    await box.press("Enter", timeout=8000)
                if await wait_visible(exit_button, timeout=3000):
                    try:
                        return await read_search_results(page, limit, previous)
                    except BrowserTimeout:
                        pass
            finally:
                await previous.dispose()
    except BrowserError:
        raise OutlookError("Outlook search did not finish loading.") from None
    raise OutlookError("Outlook did not display the search results.")


def _conversation_is_selected(page: Page, message_id: str) -> bool:
    path = unquote(urlsplit(page.url).path)
    return (
        _https_host(page.url) in _OUTLOOK_HOSTS
        and path.startswith("/mail/")
        and path.endswith("/id/" + message_id)
    )


def require_conversation(page: Page, message_id: str) -> None:
    if not _conversation_is_selected(page, message_id):
        raise OutlookError("Outlook did not open the requested conversation.")


async def show_message(
    page: Page, message_id: str, origin: tuple[str, str] | None
) -> bool:
    """Display a list that holds the message, so that its own row can be used.

    Outlook opens a link to a message only when the message is near the top of the
    folder named in the link. Any other message is reached through its row, in the
    folder or search that listed it.
    """
    await open_mail(page)
    row = message_row(page, message_id)
    if await row.count():
        return True
    lists = [("inbox", "")]
    if origin is None:
        if await seek_message_row(page, row):
            return True
    elif origin[0] != "inbox":
        lists.insert(0, origin)
    if await named(page, "Send", "button").count():
        # Changing the list would close a draft that is being written.
        return False
    for kind, value in lists:
        try:
            if kind == "search":
                await search(page, value, 1)
            elif kind == "folder":
                await messages_in_folder(page, value, 1)
            else:
                await exit_search(page)
                await read_inbox(page, 1)
        except OutlookError:
            continue
        if await seek_message_row(page, row):
            return True
    return False


async def open_conversation(page: Page, message_id: str) -> None:
    from playwright.async_api import Error as BrowserError

    await open_mail(page)
    host = _https_host(page.url)
    if host not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook sign-in is required.")

    reader = visible(page.locator(_READER)).first
    if _conversation_is_selected(page, message_id) and await reader.is_visible():
        return
    row = message_row(page, message_id)
    if await seek_message_row(page, row) and await row.count() == 1:
        previous = await page.evaluate_handle(
            """selector => new Set([...document.querySelectorAll(selector)]
                .filter(node => node.getClientRects().length &&
                    getComputedStyle(node).visibility === 'visible'))""",
            _READER,
        )
        try:
            await row.click(timeout=3500)
            ready = await page.wait_for_function(
                _CONVERSATION_READY,
                arg={
                    "selector": _READER,
                    "previous": previous,
                    "messageId": message_id,
                },
                timeout=8000,
            )
        except BrowserError:
            pass
        else:
            await ready.dispose()
            require_conversation(page, message_id)
            return
        finally:
            await previous.dispose()

    # No list on screen holds the message. A link still opens one near the top of the inbox.
    try:
        await page.goto(
            f"https://{host}/mail/0/inbox/id/{quote(message_id, safe='')}",
            wait_until="domcontentloaded",
            timeout=20_000,
        )
        settled = await page.wait_for_function(
            _LINK_SETTLED,
            arg={"selector": _READER, "messageId": message_id},
            timeout=12_000,
        )
        outcome = await settled.json_value()
    except BrowserError:
        outcome = None
    if outcome != "opened" or not _conversation_is_selected(page, message_id):
        raise OutlookError(NOT_LISTED)


async def _message_body(pane: Locator) -> str | None:
    from playwright.async_api import TimeoutError as BrowserTimeout

    page = pane.page
    body = visible(pane.and_(page.locator(_BODY)).or_(pane.locator(_BODY)))
    if not await body.count():
        expand = named(
            pane,
            re.compile(r"^(?:Expand(?: message)?|Show message)$", re.I),
            "button",
        ).and_(
            page.locator(':not([aria-expanded="true"], [aria-label="Message body"] *)')
        )
        if await expand.count() == 1:
            await expand.click(timeout=6000)
        if not await wait_visible(body, timeout=2500):
            return None

    element = body.first
    iframe = element.and_(page.locator("iframe"))
    frame_element = iframe.or_(element.locator("iframe:visible"))
    if await frame_element.count() == 1:
        handle = await frame_element.element_handle(timeout=5000)
        frame = await handle.content_frame() if handle is not None else None
        if frame is not None and _is_message_frame(frame.url):
            try:
                text = await frame.locator("body").inner_text(timeout=5000)
                if _is_message_frame(frame.url):
                    return text.strip()
            except BrowserTimeout:
                pass
    if await iframe.count():
        return None
    return (await element.inner_text(timeout=5000)).strip()


def _is_message_frame(url: str) -> bool:
    return url in ("", "about:blank", "about:srcdoc") or (
        _https_host(url) in _OUTLOOK_HOSTS
    )


async def conversation(
    page: Page,
    message_id: str,
    *,
    message_offset: int = 0,
    message_limit: int = 10,
    body_offset: int = 0,
    body_limit: int = 30_000,
) -> OutlookConversation:
    """Read native rendered message bodies and return explicit continuations."""
    from playwright.async_api import TimeoutError as BrowserTimeout

    await open_conversation(page, message_id)
    try:
        rendered = await page.wait_for_function(
            _THREAD_RENDERED,
            arg={"thread": _THREAD, "message": _MESSAGE, "reply": _AUTOMATIC_REPLY},
            timeout=3000,
        )
        await rendered.dispose()
    except BrowserTimeout:
        pass  # message_count then shows that Outlook displayed fewer than it counts.
    thread = visible(page.locator(_THREAD))
    stated = (
        await thread.first.get_attribute("aria-label") if await thread.count() else None
    )
    counted = re.fullmatch(r"(\d+) messages?", stated or "", re.I)
    subject_control = visible(page.locator('[id^="CONV_"][id$="_SUBJECT"]')).first
    subject = (
        (await subject_control.inner_text()).strip()
        if await subject_control.count()
        else None
    )
    replies = page.locator(_AUTOMATIC_REPLY)
    panes = visible(page.locator(_MESSAGE).or_(replies))
    if not await panes.count():
        panes = visible(page.locator(_RENDERED_BODY)).and_(
            page.locator(f":not(:is({_BODY}) *)")
        )
    total = await panes.count()
    stop = min(total, message_offset + message_limit)
    records = []
    attachments: list[str] = []
    for index in range(message_offset, stop):
        pane = panes.nth(index)
        body = await _message_body(pane)
        data = await pane.evaluate(
            """(pane, attachmentOptions) => {
                const text = selector => pane.querySelector(selector)?.innerText?.trim().slice(0, 800) || null;
                const buttons = [...pane.querySelectorAll('button[aria-label], [role=button][aria-label], button[title]')]
                    .filter(button => button.getClientRects().length)
                    .map(button => button.getAttribute('aria-label') || button.title);
                const options = [...pane.querySelectorAll(attachmentOptions)]
                    .filter(card => card.getClientRects().length)
                    .map(card => card.querySelector('[title]')?.getAttribute('title')?.trim())
                    .filter(Boolean);
                const from = pane.querySelector('[aria-label^="From: " i]')?.getAttribute('aria-label');
                return {
                    sender: text('[id$="_FROM"]') || (from ? from.slice(6).trim() : null),
                    received: text('[id$="_DATETIME"]'),
                    subject: text('[id$="_SUBJECT"]'),
                    attachment_labels: buttons,
                    attachments: options
                };
            }""",
            ATTACHMENT_OPTIONS,
        )
        data["automatic_reply"] = bool(await pane.and_(replies).count())
        attachments.extend(
            match[1]
            for label in data.pop("attachment_labels")
            if (match := _ATTACHMENT_LABEL.fullmatch(label.strip()))
        )
        attachments.extend(data.pop("attachments"))
        data["subject"] = data["subject"] or subject
        limit = body_offset + body_limit
        records.append(
            OutlookMessageBody(
                **data,
                body=body[body_offset:limit] if body is not None else None,
                body_length=len(body) if body is not None else None,
                next_body_offset=limit
                if body is not None and len(body) > limit
                else None,
            )
        )
    require_conversation(page, message_id)
    return OutlookConversation(
        message_id=message_id,
        subject=subject,
        message_count=int(counted[1]) if counted else None,
        messages=records,
        message_offset=message_offset,
        next_message_offset=stop if stop < total else None,
        attachments=list(dict.fromkeys(attachments)),
    )


async def fill_recipients(page: Page, to: list[str]) -> None:
    """Resolve recipients in the native address picker of an empty To field."""
    from playwright.async_api import TimeoutError as BrowserTimeout

    recipient = await unique_control(
        page.locator('[contenteditable="true"][aria-label="To"]'), "an empty To field"
    )
    if (await recipient.inner_text()).replace("\u200b", "").strip():
        raise OutlookError("Outlook opened a draft that already has recipients.")

    for address in to:
        await recipient.click(timeout=8000)
        await recipient.press_sequentially(address, timeout=15_000)
        exact_address = re.compile(
            r"(?<![\w.+@-])" + re.escape(address) + r"(?![\w.@-])", re.I
        )
        suggestion = page.locator('button[role="option"]:visible').filter(
            has_text=exact_address
        )
        try:
            await suggestion.first.wait_for(state="visible", timeout=10_000)
        except BrowserTimeout:
            raise OutlookError(
                "Outlook could not resolve the exact recipient in its address picker."
            ) from None
        if await suggestion.count() != 1:
            raise OutlookError("Outlook returned more than one match for a recipient.")
        await suggestion.click(timeout=8000)


async def compose_mail(page: Page, to: list[str], subject: str, body: str) -> None:
    """Open a new message and verify its recipients, subject, and body."""
    await open_mail(page)
    if await page.locator('[contenteditable="true"][aria-label="To"]:visible').count():
        raise OutlookError(
            "Finish the open Outlook draft before composing another message."
        )
    await page.get_by_role("button", name="New mail", exact=True).first.click(
        timeout=12_000
    )
    await fill_recipients(page, to)
    subject_field = page.get_by_role("textbox", name="Subject", exact=True)
    body_field = page.get_by_role("textbox", name="Message body", exact=True)
    await subject_field.fill(subject, timeout=8000)
    await body_field.fill(body, timeout=8000)
    if (
        await subject_field.input_value() != subject
        or (await body_field.inner_text()).strip() != body.strip()
    ):
        raise OutlookError(
            "Outlook did not retain the requested subject and message body."
        )


async def send_composed(page: Page) -> Literal["sent", "unconfirmed"]:
    from playwright.async_api import TimeoutError as BrowserTimeout

    send = await unique_control(
        page.get_by_role("button", name="Send", exact=True), "a Send control"
    )
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook left the mailbox before sending.")
    await send.click(timeout=8000)
    try:
        # A receipt from a previous send can still be visible in the reading pane.
        await gather(
            send.wait_for(state="hidden", timeout=12_000),
            page.get_by_text(
                re.compile(r"^(?:Message sent|Your message was sent)\b", re.I)
            ).first.wait_for(timeout=12_000),
        )
    except BrowserTimeout:
        return "unconfirmed"
    return "sent"


async def send_mail(
    page: Page, to: list[str], subject: str, body: str
) -> OutlookSendResult:
    """Compose a plain-text message, verify recipients and content, and submit once."""
    await compose_mail(page, to, subject, body)
    return OutlookSendResult(
        outcome=await send_composed(page), recipients=to, subject=subject
    )
