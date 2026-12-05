"""Perform targeted mail actions through native Outlook controls."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Literal

from shared.microsoft.login import _https_host

from ..controls import named, notice, unique_control, wait_visible
from .inbox import _LIST
from .messages import (
    ATTACHMENT_SIZE,
    compose_mail,
    fill_recipients,
    open_conversation,
    require_conversation,
    send_composed,
)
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


def _menu_item(page: Page, name: str) -> Locator:
    return named(page, name, "menuitem", "option")


def _message_row(page: Page, message_id: str) -> Locator:
    return page.locator(
        f':is({_LIST}) [role="option"][data-convid={json.dumps(message_id)}]'
    )


async def mark_read_state(
    page: Page, message_id: str, state: Literal["read", "unread"]
) -> OutlookMessageUpdate:
    await open_conversation(page, message_id)
    row = _message_row(page, message_id)
    action = f"Mark as {state}"
    inverse = "Mark as unread" if state == "read" else "Mark as read"
    proof = row.locator(
        f'button[title="{inverse}" i], button[aria-label="{inverse}" i]'
    )
    label = row.and_(page.locator(f'[aria-label^="{state} " i]'))
    if await proof.count() or await label.count():
        return OutlookMessageUpdate(message_id=message_id, outcome=state)

    toggle = row.locator(f'button[title="{action}" i], button[aria-label="{action}" i]')
    if await toggle.count() == 1:
        await row.hover(timeout=8000)
    elif await row.count() == 1:
        await row.click(button="right", timeout=8000)
        toggle = _menu_item(page, action)
    else:
        outside_rows = page.locator(':not([role="option"] *)')
        toggle = _button(page, action).and_(outside_rows)
        proof = _button(page, inverse).and_(outside_rows)
        if await proof.count() == 1:
            return OutlookMessageUpdate(message_id=message_id, outcome=state)

    control = await unique_control(toggle, f"the {action} control")
    require_conversation(page, message_id)
    await control.click(timeout=8000)
    observed = await wait_visible(proof.or_(label))
    return OutlookMessageUpdate(
        message_id=message_id, outcome=state if observed else "unconfirmed"
    )


async def move_message(
    page: Page, message_id: str, folder: str
) -> OutlookMessageUpdate:
    await open_conversation(page, message_id)
    receipt = notice(
        page,
        re.compile(
            rf"^(?:(?:Message|Conversation|\d+ items?) )?Moved to\s*:?\s*{re.escape(folder)}(?:\.|$|\s)",
            re.I,
        ),
    )
    await receipt.first.wait_for(state="hidden", timeout=8_000)
    move = await unique_control(_button(page, "Move to"), "a Move to control")
    require_conversation(page, message_id)
    await move.click(timeout=8000)
    destination = await unique_control(
        _menu_item(page, folder), f"the {folder} option in Move to"
    )
    require_conversation(page, message_id)
    other_selected = page.locator(
        f':is({_LIST}) [role="option"][aria-selected="true"][data-convid]'
        f":not([data-convid={json.dumps(message_id)}])"
    )
    if await other_selected.count():
        raise OutlookError(
            "Outlook selected additional messages. Select one message before moving it."
        )
    await destination.click(timeout=8000)
    return OutlookMessageUpdate(
        message_id=message_id,
        folder=folder,
        outcome="moved" if await wait_visible(receipt) else "unconfirmed",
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
    saved = await wait_visible(
        notice(
            page,
            re.compile(
                r"^(?:Draft saved|Saved to Drafts|Your draft was saved)\b", re.I
            ),
        )
    )
    return OutlookDraftResult(
        outcome="saved" if saved else "unconfirmed", recipients=to, subject=subject
    )


async def download_attachment(
    page: Page, message_id: str, attachment_name: str, destination: str
) -> OutlookAttachmentDownload:
    path = download_destination(destination)
    await open_conversation(page, message_id)
    download = _button(page, f"Download {attachment_name}")
    if not await download.count():
        attachment_label = re.compile(
            rf"^(?:Attachment[\s,:]+)?{re.escape(attachment_name)}{ATTACHMENT_SIZE}$",
            re.I,
        )
        attachment = await unique_control(
            page.get_by_role("button", name=attachment_label), "the named attachment"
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
