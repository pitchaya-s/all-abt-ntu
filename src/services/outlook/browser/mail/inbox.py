"""Read Outlook's message lists without opening the messages."""

from __future__ import annotations

import re
from contextlib import suppress
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from shared.microsoft.login import _https_host

from ...models import InboxSnapshot
from ..controls import visible
from ..session import OutlookError, _OUTLOOK_HOSTS, _mailbox_open

if TYPE_CHECKING:
    from playwright.async_api import ElementHandle, JSHandle, Page


_INBOX = re.compile(r"^/mail/(?:\d+/)?inbox(?:/|$)", re.I)
_INBOX_FOLDER = re.compile(r"^Inbox\b", re.I)
_LIST = '[role="listbox"][aria-label^="message list" i], [role="listbox"][aria-label^="search results" i]'
_ROW = '[role="option"]'
_EMPTY = re.compile(
    r"^(?:Your inbox is empty|Nothing in this folder|Empty folder|You['’]re all caught up)[.!]?$",
    re.I,
)
_NO_SEARCH_RESULTS = re.compile(
    r"^(?:No (?:search )?results found|We (?:couldn['’]t|didn['’]t) find anything|"
    r"We (?:couldn['’]t|didn['’]t) find any (?:results|matches)(?: for .+)?)[.!]?$",
    re.I,
)

_VIEW = r"""() => {
    const tabs = [...document.querySelectorAll('[role=tab][aria-selected=true]')]
        .map(node => (node.getAttribute('aria-label') || node.innerText || '').trim());
    const view = tabs.some(label => /^other\b/i.test(label)) ? 'other' :
        tabs.some(label => /^focused\b/i.test(label)) ? 'focused' : 'inbox';
    const counts = new Set();
    for (const row of document.querySelectorAll('[role=treeitem]')) {
        if (!row.getClientRects().length) continue;
        const labels = [row.getAttribute('aria-label'), row.title, row.innerText].filter(Boolean);
        if (!labels.some(label => /^Inbox\b/i.test(label.trim()))) continue;
        for (const label of labels) {
            const count = label.match(/\b([\d,]+)\s+unread\b/i) || label.trim().match(/^Inbox[\s,:]+([\d,]+)$/i);
            if (count) counts.add(Number(count[1].replace(/,/g, '')));
        }
    }
    return {view, inbox_unread_count: counts.size === 1 ? [...counts][0] : null};
}"""

_SCROLL_CONTAINER = """list => {
    const virtuoso = list.querySelector('[data-testid="virtuoso-scroller"]');
    if (virtuoso && virtuoso.clientHeight) return virtuoso;
    const items = list.querySelectorAll('[role=option]');
    const lastRow = items[items.length - 1];
    for (let node = items[0]?.parentElement || list; node && node !== document.body;
        node = node.parentElement) {
        if (node.clientHeight && /^(auto|scroll)$/.test(getComputedStyle(node).overflowY) &&
            node.contains(lastRow)) return node;
    }
    return null;
}"""

_READ_ROWS = r"""(list, scroller) => {
    const visible = node => node && node.getClientRects().length > 0 &&
        getComputedStyle(node).visibility === 'visible';
    const clean = value => value?.replace(/[\x00-\x08\x0b-\x1f\x7f\ue000-\uf8ff]/g, ' ')
        .replace(/\s+/g, ' ').trim().slice(0, 600) || null;
    const rows = [...list.querySelectorAll('[role=option]')].filter(row => {
        const parent = row.parentElement?.closest('[role=option]');
        return visible(row) && (!parent || !list.contains(parent));
    });
    const text = (row, field) => {
        const element = row.querySelector(
            '[data-testid="' + field + '"], [data-testid="message-' + field + '"], ' +
            '[data-automationid="' + field + '"]'
        );
        return visible(element) ? clean(element.innerText) : null;
    };
    const senderName = row => {
        const tooltip = [...row.querySelectorAll('[title]')].find(element =>
            visible(element) && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(element.title) &&
            !element.closest('button,[role=button],[role=img],[role=checkbox]') &&
            clean(element.innerText)
        );
        return text(row, 'sender') || clean(tooltip?.innerText);
    };
    const positive = value => /^[1-9]\d*$/.test(value || '') && Number.isSafeInteger(Number(value));
    const viewportTop = scroller ? scroller.getBoundingClientRect().top - scroller.scrollTop : 0;
    return {
        busy: !!list.closest('[aria-busy=true]') ||
            [...list.querySelectorAll('[aria-busy=true], [role=progressbar]')].some(visible),
        totals: rows.map(row => row.getAttribute('aria-setsize')).filter(positive).map(Number),
        rows: rows.map(row => {
            const label = clean(row.getAttribute('aria-label'));
            const markRead = row.querySelector('button[title="Mark as read" i], [role=button][aria-label="Mark as read" i]');
            const markUnread = row.querySelector('button[title="Mark as unread" i], [role=button][aria-label="Mark as unread" i]');
            const unread = markRead || /^unread\b/i.test(label || '') ? true :
                markUnread || /^read\b/i.test(label || '') ? false : null;
            const messageId = row.getAttribute('data-convid');
            const position = row.getAttribute('aria-posinset');
            const expansion = row.getAttribute('aria-expanded') ||
                row.querySelector('[aria-expanded][aria-label*="conversation" i]')?.getAttribute('aria-expanded');
            const collapsed = /^(?:(?:read|unread)[\s,:]+)?collapsed\b/i.test(label || '') || expansion === 'false' ? true :
                /^(?:(?:read|unread)[\s,:]+)?expanded\b/i.test(label || '') || expansion === 'true' ? false : null;
            return {
                key: messageId ? 'conversation:' + messageId :
                    row.id ? 'element:' + row.id : positive(position) ? 'position:' + position :
                    'offset:' + Math.round(row.getBoundingClientRect().top - viewportTop),
                message_id: messageId,
                sender: senderName(row),
                subject: text(row, 'subject'),
                received: clean(row.querySelector('time')?.innerText) || text(row, 'received'),
                preview: text(row, 'preview'),
                unread,
                conversation_collapsed: collapsed,
                display_lines: row.innerText.split('\n').map(clean).filter(Boolean).slice(0, 8),
                accessible_label: label,
            };
        }),
    };
}"""

_SEARCH_READY = r"""({selector, previous, emptyPattern}) => {
    const visible = node => node.getClientRects().length > 0 &&
        getComputedStyle(node).visibility === 'visible';
    const lists = [...document.querySelectorAll(selector)].filter(visible);
    const empty = new RegExp(emptyPattern, 'i');
    if (!lists.some(list => [...list.querySelectorAll('[role=option]')].some(visible))) {
        for (const node of document.querySelectorAll('h1,h2,h3,p,span,div,[role=status]')) {
            if (!node.closest('[role=option], [aria-label="Email message"], [aria-label="Message body"]') &&
                (node.children.length === 0 || node.matches('[role=status]')) &&
                empty.test(node.textContent.trim()) && visible(node)) return true;
        }
    }
    for (const list of lists) {
        const rows = [...list.querySelectorAll('[role=option]')].filter(visible);
        if (!rows.length || list.closest('[aria-busy=true]')) continue;
        const previousRows = previous.get(list);
        if (!previousRows || rows.some(row =>
            !previousRows.includes(row.getAttribute('data-convid') || row.getAttribute('aria-label') || row.textContent)
        )) return list;
    }
    return false;
}"""


def _require_mail(page: Page) -> None:
    if _https_host(page.url) not in _OUTLOOK_HOSTS or not urlsplit(
        page.url
    ).path.startswith("/mail/"):
        raise OutlookError("Outlook requires sign-in again.")


async def _inbox_selected(page: Page) -> bool:
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        return False
    return (
        bool(_INBOX.match(urlsplit(page.url).path))
        or await page.get_by_role(
            "treeitem", name=_INBOX_FOLDER, selected=True
        ).first.is_visible()
    )


async def _collect(
    page: Page,
    listing: ElementHandle | None,
    limit: int,
    *,
    searching: bool = False,
) -> InboxSnapshot:
    from playwright.async_api import Error as BrowserError

    _require_mail(page)
    view = await page.evaluate(_VIEW)
    if searching:
        view["view"] = "search"
    if listing is None:
        return InboxSnapshot(**view, messages=[], total_in_view=0, complete=True)

    # The listbox itself can have the viewport's height even when its inner list scrolls.
    scroll_handle = await listing.evaluate_handle(_SCROLL_CONTAINER)
    scroller = scroll_handle.as_element()
    original_top = await scroller.evaluate("node => node.scrollTop") if scroller else 0
    records: dict[str, dict] = {}
    totals: set[int] = set()
    complete = False
    end_observed = False
    try:
        if scroller and original_top:
            await scroller.evaluate("node => node.scrollTop = 0")
            await page.wait_for_timeout(250)
        for _ in range(limit + 3):
            batch = await listing.evaluate(_READ_ROWS, scroller)
            totals.update(batch["totals"])
            previous_count = len(records)
            for row in batch["rows"]:
                records.setdefault(row.pop("key"), row)

            at_end = not scroller or await scroller.evaluate(
                "node => node.scrollTop + node.clientHeight >= node.scrollHeight - 2"
            )
            if len(records) > limit or (len(records) == limit and not at_end):
                break
            if at_end:
                if scroller and (not end_observed or len(records) != previous_count):
                    end_observed = True
                    await page.wait_for_timeout(400)
                    continue
                complete = (
                    bool(records)
                    and not batch["busy"]
                    and max(totals, default=0) <= len(records)
                )
                break

            end_observed = False
            if scroller:
                await scroller.evaluate(
                    "node => node.scrollTop += Math.max(1, Math.floor(node.clientHeight * 0.8))"
                )
                await page.wait_for_timeout(200)
    finally:
        if scroller:
            with suppress(BrowserError):
                await scroller.evaluate(
                    "(node, top) => { if (node.isConnected) node.scrollTop = top; }",
                    original_top,
                )
        await scroll_handle.dispose()

    _require_mail(page)
    if not records:
        raise OutlookError("Outlook did not render any message rows.")
    total = next(iter(totals)) if len(totals) == 1 else None
    if total is not None and total < len(records):
        total = None
    return InboxSnapshot.model_validate(
        {
            **view,
            "messages": list(records.values())[:limit],
            "total_in_view": total,
            "complete": complete,
        }
    )


async def read_inbox(
    page: Page, limit: int, *, current_list: bool = False
) -> InboxSnapshot:
    """Read up to limit rows in the inbox or currently selected folder."""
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
        empty = visible(page.get_by_text(_EMPTY)).first
        rows = listing.locator(f"{_ROW}:visible")
        await rows.first.or_(empty).first.wait_for(timeout=12_000)
        if not current_list and (
            not await _inbox_selected(page) or not await _mailbox_open(page)
        ):
            raise OutlookError("Outlook did not open the authenticated inbox.")
        opened = await listing.element_handle() if await rows.count() else None
        try:
            return await _collect(page, opened, limit)
        finally:
            if opened:
                await opened.dispose()
    except BrowserError:
        raise OutlookError("Outlook's message list did not finish loading.") from None


async def search_baseline(page: Page) -> JSHandle:
    """Capture the visible lists and row identities before submitting a query."""
    return await page.evaluate_handle(
        """selector => new Map([...document.querySelectorAll(selector)]
            .filter(list => list.getClientRects().length && getComputedStyle(list).visibility === 'visible')
            .map(list => [list, [...list.querySelectorAll('[role=option]')].map(row =>
                row.getAttribute('data-convid') || row.getAttribute('aria-label') || row.textContent
            )]))""",
        _LIST,
    )


async def read_search_results(
    page: Page, limit: int, previous: JSHandle
) -> InboxSnapshot:
    """Wait for fresh Outlook search results or a visible no-results state."""
    result = await page.wait_for_function(
        _SEARCH_READY,
        arg={
            "selector": _LIST,
            "previous": previous,
            "emptyPattern": _NO_SEARCH_RESULTS.pattern,
        },
        timeout=12_000,
    )
    try:
        return await _collect(page, result.as_element(), limit, searching=True)
    finally:
        await result.dispose()
