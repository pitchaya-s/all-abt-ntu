"""Perform targeted mail actions through native Outlook controls."""

from __future__ import annotations

import json
import re
import time
from contextlib import suppress
from typing import TYPE_CHECKING, Literal

from all_abt_ntu.shared.microsoft.login import _https_host

from ..controls import named, notice, unique_control, visible, wait_visible
from .inbox import (
    _LIST,
    _require_mail,
    message_row,
    row_state,
    rows_on_screen,
    seek_message_row,
)
from .messages import (
    ATTACHMENT_OPTIONS,
    ATTACHMENT_SIZE,
    NOT_LISTED,
    _READER,
    compose_mail,
    message_panes,
    open_conversation,
    open_mail,
    require_conversation,
    send_composed,
    show_whole,
)
from .recipients import fill_recipients
from ...models import (
    OutlookAttachmentDownload,
    OutlookDraftResult,
    OutlookForwardResult,
    OutlookMessageUpdate,
    OutlookReplyResult,
)
from ..session import OutlookError, _OUTLOOK_HOSTS
from ..workspace import download_destination, save_download

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


def _button(page: Page, name: str) -> Locator:
    return named(page, name, "button")


def _menu_item(page: Page, name: str | re.Pattern[str]) -> Locator:
    return named(page, name, "menuitem", "option")


_FOLDER_FINDER = 'input[placeholder="Search for a folder" i], input[aria-label="Search for a folder" i]'


# The control a row offers to pin it. A pinned row offers "Unpin" in its place.
_PIN = "Keep this message at the top of your folder"


def _row_control(name: str) -> str:
    return (
        f':is(button, [role="button"]):is([title="{name}" i], [aria-label="{name}" i])'
        ':not([role="option"] [role="option"] *)'
    )


async def _verify_change(
    control: Locator, proof: Locator, *, timeout: int = 3000
) -> bool:
    from playwright.async_api import Error as BrowserError

    # A timeout during the click can occur after Outlook receives it.
    with suppress(BrowserError):
        await control.click(timeout=3500)
    try:
        return await wait_visible(proof, timeout=timeout)
    except BrowserError:
        return False


async def _use_row_control(
    row: Locator,
    action: str,
    proof: Locator,
    *,
    menu: str | None = None,
    timeout: int = 3000,
) -> bool:
    """Use a row's own control, or its menu item, unless the row already shows proof."""
    if await row.count() != 1:
        raise OutlookError("Outlook could not identify a single message row.")
    page = row.page
    if await proof.count():
        return True

    control = row.locator(_row_control(action))
    if await control.count():
        await row.scroll_into_view_if_needed(timeout=3500)
        await row.hover(timeout=3500)
        # Outlook shows a row's controls a moment after the pointer reaches it.
        await wait_visible(control, timeout=1500)
    control = visible(control)
    # Outlook can expose two inline buttons for the same action on hover.
    if await control.count() != 1:
        await row.click(button="right", timeout=3500)
        selected = page.locator(
            f':is({_LIST}):visible [role="option"][data-convid][aria-selected="true"]:visible'
        )
        if await selected.count() > await selected.and_(row).count():
            await page.keyboard.press("Escape")
            raise OutlookError(
                "Outlook selected additional messages. Select one message first."
            )
        try:
            control = await unique_control(
                named(page.get_by_role("menu"), menu or action, "menuitem"),
                f"the {menu or action} menu item",
                timeout=3000,
            )
        except OutlookError:
            await page.keyboard.press("Escape")
            raise
    _require_mail(page)
    return await _verify_change(control, proof, timeout=timeout)


async def _mark_list_row(row: Locator, state: str, action: str, inverse: str) -> bool:
    page = row.page
    label = row.and_(page.locator(f'[aria-label^="{state} " i]'))
    proof = row.filter(has=page.locator(_row_control(inverse))).or_(
        label.filter(has_not=page.locator(_row_control(action)))
    )
    return await _use_row_control(row, action, proof)


async def settle_read_state(
    page: Page, message_id: str, was_unread: bool | None, mark_read: bool
) -> bool | None:
    """Leave an opened message unread as it was found, or mark it read.

    Returns whether it is unread afterwards, or None when its row is not on screen.
    Outlook marks an open message as read at once, after a delay, or when another
    message is selected, as the mailbox is set up. Closing it first keeps a later
    selection from marking it.
    """
    from playwright.async_api import Error as BrowserError

    row = message_row(page, message_id)
    try:
        if await row.count() != 1:
            return None
        if mark_read:
            if await _mark_list_row(row, "Read", "Mark as read", "Mark as unread"):
                return False
        elif was_unread and not await named(page, "Send", "button").count():
            reader = visible(page.locator(_READER)).first
            for _ in range(2):
                if not await reader.is_visible():
                    break
                await page.keyboard.press("Escape")
                with suppress(BrowserError):
                    await reader.wait_for(state="hidden", timeout=1500)
            state = await row_state(page, message_id)
            if state is not None and state["unread"] is False:
                await _mark_list_row(row, "Unread", "Mark as unread", "Mark as read")
        state = await row_state(page, message_id)
    except (BrowserError, OutlookError):
        return None
    return state["unread"] if state is not None else None


async def set_pinned(page: Page, message_id: str, pinned: bool) -> OutlookMessageUpdate:
    """Pin or unpin a message from its row, which does not open or mark it."""
    from playwright.async_api import Error as BrowserError

    await open_mail(page)
    _require_mail(page)
    row = message_row(page, message_id)
    if not await seek_message_row(page, row):
        raise OutlookError(NOT_LISTED)
    is_pinned = row.filter(has=page.locator(_row_control("Unpin")))
    try:
        # The row moves when its pin changes, often out of the rows on screen.
        if pinned:
            observed = await _use_row_control(
                row, _PIN, is_pinned, menu="Pin", timeout=1500
            )
            if not observed and await seek_message_row(page, row):
                observed = await wait_visible(is_pinned, timeout=2500)
        else:
            unpinned = row.filter(has=page.locator(_row_control(_PIN)))
            # A row that has gone back to its place by date shows no control to wait
            # for, so the wait for one is short.
            observed = await _use_row_control(row, "Unpin", unpinned, timeout=250)
            if not observed:
                await is_pinned.wait_for(state="detached", timeout=3000)
                observed = True
    except BrowserError:
        observed = False
    _require_mail(page)
    state: Literal["pinned", "unpinned"] = "pinned" if pinned else "unpinned"
    return OutlookMessageUpdate(
        message_id=message_id, outcome=state if observed else "unconfirmed"
    )


async def mark_read_state(
    page: Page, message_id: str, state: Literal["read", "unread"]
) -> OutlookMessageUpdate:
    from playwright.async_api import Error as BrowserError

    await open_mail(page)
    _require_mail(page)
    row = message_row(page, message_id)
    action = f"Mark as {state}"
    inverse = "Mark as unread" if state == "read" else "Mark as read"
    if await seek_message_row(page, row):
        observed = await _mark_list_row(row, state, action, inverse)
    else:
        # Opening a conversation can itself mark it as read. If Outlook loses
        # the target or its controls after navigation, the state is uncertain.
        await open_conversation(page, message_id)
        observed = False
        try:
            if await row.count():
                observed = await _mark_list_row(row, state, action, inverse)
            else:
                outside_message = page.locator(
                    ':not([role="option"] *, [aria-label="Message body"] *)'
                )
                proof = _button(page, inverse).and_(outside_message)
                observed = await proof.count() == 1
                if not observed:
                    control = await unique_control(
                        _button(page, action).and_(outside_message),
                        f"the {action} control",
                        timeout=3000,
                    )
                    require_conversation(page, message_id)
                    observed = await _verify_change(control, proof)
        except (BrowserError, OutlookError):
            _require_mail(page)
    return OutlookMessageUpdate(
        message_id=message_id, outcome=state if observed else "unconfirmed"
    )


async def move_message(
    page: Page, message_id: str, folder: str
) -> OutlookMessageUpdate:
    from playwright.async_api import Error as BrowserError

    await open_conversation(page, message_id)
    # Outlook says "Archived" and "Deleted" for those two folders.
    said = [rf"Moved to\s*:?\s*{re.escape(folder)}"]
    said += {"archive": ["Archived"], "deleted items": ["Deleted"]}.get(
        folder.casefold(), []
    )
    receipt = notice(
        page,
        re.compile(
            rf"^(?:(?:Message|Conversation|\d+ items?) )?(?:{'|'.join(said)})(?:\.|$|\s)",
            re.I,
        ),
    )
    await receipt.first.wait_for(state="hidden", timeout=8_000)
    unread = {row["message_id"]: row["unread"] for row in await rows_on_screen(page)}
    move = await unique_control(_button(page, "Move to"), "a Move to control")
    require_conversation(page, message_id)
    await move.click(timeout=8000)
    wanted = re.compile(rf"^\s*{re.escape(folder.strip())}\s*$", re.I)
    option = _menu_item(page, wanted)
    try:
        if not await wait_visible(option, timeout=1500):
            # The menu lists a few folders. Any other is found by typing its name,
            # which also offers to create a folder of that name, in quotation marks.
            finder = visible(page.locator(_FOLDER_FINDER))
            if await finder.count() == 1:
                with suppress(BrowserError):
                    await finder.fill(folder.strip(), timeout=4000)
        destination = await unique_control(
            option, f"the {folder} option in Move to", timeout=2500
        )
    except OutlookError:
        with suppress(BrowserError):
            await page.keyboard.press("Escape")
        raise
    require_conversation(page, message_id)
    chosen = page.locator(
        f':is({_LIST}) [role="option"][aria-selected="true"][data-convid]'
    )
    other_selected = chosen.and_(
        page.locator(f":not([data-convid={json.dumps(message_id)}])")
    )
    if await other_selected.count():
        raise OutlookError(
            "Outlook selected additional messages. Select one message before moving it."
        )
    await destination.click(timeout=8000)
    # Outlook confirms with a notice, and the message leaves the list it was in.
    # A list that is itself gone, as when the page was replaced, shows neither.
    row = message_row(page, message_id)
    listing = page.locator(f":is({_LIST}):visible")
    moved = left = False
    absent = 0
    deadline = time.monotonic() + 10
    while not left and time.monotonic() < deadline:
        gone = not await row.count() and bool(await listing.count())
        absent = absent + 1 if gone else 0
        left = absent >= 2
        if not moved and (left or await visible(receipt).count()):
            moved = True
            # The notice can come a moment before the list drops the row.
            deadline = min(deadline, time.monotonic() + 3)
        if not left:
            await page.wait_for_timeout(250)
    if left:
        # Outlook then opens the message that follows, which would mark it as read.
        with suppress(BrowserError):
            await chosen.first.wait_for(state="attached", timeout=1500)
            following = await chosen.first.get_attribute("data-convid")
            if following and following != message_id:
                await settle_read_state(page, following, unread.get(following), False)
    return OutlookMessageUpdate(
        message_id=message_id,
        folder=folder,
        outcome="moved" if moved else "unconfirmed",
    )


async def _open_followup(page: Page, message_id: str, action: str) -> None:
    if await _button(page, "Send").count():
        raise OutlookError(
            "Finish the open Outlook draft before starting another message."
        )
    await open_conversation(page, message_id)
    control = _button(page, action)
    in_message = control.and_(page.locator('[aria-label="Email message"] *'))
    if await in_message.count() == 1:
        control = in_message
    control = await unique_control(control, f"the {action} control")
    require_conversation(page, message_id)
    await control.click(timeout=8000)


async def _fill_followup(page: Page, body: str) -> None:
    editor = await unique_control(
        page.get_by_role("textbox", name="Message body", exact=True), "a message editor"
    )
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook left the mailbox before composing the message.")
    if not body:
        return
    original_body = (await editor.inner_text()).strip().replace("\r\n", "\n")
    expected = body.strip().replace("\r\n", "\n")
    if original_body:
        await editor.evaluate(
            """editor => {
                editor.focus();
                const range = document.createRange();
                range.selectNodeContents(editor);
                range.collapse(true);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
            }"""
        )
        await page.keyboard.insert_text(body + "\n\n")
    else:
        await editor.fill(body, timeout=8000)
    actual = (await editor.inner_text()).strip().replace("\r\n", "\n")
    retained = (
        actual.startswith(expected + "\n")
        and actual[len(expected) :].strip() == original_body
        if original_body
        else actual == expected
    )
    if not retained:
        raise OutlookError("Outlook did not retain the requested message text.")


async def reply(
    page: Page, message_id: str, body: str, *, reply_all: bool = False
) -> OutlookReplyResult:
    await _open_followup(page, message_id, "Reply all" if reply_all else "Reply")
    await _fill_followup(page, body)
    return OutlookReplyResult(message_id=message_id, outcome=await send_composed(page))


async def forward(
    page: Page, message_id: str, to: list[str], body: str
) -> OutlookForwardResult:
    await _open_followup(page, message_id, "Forward")
    await fill_recipients(page, to)
    await _fill_followup(page, body)
    return OutlookForwardResult(
        message_id=message_id, recipients=to, outcome=await send_composed(page)
    )


async def create_draft(
    page: Page, to: list[str], subject: str, body: str
) -> OutlookDraftResult:
    await compose_mail(page, to, subject, body)
    save_draft = _button(page, "Save draft").or_(_menu_item(page, "Save draft"))
    if not await save_draft.first.is_visible():
        options = await unique_control(
            page.get_by_role("tab", name="Options", exact=True).or_(
                _button(page, "Options")
            ),
            "an Options control for the draft",
        )
        await options.click(timeout=8000)
    save = await unique_control(save_draft, "a Save draft control")
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook left the mailbox before saving the draft.")
    await save.click(timeout=8000)
    toast = notice(
        page,
        re.compile(r"^(?:Draft saved|Saved to Drafts|Your draft was saved)\b", re.I),
    )
    # Outlook on the web also displays a save status beside this draft's subject.
    status = (
        named(page, "Subject", "textbox")
        .locator("xpath=..")
        .get_by_text(re.compile(r"^Draft saved at\b", re.I))
    )
    saved = await wait_visible(toast.or_(status))
    return OutlookDraftResult(
        outcome="saved" if saved else "unconfirmed", recipients=to, subject=subject
    )


async def download_attachment(
    page: Page,
    message_id: str,
    attachment_name: str,
    destination: str,
    message_offset: int | None = None,
    item_id: str | None = None,
) -> OutlookAttachmentDownload:
    from playwright.async_api import TimeoutError as BrowserTimeout

    path = download_destination(destination)
    await open_conversation(page, message_id)
    # A file in a message that Outlook folded is not on screen until it is opened.
    await show_whole(page)
    panes, _ = await message_panes(page)
    shown = await panes.count()
    if item_id is not None:
        marked = page.locator(f"[id^={json.dumps('MSG_' + item_id + '_')}]")
        places = [
            index
            for index in range(shown)
            if await panes.nth(index).locator(marked).count()
        ]
        if len(places) != 1:
            raise OutlookError(
                "Outlook shows no message with that item_id in this conversation. "
                "Read the conversation again for its item_id values."
            )
        message_offset = places[0]
    if message_offset is not None and message_offset >= shown:
        raise OutlookError(
            f"Outlook shows {shown} messages in this conversation, counted from 0."
        )
    where = panes if message_offset is None else panes.nth(message_offset)
    download = _button(page, f"Download {attachment_name}")
    if message_offset is not None:
        download = download.and_(where.locator("*"))
    if not await download.count():
        attachment_label = re.compile(
            rf"^(?:Attachment[\s,:]+)?{re.escape(attachment_name)}{ATTACHMENT_SIZE}$",
            re.I,
        )
        named_file = page.get_by_title(attachment_name, exact=True)
        # The card of a picture names it in its label alone.
        named_card = page.get_by_role(
            "option",
            name=re.compile(
                rf"^{re.escape(attachment_name)}\s+Open{ATTACHMENT_SIZE}\s*$", re.I
            ),
        )

        def cards(scope: Locator) -> Locator:
            options = scope.locator(ATTACHMENT_OPTIONS)
            return visible(options.filter(has=named_file).or_(options.and_(named_card)))

        labelled = page.get_by_role("button", name=attachment_label)
        if message_offset is not None:
            labelled = labelled.and_(where.locator("*"))
        attachment = visible(cards(where).or_(labelled))
        try:
            await attachment.first.wait_for(timeout=8000)
        except BrowserTimeout:
            raise OutlookError("Outlook did not show the named attachment.") from None
        if await attachment.count() != 1:
            holders = [
                str(index)
                for index in range(shown)
                if await cards(panes.nth(index)).count()
            ]
            if message_offset is None and len(holders) > 1:
                raise OutlookError(
                    "More than one message of this conversation has a file with that "
                    f"name: messages {', '.join(holders)}, counted from 0. Pass "
                    "message_offset to choose one."
                )
            raise OutlookError(
                "Outlook showed more than one attachment with that name."
            )
        await attachment.click(button="right", timeout=8000)
        download = _menu_item(page, "Download").or_(_button(page, "Download"))
    control = await unique_control(
        download, "a download control for the named attachment"
    )
    require_conversation(page, message_id)
    saved = await save_download(page, control, path, filename=attachment_name)
    return OutlookAttachmentDownload(
        message_id=message_id, attachment_name=attachment_name, file_saved=saved
    )
