"""Read Outlook folders, searches and conversations through the web UI."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal
from urllib.parse import quote, unquote, urlsplit

from shared.microsoft.login import _https_host

from ..controls import named, unique_control, visible, wait_visible
from .inbox import read_inbox, read_search_results, search_baseline
from ...models import (
    InboxSnapshot,
    OutlookConversation,
    OutlookFolders,
    OutlookMessageBody,
    OutlookSendResult,
)
from ..session import OutlookError, _ENTRY_URL, _OUTLOOK_HOSTS

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


ATTACHMENT_SIZE = r"(?:[,\s]+\d+(?:[.,]\d+)?\s*(?:bytes?|[KMGT]?B))?"
_ATTACHMENT_LABEL = re.compile(rf"^Attachment[\s,:]+(.+?){ATTACHMENT_SIZE}$", re.I)
_MESSAGE = '[aria-label="Email message"]'
_BODY = '[aria-label="Message body"], [data-testid="message-body"], iframe[title="Message body" i]'


async def open_mail(page: Page) -> None:
    if _https_host(page.url) not in _OUTLOOK_HOSTS or not urlsplit(
        page.url
    ).path.startswith("/mail/"):
        await page.goto(_ENTRY_URL, wait_until="domcontentloaded", timeout=20_000)


async def exit_search(page: Page) -> None:
    exit_button = page.get_by_role("button", name="Exit search", exact=True).first
    if await exit_button.is_visible():
        await exit_button.click(timeout=8000)
        await exit_button.wait_for(state="hidden", timeout=8000)


async def folders(page: Page) -> OutlookFolders:
    await open_mail(page)
    nodes = page.locator('[role="treeitem"][aria-selected]:visible')
    await nodes.first.wait_for(timeout=10_000)
    result = await nodes.evaluate_all(
        """nodes => nodes.slice(0, 200).map(node => ({
            name: (node.title || node.getAttribute('aria-label') || node.innerText).trim(),
            selected: node.getAttribute('aria-selected') === 'true'
        })).filter(item => item.name)"""
    )
    return OutlookFolders.model_validate({"folders": result})


async def messages_in_folder(page: Page, name: str, limit: int) -> InboxSnapshot:
    from playwright.async_api import expect

    await open_mail(page)
    await exit_search(page)
    nodes = page.locator('[role="treeitem"][aria-selected]:visible')
    await nodes.first.wait_for(timeout=10_000)
    names = await nodes.evaluate_all(
        "nodes => nodes.map(n => (n.title || n.getAttribute('aria-label') || n.innerText).trim())"
    )
    matches = [
        index
        for index, label in enumerate(names)
        if label.casefold() == name.strip().casefold()
    ]
    if len(matches) != 1:
        raise OutlookError("Choose a unique Outlook folder name from the folder list.")
    target = nodes.nth(matches[0])
    if await target.get_attribute("aria-selected") != "true":
        await target.click(timeout=8000)
        await expect(target).to_have_attribute("aria-selected", "true", timeout=8000)
    return await read_inbox(page, limit, current_list=True)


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
        exit_button = page.get_by_role("button", name="Exit search", exact=True)
        for attempt in range(2):
            await exit_search(page)
            if attempt:
                await box.blur(timeout=8000)
            await box.click(timeout=8000)
            await box.fill(query, timeout=8000)
            previous = await search_baseline(page)
            try:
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


def require_conversation(page: Page, message_id: str) -> None:
    path = unquote(urlsplit(page.url).path)
    if (
        _https_host(page.url) not in _OUTLOOK_HOSTS
        or not path.startswith("/mail/")
        or not path.endswith("/id/" + message_id)
    ):
        raise OutlookError("Outlook did not open the requested conversation.")


async def open_conversation(page: Page, message_id: str) -> None:
    await open_mail(page)
    host = _https_host(page.url)
    if host not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook sign-in is required.")
    await page.goto(
        f"https://{host}/mail/0/inbox/id/{quote(message_id, safe='')}",
        wait_until="domcontentloaded",
        timeout=20_000,
    )
    await visible(page.locator(f"{_MESSAGE}, {_BODY}")).first.wait_for(timeout=12_000)
    require_conversation(page, message_id)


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
    await open_conversation(page, message_id)
    subject_control = page.locator('[id^="CONV_"][id$="_SUBJECT"]').first
    subject = (
        (await subject_control.inner_text()).strip()
        if await subject_control.count()
        else None
    )
    panes = visible(page.locator(_MESSAGE))
    if not await panes.count():
        panes = visible(page.locator(_BODY)).and_(page.locator(f":not(:is({_BODY}) *)"))
    total = await panes.count()
    stop = min(total, message_offset + message_limit)
    records = []
    labels = []
    for index in range(message_offset, stop):
        pane = panes.nth(index)
        body = await _message_body(pane)
        data = await pane.evaluate(
            """pane => {
                const text = selector => pane.querySelector(selector)?.innerText?.trim().slice(0, 800) || null;
                return {
                    sender: text('[id$="_FROM"]'),
                    received: text('[id$="_DATETIME"]'),
                    subject: text('[id$="_SUBJECT"]'),
                    attachments: [...pane.querySelectorAll('button[aria-label], [role=button][aria-label], button[title]')]
                        .filter(button => button.getClientRects().length)
                        .map(button => button.getAttribute('aria-label') || button.title)
                };
            }"""
        )
        labels.extend(data.pop("attachments"))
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
        messages=records,
        message_offset=message_offset,
        next_message_offset=stop if stop < total else None,
        attachments=list(
            dict.fromkeys(
                match[1]
                for label in labels
                if (match := _ATTACHMENT_LABEL.fullmatch(label.strip()))
            )
        ),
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
        await recipient.press_sequentially(address, delay=25, timeout=15_000)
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
        await page.get_by_text(
            re.compile(r"^(?:Message sent|Your message was sent)\b", re.I)
        ).first.wait_for(timeout=12_000)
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
