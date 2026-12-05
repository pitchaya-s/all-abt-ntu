"""Read the inbox DOM through the authenticated Outlook browser."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from shared.microsoft.login import _https_host

from ...models import InboxSnapshot
from ..session import OutlookError, _OUTLOOK_HOSTS, _mailbox_open

if TYPE_CHECKING:
    from playwright.async_api import Page


_INBOX = re.compile(r"^/mail/(?:\d+/)?inbox(?:/|$)", re.I)
_INBOX_FOLDER = re.compile(r"^Inbox\b", re.I)
_LIST = '[role="listbox"][aria-label^="message list" i], [role="listbox"][aria-label^="search results" i]'
_ROW = '[role="option"]'
_EMPTY = re.compile(
    r"^(?:Your inbox is empty|Nothing in this folder|Empty folder|You['’]re all caught up|No results found|We couldn['’]t find anything)[.!]?$",
    re.I,
)


async def _inbox_selected(page: Page) -> bool:
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        return False
    return (
        bool(_INBOX.match(urlsplit(page.url).path))
        or await page.get_by_role(
            "treeitem", name=_INBOX_FOLDER, selected=True
        ).first.is_visible()
    )


async def read_inbox(
    page: Page, limit: int, *, current_list: bool = False
) -> InboxSnapshot:
    """Read loaded message rows without opening messages or navigating their links."""
    from playwright.async_api import Error as BrowserError

    host = _https_host(page.url)
    if host not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook requires sign-in again.")
    try:
        if not current_list and not await _inbox_selected(page):
            await page.goto(
                f"https://{host}/mail/0/inbox/",
                wait_until="domcontentloaded",
                timeout=20_000,
            )
        listing = page.locator(f":is({_LIST}):visible").first
        empty = page.get_by_text(_EMPTY).first
        await listing.or_(empty).first.wait_for(state="visible", timeout=12_000)
        if (
            _https_host(page.url) not in _OUTLOOK_HOSTS
            or not urlsplit(page.url).path.startswith("/mail/")
            or (
                not current_list
                and (not await _inbox_selected(page) or not await _mailbox_open(page))
            )
        ):
            raise OutlookError("Outlook did not open the authenticated inbox.")
        if not await empty.is_visible():
            rows = listing.locator(_ROW + ":visible").first
            await rows.or_(empty).first.wait_for(state="visible", timeout=12_000)

        data = await page.evaluate(
            """({listSelector, rowSelector, limit}) => {
                const visible = node => node.getClientRects().length > 0 &&
                    getComputedStyle(node).visibility === 'visible';
                const clean = value => value?.replace(/[\\x00-\\x1f\\x7f\\ue000-\\uf8ff]/g, ' ')
                    .replace(/\\s+/g, ' ').trim().slice(0, 600) || null;
                const selected = [...document.querySelectorAll('[role=tab][aria-selected=true]')]
                    .map(tab => clean(tab.getAttribute('aria-label') || tab.innerText) || '');
                const view = selected.some(label => /^other\\b/i.test(label)) ? 'other' :
                    selected.some(label => /^focused\\b/i.test(label)) ? 'focused' : 'inbox';
                const list = [...document.querySelectorAll(listSelector)].find(visible);
                const rows = list ? [...list.querySelectorAll(rowSelector)].filter(row => {
                    const parentRow = row.parentElement?.closest(rowSelector);
                    return visible(row) && (!parentRow || !list.contains(parentRow));
                }) : [];
                const text = (row, field) => {
                    const element = row.querySelector(
                        `[data-testid="${field}"], [data-testid="message-${field}"], ` +
                        `[data-automationid="${field}"]`
                    );
                    return element && visible(element) ? clean(element.innerText) : null;
                };
                const senderName = row => {
                    const tooltip = [...row.querySelectorAll('[title]')].find(element =>
                        visible(element) && /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(element.title) &&
                        !element.closest('button,[role=button],[role=img],[role=checkbox]') &&
                        clean(element.innerText)
                    );
                    return text(row, 'sender') || clean(tooltip?.innerText);
                };
                const rowCount = rows[0]?.getAttribute('aria-setsize') || '';
                const total_in_view = /^\\d+$/.test(rowCount) ? Number(rowCount) : null;
                return {view, total_in_view, messages: rows.slice(0, limit).map(row => {
                    const label = clean(row.getAttribute('aria-label'));
                    const markRead = row.querySelector('button[title="Mark as read" i], [role=button][aria-label="Mark as read" i]');
                    const markUnread = row.querySelector('button[title="Mark as unread" i], [role=button][aria-label="Mark as unread" i]');
                    const unread = markRead || /^unread\\b/i.test(label || '') ? true :
                        markUnread || /^read\\b/i.test(label || '') ? false : null;
                    return {
                        message_id: row.getAttribute('data-convid'),
                        sender: senderName(row),
                        subject: text(row, 'subject'),
                        received: clean(row.querySelector('time')?.innerText) || text(row, 'received'),
                        preview: text(row, 'preview'),
                        unread,
                        display_lines: row.innerText.split('\\n').map(clean).filter(Boolean).slice(0, 8),
                        accessible_label: label,
                    };
                })};
            }""",
            {"listSelector": _LIST, "rowSelector": _ROW, "limit": limit},
        )
        if _https_host(page.url) not in _OUTLOOK_HOSTS or (
            not current_list and not await _inbox_selected(page)
        ):
            raise OutlookError("Outlook left the inbox while it was being read.")
        if not data["messages"] and not await empty.is_visible():
            raise OutlookError("Outlook did not render any inbox rows.")
        return InboxSnapshot.model_validate(data)
    except BrowserError:
        raise OutlookError(
            "Outlook's inbox did not finish loading. Check sign-in and retry."
        ) from None
