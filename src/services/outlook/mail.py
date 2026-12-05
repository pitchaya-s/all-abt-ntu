"""Read Outlook folders, searches and conversations through the web UI."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import quote, unquote, urlsplit

from shared.microsoft.login import _https_host

from .inbox import read_inbox
from .models import (
    InboxSnapshot,
    OutlookConversation,
    OutlookFolders,
    OutlookSendResult,
)
from .session import OutlookError, _ENTRY_URL, _OUTLOOK_HOSTS

if TYPE_CHECKING:
    from playwright.async_api import Page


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
    from playwright.async_api import expect

    await open_mail(page)
    await exit_search(page)
    await page.bring_to_front()
    box = (
        page.get_by_role("combobox", name=re.compile(r"^Search for email", re.I))
        .or_(page.get_by_role("searchbox", name=re.compile(r"Search", re.I)))
        .first
    )
    await box.blur(timeout=8000)
    await box.click(timeout=10_000)
    await expect(box).to_have_attribute("aria-expanded", "true", timeout=8000)
    await box.fill(query, timeout=10_000)
    await expect(box).to_have_value(query, timeout=8000)
    await box.press("Enter", timeout=8000)
    await expect(box).to_have_attribute("aria-expanded", "false", timeout=12_000)
    await page.get_by_role("button", name="Exit search", exact=True).first.wait_for(
        timeout=8000
    )
    return await read_inbox(page, limit, current_list=True)


async def conversation(page: Page, message_id: str) -> OutlookConversation:
    await open_mail(page)
    host = _https_host(page.url)
    if host not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook sign-in is required.")
    await page.goto(
        f"https://{host}/mail/0/inbox/id/{quote(message_id, safe='')}",
        wait_until="domcontentloaded",
        timeout=20_000,
    )
    selector = '[aria-label="Email message"], [aria-label="Message body"]'
    await page.locator(selector).first.wait_for(timeout=12_000)
    if _https_host(page.url) not in _OUTLOOK_HOSTS or not unquote(
        urlsplit(page.url).path
    ).endswith("/id/" + message_id):
        raise OutlookError("Outlook did not open the requested conversation.")
    data = await page.evaluate(
        """() => {
            const text = (element, max = 800) => element?.innerText?.trim().slice(0, max) || null;
            const panes = [...document.querySelectorAll('[aria-label="Email message"]')];
            const subject = text(document.querySelector('[id^="CONV_"][id$="_SUBJECT"]'));
            const messages = (panes.length ? panes : [...document.querySelectorAll('[aria-label="Message body"]')])
                .filter(pane => pane.getClientRects().length).slice(0, 30).map(pane => ({
                    sender: text(pane.querySelector('[id$="_FROM"]')),
                    received: text(pane.querySelector('[id$="_DATETIME"]')),
                    subject: text(pane.querySelector('[id$="_SUBJECT"]')) || subject,
                    body: text(pane.matches('[aria-label="Message body"]') ? pane :
                        pane.querySelector('[aria-label="Message body"]'), 30000)
                }));
            return {subject, messages};
        }"""
    )
    return OutlookConversation.model_validate({"message_id": message_id, **data})


async def send_mail(
    page: Page, to: list[str], subject: str, body: str
) -> OutlookSendResult:
    """Compose a plain-text message, verify recipients and content, and submit once."""
    from playwright.async_api import TimeoutError as BrowserTimeout

    await open_mail(page)
    recipient = page.locator('[contenteditable="true"][aria-label="To"]:visible')
    if await recipient.count():
        raise OutlookError(
            "Finish the open Outlook draft before composing another message."
        )
    await page.get_by_role("button", name="New mail", exact=True).first.click(
        timeout=12_000
    )
    await recipient.wait_for(state="visible", timeout=10_000)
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
    send = page.get_by_role("button", name="Send", exact=True)
    if _https_host(page.url) not in _OUTLOOK_HOSTS or await send.count() != 1:
        raise OutlookError("Outlook did not show a unique Send control.")
    await send.click(timeout=8000)
    try:
        await page.get_by_text(
            re.compile(r"^(?:Message sent|Your message was sent)\b", re.I)
        ).first.wait_for(timeout=12_000)
    except BrowserTimeout:
        return OutlookSendResult(outcome="unconfirmed", recipients=to, subject=subject)
    return OutlookSendResult(outcome="sent", recipients=to, subject=subject)
