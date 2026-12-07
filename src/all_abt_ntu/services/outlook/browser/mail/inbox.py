"""Read Outlook's message lists without opening the messages."""

from __future__ import annotations

import json
import re
from contextlib import suppress
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from all_abt_ntu.shared.microsoft.login import _https_host

from ...models import InboxSnapshot, PinnedFilter
from ..controls import visible
from ..session import OutlookError, _OUTLOOK_HOSTS, _mailbox_open

if TYPE_CHECKING:
    from playwright.async_api import ElementHandle, JSHandle, Locator, Page


_INBOX = re.compile(r"^/mail/(?:\d+/)?inbox(?:/|$)", re.I)
_INBOX_FOLDER = re.compile(r"^Inbox\b", re.I)
_LIST = '[role="listbox"][aria-label^="message list" i], [role="listbox"][aria-label^="search results" i]'
_ROW = '[role="option"]'
_EMPTY = re.compile(
    r"^(?:Your inbox is empty|Nothing in (?:this )?folder|Looks empty over here|Empty folder|"
    r"You['’]re all caught up)[.!]?$",
    re.I,
)
_NO_SEARCH_RESULTS = re.compile(
    r"^(?:No (?:search )?results found|We (?:couldn['’]t|didn['’]t) find anything|"
    r"We (?:couldn['’]t|didn['’]t) find any (?:results|matches)(?: for .+)?)[.!]?$",
    re.I,
)

# Outlook titles a folder "Name - 5 items (2 unread)". Level 1 holds sections, which
# cannot be opened. A path names the parent folders, and the section as well when
# two sections hold a folder of the same name.
FOLDER_TREE = r"""() => {
    const text = value => (value || '').replace(/\s+/g, ' ').trim();
    const number = value => Number(value.replace(/,/g, ''));
    const stack = [];
    const folders = [];
    [...document.querySelectorAll('[role=treeitem]')].forEach((node, index) => {
        if (!node.getClientRects().length) return;
        const title = text(node.title);
        const counted = title.match(/^(.+?) - ([\d,]+) items?(?: \(([\d,]+) unread\))?$/i);
        const name = counted ? counted[1] : title ||
            text((node.innerText || '').split('\n').find(line => line.trim())) ||
            text(node.getAttribute('aria-label'));
        if (!name) return;
        const level = Number(node.getAttribute('aria-level')) || 2;
        while (stack.length && stack[stack.length - 1].level >= level) stack.pop();
        const parents = stack.filter(parent => parent.level > 1).map(parent => parent.name);
        const section = stack.length && stack[0].level === 1 ? stack[0].name : null;
        stack.push({level, name});
        if (!node.hasAttribute('aria-selected')) return;
        const items = counted ? number(counted[2]) : null;
        folders.push({
            index, name, section, path: [...parents, name].join('/'),
            selected: node.getAttribute('aria-selected') === 'true',
            item_count: items,
            unread_count: counted && counted[3] ? number(counted[3]) : items === 0 ? 0 : null,
        });
    });
    const paths = folders.map(folder => folder.path.toLowerCase());
    for (const folder of folders) {
        const key = folder.path.toLowerCase();
        if (folder.section && paths.indexOf(key) !== paths.lastIndexOf(key)) {
            folder.path = folder.section + '/' + folder.path;
        }
    }
    return folders;
}"""

_VIEW = (
    "() => {\n    const folders = ("
    + FOLDER_TREE
    + r""")();
    const tabs = [...document.querySelectorAll('[role=tab][aria-selected=true]')]
        .map(node => (node.getAttribute('aria-label') || node.innerText || '').trim());
    const tab = tabs.some(label => /^other\b/i.test(label)) ? 'other' :
        tabs.some(label => /^focused\b/i.test(label)) ? 'focused' : 'inbox';
    // A folder that is also a favourite is selected in both places.
    const selected = folders.filter(folder => folder.selected);
    const folder = selected.length && selected.every(item => item.name === selected[0].name) ?
        selected[selected.length - 1] : null;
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
    return {
        view: folder && !/^inbox$/i.test(folder.name) ? 'folder' : tab,
        folder: folder ? folder.path : null,
        inbox_unread_count: counts.size === 1 ? [...counts][0] : null,
    };
}"""
)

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

_SCROLL = """(node, target) => {
    const top = node.scrollTop;
    const next = target ?? top + Math.max(1, Math.floor(node.clientHeight * 0.8));
    if (!node.matches('[data-testid="virtuoso-scroller"]')) {
        node.scrollTop = next;
        return node.scrollTop !== top;
    }
    const rows = () => Array.from(node.querySelectorAll('[role=option]'), row =>
        row.getAttribute('data-convid') || row.id ||
        row.getAttribute('aria-posinset') || row.getAttribute('aria-label')).join('|');
    const previous = rows();
    return new Promise(resolve => {
        const finish = moved => {
            observer.disconnect();
            clearTimeout(deadline);
            resolve(moved);
        };
        const observer = new MutationObserver(() => {
            if (rows() !== previous) finish(true);
        });
        const deadline = setTimeout(() => finish(node.scrollTop !== top), 250);
        observer.observe(node, {
            childList: true, subtree: true, attributes: true,
            attributeFilter: ['data-convid', 'aria-posinset', 'aria-label', 'id']
        });
        node.scrollTop = next;
        if (node.scrollTop === top) finish(false);
    });
}"""

# Outlook loads a long list a page at a time when its end is reached.
_MORE_ROWS = """(node, wait) => new Promise(resolve => {
    const height = node.scrollHeight;
    const started = Date.now();
    const check = () => node.scrollHeight > height + 2 ? resolve(true) :
        Date.now() - started >= wait ? resolve(false) : setTimeout(check, 100);
    check();
})"""

# Outlook has no stable hooks inside a row. Its accessible label is the status words,
# then who, subject, date and preview exactly as displayed, so the displayed lines are
# matched against it. An avatar's initials and a search result's folder are displayed
# without being in the label. A pinned row displays only who and subject. A sender
# carries an address tooltip; without one the row names the recipients instead.
_READ_ROWS = r"""(list, scroller) => {
    const visible = node => node && node.getClientRects().length > 0 &&
        getComputedStyle(node).visibility === 'visible';
    // Previews are padded with zero-width characters and icons come from a private font.
    const tidy = value => (value || '')
        .replace(/[\x00-\x08\x0b-\x1f\x7f\u00ad\u034f\u200b-\u200f\u2060\ufeff\ue000-\uf8ff]/g, ' ')
        .replace(/\s+/g, ' ').trim();
    const clean = value => tidy(value).slice(0, 600) || null;
    const rows = [...list.querySelectorAll('[role=option]')].filter(row => {
        const parent = row.parentElement?.closest('[role=option]');
        return visible(row) && (!parent || !list.contains(parent));
    });
    const control = (row, name) => [...row.querySelectorAll('button, [role=button]')]
        .some(node => name.test(node.title || node.getAttribute('aria-label') || ''));
    const titled = (row, title) => [...row.querySelectorAll('[title]')].find(node =>
        visible(node) && title.test(node.title.trim()) && tidy(node.innerText) &&
        !node.closest('button,[role=button],[role=img],[role=checkbox]'));
    const date = new RegExp('^(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?' +
        '(?:\\d{1,2}/\\d{1,2}(?:/\\d{2,4})?(?: \\d{1,2}:\\d{2}(?: ?[AP]M)?)?|\\d{1,2}:\\d{2}(?: ?[AP]M)?)(?= |$)', 'i');
    const positive = value => /^[1-9]\d*$/.test(value || '') && Number.isSafeInteger(Number(value));
    const viewportTop = scroller ? scroller.getBoundingClientRect().top - scroller.scrollTop : 0;
    const read = row => {
        const label = tidy(row.getAttribute('aria-label'));
        const lines = row.innerText.split('\n').map(tidy).filter(Boolean);
        let best = null;
        for (let start = 0; start < Math.min(lines.length, 3); start++) {
            const first = lines[start];
            let at = -1;
            do {
                at = label.indexOf(first, at + 1);
            } while (at >= 0 && ((at > 0 && label[at - 1] !== ' ') ||
                (at + first.length < label.length && label[at + first.length] !== ' ')));
            if (at < 0) continue;
            const found = [{line: start, end: at + first.length}];
            for (let line = start + 1; line < lines.length; line++) {
                const end = found[found.length - 1].end;
                if (label[end] === ' ' && label.startsWith(lines[line], end + 1)) {
                    found.push({line, end: end + 1 + lines[line].length});
                }
            }
            if (!best || found.length > best.found.length) best = {at, found};
        }
        const found = best ? best.found : [];
        const text = entry => entry ? lines[entry.line] : null;
        const status = word => best ?
            new RegExp('\\b' + word + '\\b', 'i').test(label.slice(0, best.at)) :
            new RegExp('^(?:(?:read|unread)[\\s,:]+)?' + word + '\\b', 'i').test(label);

        const time = titled(row, /\d{1,2}:\d{2}/);
        const timeLine = time ? lines.indexOf(tidy(time.innerText)) : -1;
        let who = null, subject = null, received = null, preview = null;
        if (timeLine >= 0) {
            const before = found.filter(entry => entry.line < timeLine);
            who = text(before[0]);
            subject = text(before[1]);
            received = tidy(time.title);
            preview = found.filter(entry => entry.line > timeLine).map(text).join(' ');
        } else if (found.length) {
            who = text(found[0]);
            subject = text(found[1]);
            const rest = found[1] ? label.slice(found[1].end).trim() : '';
            const stamp = rest.match(date);
            if (stamp) {
                received = stamp[0];
                preview = rest.slice(stamp[0].length);
            }
        }
        const address = titled(row, /^[^\s@]+@[^\s@]+\.[^\s@]+$/);

        const unread = control(row, /^mark as read$/i) || status('unread') ? true :
            control(row, /^mark as unread$/i) || (!best && /^read\b/i.test(label)) ? false : null;
        const expansion = row.getAttribute('aria-expanded') ||
            row.querySelector('[aria-expanded][aria-label*="conversation" i]')?.getAttribute('aria-expanded');
        const messageId = row.getAttribute('data-convid');
        const position = row.getAttribute('aria-posinset');
        return {
            key: messageId ? 'conversation:' + messageId :
                row.id ? 'element:' + row.id : positive(position) ? 'position:' + position :
                'offset:' + Math.round(row.getBoundingClientRect().top - viewportTop),
            message_id: messageId,
            sender: address ? clean(address.innerText) : null,
            sender_email: address ? address.title.trim() : null,
            recipients: address ? null : clean(who),
            subject: clean(subject),
            received: clean(received),
            preview: clean(preview),
            unread,
            pinned: control(row, /^unpin$/i) || (best && status('pinned')) ? true :
                best || control(row, /^(?:pin$|keep this message at the top)/i) ? false : null,
            flagged: control(row, /^mark message as complete$/i) || (best && status('flagged')) ? true :
                best || control(row, /^flag this message$/i) ? false : null,
            has_attachments: best ? status('has attachments') : null,
            conversation_collapsed: status('collapsed') || expansion === 'false' ? true :
                status('expanded') || expansion === 'true' ? false : null,
            display_lines: lines.slice(0, 8).map(line => line.slice(0, 600)),
            accessible_label: clean(label),
        };
    };
    return {
        at_end: !scroller || scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2,
        busy: !!list.closest('[aria-busy=true]') ||
            [...list.querySelectorAll('[aria-busy=true], [role=progressbar]')].some(visible),
        totals: rows.map(row => row.getAttribute('aria-setsize')).filter(positive).map(Number),
        rows: rows.map(read),
    };
}"""

_LIST_READY = r"""({selector, previous, emptyPattern}) => {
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


def _wanted(row: dict, pinned: PinnedFilter) -> bool:
    return (
        pinned == "include"
        or (pinned == "only" and row["pinned"] is True)
        or (pinned == "exclude" and row["pinned"] is not True)
    )


async def _collect(
    page: Page,
    listing: ElementHandle | None,
    limit: int,
    *,
    searching: bool = False,
    pinned: PinnedFilter = "include",
) -> InboxSnapshot:
    from playwright.async_api import Error as BrowserError

    _require_mail(page)
    view = await page.evaluate(_VIEW)
    if searching:
        view.update(view="search", folder=None)
    if listing is None:
        return InboxSnapshot(**view, messages=[], total_in_view=0, complete=True)

    # The listbox itself can have the viewport's height even when its inner list scrolls.
    scroll_handle = await listing.evaluate_handle(_SCROLL_CONTAINER)
    scroller = scroll_handle.as_element()
    original_top = await scroller.evaluate("node => node.scrollTop") if scroller else 0
    records: dict[str, dict] = {}
    kept: list[dict] = []
    totals: set[int] = set()
    complete = False
    end_observed = False
    scrolls = 0
    try:
        if scroller and original_top:
            await scroller.evaluate(_SCROLL, 0)
        # Rows the filter drops must not use up the scrolling allowed for the limit.
        while scrolls < limit + 3 + (len(records) - len(kept)) // 4:
            scrolls += 1
            batch = await listing.evaluate(_READ_ROWS, scroller)
            totals.update(batch["totals"])
            previous_count = len(records)
            for row in batch["rows"]:
                records.setdefault(row.pop("key"), row)
            kept = [row for row in records.values() if _wanted(row, pinned)]

            at_end = batch["at_end"]
            if len(kept) > limit or (len(kept) == limit and not at_end):
                break
            if pinned == "only":
                # Outlook keeps pinned rows together above the rest of the list.
                ordered = list(records.values())
                if len(ordered) >= 8 and not any(
                    _wanted(r, pinned) for r in ordered[-8:]
                ):
                    complete = True
                    break
            if at_end:
                if scroller and (not end_observed or len(records) != previous_count):
                    end_observed = True
                    more = not totals or max(totals) > len(records)
                    await scroller.evaluate(_MORE_ROWS, 1500 if more else 400)
                    continue
                complete = (
                    bool(records)
                    and not batch["busy"]
                    and max(totals, default=0) <= len(records)
                )
                break

            end_observed = False
            if scroller:
                await scroller.evaluate(_SCROLL)
    finally:
        if scroller:
            with suppress(BrowserError):
                await scroller.evaluate(_SCROLL, original_top)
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
            "messages": kept[:limit],
            "total_in_view": total,
            "complete": complete,
        }
    )


def message_row(page: Page, message_id: str) -> Locator:
    return page.locator(
        f':is({_LIST}):visible [role="option"][data-convid={json.dumps(message_id)}]'
        ':not([role="option"] [role="option"]):visible'
    )


async def seek_message_row(page: Page, row: Locator) -> bool:
    """Bring an exact row in the active list into the virtualized viewport."""
    from playwright.async_api import Error as BrowserError

    if await row.count():
        return True
    listing = page.locator(f":is({_LIST}):visible")
    if await listing.count() != 1:
        return False
    handle = await listing.evaluate_handle(_SCROLL_CONTAINER, timeout=2000)
    try:
        scroller = handle.as_element()
        if scroller is None:
            return False
        original_top = await scroller.evaluate("node => node.scrollTop")
        found = False
        try:
            if original_top:
                await scroller.evaluate(_SCROLL, 0)
            # Enough viewports to reach well past the rows a listing returns.
            for _ in range(28):
                found = bool(await row.count())
                if found or not (
                    await scroller.evaluate(_SCROLL)
                    or await scroller.evaluate(_MORE_ROWS, 1500)
                ):
                    break
        finally:
            if not found:
                with suppress(BrowserError):
                    await scroller.evaluate(_SCROLL, original_top)
        return found
    finally:
        await handle.dispose()


async def read_inbox(
    page: Page,
    limit: int,
    *,
    current_list: bool = False,
    pinned: PinnedFilter = "include",
) -> InboxSnapshot:
    """Read up to limit rows in the inbox or currently selected folder."""
    from playwright.async_api import Error as BrowserError

    host = _https_host(page.url)
    if host is None or host not in _OUTLOOK_HOSTS:
        raise OutlookError("Outlook requires sign-in again.")
    try:
        if not current_list and not await _inbox_selected(page):
            await _open_inbox(page, host)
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
            return await _collect(page, opened, limit, pinned=pinned)
        finally:
            if opened:
                await opened.dispose()
    except BrowserError:
        raise OutlookError("Outlook's message list did not finish loading.") from None


async def list_baseline(page: Page) -> JSHandle:
    """Capture the visible lists and row identities before changing views."""
    return await page.evaluate_handle(
        """selector => new Map([...document.querySelectorAll(selector)]
            .filter(list => list.getClientRects().length && getComputedStyle(list).visibility === 'visible')
            .map(list => [list, [...list.querySelectorAll('[role=option]')].map(row =>
                row.getAttribute('data-convid') || row.getAttribute('aria-label') || row.textContent
            )]))""",
        _LIST,
    )


async def _fresh_list(
    page: Page, previous: JSHandle, empty: re.Pattern[str], *, timeout: int
) -> JSHandle:
    return await page.wait_for_function(
        _LIST_READY,
        arg={
            "selector": _LIST,
            "previous": previous,
            "emptyPattern": empty.pattern,
        },
        timeout=timeout,
    )


async def new_list(
    page: Page, previous: JSHandle, *, timeout: int, known_empty: bool = False
) -> None:
    """Wait for the list of a folder that was just opened."""
    # An empty notice left by the previous folder says nothing about the new one.
    had_rows = await previous.evaluate(
        "lists => [...lists.values()].some(rows => rows.length > 0)"
    )
    notice = _EMPTY if had_rows or known_empty else re.compile(r"(?!)")
    await (await _fresh_list(page, previous, notice, timeout=timeout)).dispose()


async def _open_inbox(page: Page, host: str) -> None:
    from playwright.async_api import TimeoutError as BrowserTimeout

    folder = visible(page.get_by_role("treeitem", name=_INBOX_FOLDER))
    if await folder.count() == 1:
        previous = await list_baseline(page)
        try:
            await folder.click(timeout=3500)
            await new_list(page, previous, timeout=3500)
        except BrowserTimeout:
            pass
        else:
            path = urlsplit(page.url).path
            if _INBOX.match(path) or (
                re.fullmatch(r"/mail/(?:\d+/)?", path)
                and await folder.get_attribute("aria-selected") == "true"
            ):
                return
        finally:
            await previous.dispose()
    await page.goto(
        f"https://{host}/mail/0/inbox/",
        wait_until="domcontentloaded",
        timeout=20_000,
    )


async def read_search_results(
    page: Page, limit: int, previous: JSHandle
) -> InboxSnapshot:
    """Wait for fresh Outlook search results or a visible no-results state."""
    result = await _fresh_list(page, previous, _NO_SEARCH_RESULTS, timeout=12_000)
    try:
        return await _collect(page, result.as_element(), limit, searching=True)
    finally:
        await result.dispose()
