"""Read Outlook's message lists without opening the messages."""

from __future__ import annotations

import json
import re
from contextlib import suppress
from datetime import date
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from all_abt_ntu.shared.microsoft.login import _https_host

from ...models import InboxSnapshot, InboxTab, ListFilter, PinnedFilter
from ..controls import named, visible, wait_visible
from ..session import OutlookError, _OUTLOOK_HOSTS, _mailbox_open
from .dates import date_order, iso_time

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
# The names in Outlook's Filter menu. The menu's button takes the name of the filter in use.
_FILTERS: dict[ListFilter, str] = {
    "all": "All",
    "unread": "Unread",
    "flagged": "Flagged",
    "to_me": "To me",
    "has_files": "Has files",
    "mentions_me": "Mentions me",
}
_FILTER = """names => {
    const scope = document.querySelector('[data-app-section="MessageList"]') || document;
    for (const button of scope.querySelectorAll('button[aria-haspopup]')) {
        if (!button.getClientRects().length || button.closest('[role=option], [role=menu]')) continue;
        const label = (button.getAttribute('aria-label') || button.title || '').trim().toLowerCase();
        if (label === 'filter') return 'all';
        const used = Object.keys(names).find(key => names[key].toLowerCase() === label);
        if (used && used !== 'all') return used;
    }
    return null;
}"""
# A filter that matches nothing replaces the list with a notice and this button.
_CLEAR_FILTER = "Clear filter"
_FILTERED = (
    """({selector, previous, names, shown, clear}) => {
    const visible = node => node.getClientRects().length > 0;
    if (("""
    + _FILTER
    + """)(names) !== shown) return false;
    if ([...document.querySelectorAll('button')].some(button => visible(button) &&
        (button.getAttribute('aria-label') || button.innerText || '').trim() === clear)) return true;
    for (const list of document.querySelectorAll(selector)) {
        if (!visible(list)) continue;
        const rows = [...list.querySelectorAll('[role=option]')].filter(visible).map(row =>
            row.getAttribute('data-convid') || row.getAttribute('aria-label') || row.textContent);
        const before = previous.get(list);
        if (rows.length && (!before || rows.join('|') !== before.slice(0, rows.length).join('|'))) return true;
    }
    return false;
}"""
)
# The size the first row states for its list, or null when no list has rows.
_LIST_SIZE = """selector => {
    for (const list of document.querySelectorAll(selector)) {
        if (!list.getClientRects().length) continue;
        const row = list.querySelector('[role=option]');
        return row ? Number(row.getAttribute('aria-setsize')) || 0 : null;
    }
    return null;
}"""
# How far down a list a cursor's row is looked for when it is no longer on screen.
_SCAN_LIMIT = 600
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

# Outlook keeps the mailbox's time zone with the session data in the page's storage.
MAILBOX_ZONE = r"""() => {
    try {
        for (let index = 0; index < localStorage.length; index++) {
            const stated = (localStorage.getItem(localStorage.key(index)) || '')
                .match(/"TimeZoneStr"\s*:\s*"([^"\\]{1,80})"/);
            if (stated) return stated[1];
        }
    } catch (error) {}
    return null;
}"""

_VIEW = (
    "() => {\n    const folders = ("
    + FOLDER_TREE
    + ")();\n    const zone = ("
    + MAILBOX_ZONE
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
        time_zone: zone,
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
# carries an address tooltip; without one the row names the recipients instead. The label
# of the row that takes the keyboard focus also ends with how much of the list is selected.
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
        const label = tidy(row.getAttribute('aria-label'))
            .replace(/ (?:no|\d+) (?:conversations?|messages?|items?) selected$/i, '');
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

        // Outlook marks a draft where other rows name the sender.
        const draft = !!best && (label.startsWith('[Draft]', best.at) ||
            label.slice(0, best.at).endsWith('[Draft] '));
        const time = titled(row, /\d{1,2}:\d{2}/);
        const timeLine = time ? lines.indexOf(tidy(time.innerText)) : -1;
        let who = null, subject = null, received = null, preview = null;
        if (timeLine >= 0) {
            const before = found.filter(entry => entry.line < timeLine);
            who = text(before[0]);
            subject = text(before[1]);
            if (draft) {
                // The mark is drawn a moment after the row, beside who the draft goes to.
                const stated = before.map(text).filter(line => line !== '[Draft]')
                    .map(line => line.replace(/^\[Draft\] /, ''));
                // A draft addressed to nobody has only its subject.
                [who, subject] = stated.length > 1 ? stated : [null, stated[0] ?? null];
            }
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
            draft: best ? draft : null,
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


_CURSOR_LOST = (
    "That cursor's row is no longer in the list. List again without a cursor."
)


def _cursor(value: str | None) -> tuple[int, int | None, str] | None:
    """A cursor is the last row's place in the list, the list's size and the row's key."""
    if value is None:
        return None
    position, _, rest = value.partition("|")
    total, _, key = rest.partition("|")
    if not position.isdigit() or (total and not total.isdigit()) or not key:
        raise OutlookError("That is not a cursor from an Outlook listing.")
    return int(position), int(total) if total else None, key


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
    after: str | None = None,
) -> InboxSnapshot:
    """Read rows from the top of a list, or the rows that follow the cursor's row."""
    from playwright.async_api import Error as BrowserError

    _require_mail(page)
    cursor = _cursor(after)
    anchor = cursor[2] if cursor else None
    view = await page.evaluate(_VIEW)
    view["filter"] = (not searching and await page.evaluate(_FILTER, _FILTERS)) or "all"
    if searching:
        view.update(view="search", folder=None)
    if listing is None:
        if cursor:
            raise OutlookError(_CURSOR_LOST)
        return InboxSnapshot(**view, messages=[], total_in_view=0, complete=True)

    # The listbox itself can have the viewport's height even when its inner list scrolls.
    scroll_handle = await listing.evaluate_handle(_SCROLL_CONTAINER)
    scroller = scroll_handle.as_element()
    records: dict[str, dict] = {}
    kept: list[dict] = []
    tail: list[dict] = []
    totals: set[int] = set()
    complete = False
    end_observed = False
    scrolls = 0
    more = False
    try:
        batch = await listing.evaluate(_READ_ROWS, scroller)
        # The rows after a cursor are usually still on screen from the call before.
        from_top = (
            not cursor
            or not any(row["key"] == anchor for row in batch["rows"])
            or not scroller
            or not await scroller.evaluate("node => node.scrollTop")
        )
        if from_top and scroller and await scroller.evaluate("node => node.scrollTop"):
            await scroller.evaluate(_SCROLL, 0)
            batch = await listing.evaluate(_READ_ROWS, scroller)
        while True:
            scrolls += 1
            totals.update(batch["totals"])
            previous_count = len(records)
            for row in batch["rows"]:
                records.setdefault(row["key"], row)
            keys = list(records)
            # Where the cursor's row stands among the rows read so far.
            at = (
                keys.index(anchor) if anchor is not None and anchor in records else None
            )
            found = anchor is None or at is not None
            tail = (
                list(records.values())[0 if at is None else at + 1 :] if found else []
            )
            kept = [row for row in tail if _wanted(row, pinned)]

            at_end = batch["at_end"]
            if len(kept) > limit or (len(kept) == limit and not at_end):
                more = True
                break
            if pinned == "only" and found:
                # Outlook keeps pinned rows together above the rest of the list.
                ordered = list(records.values())
                if len(ordered) >= 8 and not any(
                    _wanted(r, pinned) for r in ordered[-8:]
                ):
                    complete = True
                    break
            # Only the first row of a list states how many rows the list holds.
            count = max(totals) if totals else cursor[1] if cursor else None
            # Where the last row read stands in the whole list.
            reached = len(records) + (
                0 if from_top or cursor is None or at is None else cursor[0] - at - 1
            )
            if at_end:
                if scroller and (not end_observed or len(records) != previous_count):
                    end_observed = True
                    expected = count is None or count > reached
                    await scroller.evaluate(_MORE_ROWS, 1500 if expected else 400)
                    batch = await listing.evaluate(_READ_ROWS, scroller)
                    continue
                complete = (
                    bool(records)
                    and not batch["busy"]
                    # Nothing follows the cursor's row and nothing more arrived.
                    and (count is None or count <= reached or (found and not tail))
                )
                break
            # Rows that are skipped or filtered out must not use up the scrolling
            # allowed for the limit.
            if (
                scrolls >= limit + 3 + (len(records) - len(kept)) // 4
                or len(records) >= _SCAN_LIMIT
            ):
                break

            end_observed = False
            if scroller:
                await scroller.evaluate(_SCROLL)
            batch = await listing.evaluate(_READ_ROWS, scroller)
    finally:
        # A list that continues stays where it is, ready for the cursor.
        if scroller and (complete or not kept):
            with suppress(BrowserError):
                await scroller.evaluate(_SCROLL, 0)
        await scroll_handle.dispose()

    _require_mail(page)
    if not records:
        raise OutlookError("Outlook did not render any message rows.")
    if anchor is not None and anchor not in records:
        raise OutlookError(
            _CURSOR_LOST
            if complete
            else f"Outlook did not show that cursor's row in the first {len(records)} "
            "rows of the list. List again without a cursor, or narrow the list with "
            "a filter or a search."
        )
    total = max(totals) if totals else cursor[1] if cursor else None
    if total is not None and from_top and total < len(records):
        total = None
    if searching and not complete:
        # Outlook counts only the search results it has loaded so far.
        total = None
    complete = complete and not more
    returned = kept[:limit]
    today = date.today()
    order = date_order([row["received"] for row in records.values()], today)
    for row in returned:
        row["received_at"] = iso_time(row["received"], today, order)
    next_cursor = None
    if not complete:
        last = (returned or list(records.values()))[-1]["key"]
        keys = list(records)
        place = keys.index(last) + 1
        if cursor is not None and anchor in keys and not from_top:
            place += cursor[0] - keys.index(anchor) - 1
        next_cursor = f"{place}|{'' if total is None else total}|{last}"
    return InboxSnapshot.model_validate(
        {
            **view,
            "messages": returned,
            "total_in_view": total,
            "complete": complete,
            "next_cursor": next_cursor,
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


async def rows_on_screen(page: Page) -> list[dict]:
    """What the list shows for the rows it has rendered."""
    listing = page.locator(f":is({_LIST}):visible")
    if await listing.count() != 1:
        return []
    return (await listing.evaluate(_READ_ROWS, None))["rows"]


async def row_state(page: Page, message_id: str) -> dict | None:
    """What the list shows for one message, or None when its row is not on screen."""
    rows = await rows_on_screen(page)
    return next((row for row in rows if row["message_id"] == message_id), None)


async def _refreshed(page: Page, previous: JSHandle, *, timeout: int) -> None:
    from playwright.async_api import TimeoutError as BrowserTimeout

    try:
        await new_list(page, previous, timeout=timeout, known_empty=True)
    except BrowserTimeout:
        pass  # The same rows can satisfy the new view.


async def show_tab(page: Page, tab: InboxTab) -> None:
    """Select Focused or Other where the mailbox splits its Inbox in two."""
    tabs = visible(page.get_by_role("tab", name=re.compile(rf"^{tab}\b", re.I)))
    if not await tabs.count():
        if tab == "other":
            raise OutlookError(
                "This mailbox does not split its Inbox into Focused and Other."
            )
        return
    if await tabs.first.get_attribute("aria-selected") == "true":
        return
    previous = await list_baseline(page)
    try:
        await tabs.first.click(timeout=8000)
        await _refreshed(page, previous, timeout=6000)
    finally:
        await previous.dispose()


async def _filter_applied(
    page: Page, previous: JSHandle, shown: ListFilter, size: int | None
) -> None:
    from playwright.async_api import TimeoutError as BrowserTimeout

    try:
        await page.wait_for_function(
            _FILTERED,
            arg={
                "selector": _LIST,
                "previous": previous,
                "names": _FILTERS,
                "shown": shown,
                "clear": _CLEAR_FILTER,
            },
            timeout=3000,
        )
    except BrowserTimeout:
        # The filter can match exactly the rows that were on screen before.
        if await page.evaluate(_FILTER, _FILTERS) != shown:
            raise
    # The first row can show the new list a moment before it states the new size.
    with suppress(BrowserTimeout):
        await page.wait_for_function(
            "({selector, before}) => { const size = ("
            + _LIST_SIZE
            + ")(selector); return size === null || size !== before; }",
            arg={"selector": _LIST, "before": size},
            timeout=1500,
        )


async def show_only(page: Page, shown: ListFilter) -> None:
    """Apply one of Outlook's own list filters. Outlook drops it when the folder or tab changes."""
    current = await page.evaluate(_FILTER, _FILTERS)
    if current == shown or (current is None and shown == "all"):
        return
    if current is None:
        raise OutlookError("Outlook did not show its Filter menu for this list.")
    scope = page.locator('[data-app-section="MessageList"]')
    menu = (scope if await scope.count() else page).locator(
        "button[aria-haspopup]:visible"
    )
    if current != "all":
        # A filter in use is turned off by its own button, which then offers the menu again.
        previous = await list_baseline(page)
        size = await page.evaluate(_LIST_SIZE, _LIST)
        try:
            clear = named(page, _CLEAR_FILTER, "button")
            turn_off = (
                clear
                if await clear.count()
                else menu.and_(
                    page.get_by_role("button", name=_FILTERS[current], exact=True)
                )
            )
            await turn_off.first.click(timeout=8000)
            await _filter_applied(page, previous, "all", size)
        finally:
            await previous.dispose()
        if shown == "all":
            return
    previous = await list_baseline(page)
    size = await page.evaluate(_LIST_SIZE, _LIST)
    try:
        await menu.and_(
            page.get_by_role("button", name="Filter", exact=True)
        ).first.click(timeout=8000)
        choice = visible(
            page.get_by_role("menuitemradio", name=_FILTERS[shown], exact=True)
        )
        if not await wait_visible(choice, timeout=4000):
            await page.keyboard.press("Escape")
            raise OutlookError(f"Outlook did not offer the {_FILTERS[shown]} filter.")
        await choice.first.click(timeout=8000)
        await _filter_applied(page, previous, shown, size)
    finally:
        await previous.dispose()


async def read_inbox(
    page: Page,
    limit: int,
    *,
    current_list: bool = False,
    pinned: PinnedFilter = "include",
    tab: InboxTab = "focused",
    shown: ListFilter = "all",
    after: str | None = None,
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
        filtered_out = named(page, _CLEAR_FILTER, "button").first
        await rows.first.or_(empty).or_(filtered_out).first.wait_for(timeout=12_000)
        if not current_list and (
            not await _inbox_selected(page) or not await _mailbox_open(page)
        ):
            raise OutlookError("Outlook did not open the authenticated inbox.")
        if not current_list:
            await show_tab(page, tab)
        await show_only(page, shown)
        opened = await listing.element_handle() if await rows.count() else None
        try:
            return await _collect(page, opened, limit, pinned=pinned, after=after)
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
    page: Page, limit: int, previous: JSHandle | None, *, after: str | None = None
) -> InboxSnapshot:
    """Wait for fresh Outlook search results or a visible no-results state.

    Without a previous list to compare with, the results on screen are read.
    """
    if previous is None:
        shown = page.locator(f":is({_LIST}):visible").first
        handle = await shown.element_handle() if await shown.count() else None
        try:
            return await _collect(page, handle, limit, searching=True, after=after)
        finally:
            if handle:
                await handle.dispose()
    result = await _fresh_list(page, previous, _NO_SEARCH_RESULTS, timeout=12_000)
    try:
        return await _collect(
            page, result.as_element(), limit, searching=True, after=after
        )
    finally:
        await result.dispose()
