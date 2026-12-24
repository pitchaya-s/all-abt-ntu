"""Read Outlook folders, searches and conversations through the web UI."""

from __future__ import annotations

import re
import time
from asyncio import gather, sleep
from datetime import date
from typing import TYPE_CHECKING, Any, Literal, cast
from weakref import WeakKeyDictionary
from urllib.parse import parse_qs, quote, unquote, urlsplit

from all_abt_ntu.shared.microsoft.login import _https_host

from ..controls import named, unique_control, visible, wait_visible
from .dates import DateOrder, date_order, iso_time
from .inbox import (
    _LIST,
    FOLDER_TREE,
    MAILBOX_ZONE,
    list_baseline,
    message_row,
    new_list,
    read_inbox,
    read_search_results,
    seek_message_row,
)
from .recipients import fill_recipients, to_editor
from ...models import (
    InboxSnapshot,
    InboxTab,
    ListFilter,
    OutlookConversation,
    OutlookFolders,
    OutlookLink,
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
_ITEM = '[data-app-section="ItemContainer"]'
# An automatic reply is displayed beside the message it answers, outside that message's pane.
_REPLY_BLOCK = (
    'div:has(button[aria-label="Delete automatic replies" i])'
    f':has([aria-label="Message body"]):not(:has({_MESSAGE}))'
)
_AUTOMATIC_REPLY = f"{_THREAD} {_REPLY_BLOCK}:not({_REPLY_BLOCK} *)"
# Outlook wraps each message of a conversation in an item it can fold. A folded
# item shows a summary line in place of the message's pane.
_FOLDED = (
    f'{_THREAD} div[aria-expanded="false"]:not([role])'
    f":not({_THREAD} div[aria-expanded] *):not(:has({_MESSAGE}))"
)
_ATTACHMENT_SIZE_LINE = r"^\d+(?:[.,]\d+)?\s*(?:bytes?|[KMGT]?B)$"
# The label of an attachment's card: its name, what a click does, and its size. The
# card of a picture shows a thumbnail, so the label is the only place that names it.
ATTACHMENT_CARD = rf"^(.+?)\s+Open({ATTACHMENT_SIZE})\s*$"
_LINKS = """root => [...root.querySelectorAll('a[href]')].slice(0, 300).map(link => ({
    text: (link.innerText || link.getAttribute('aria-label') ||
        link.querySelector('img[alt]')?.alt || '').replace(/\\s+/g, ' ').trim().slice(0, 200) || null,
    url: link.href,
}))"""
_MAX_LINKS = 40
_COUNT_SUFFIX = re.compile(r"\s+-\s+[\d,]+\s+items?(?:\s+\([\d,]+\s+unread\))?$", re.I)
NOT_LISTED = (
    "Outlook could not find that message. List the folder or repeat the search "
    "that contains it, then use the message_id from that result."
)
DRAFT = (
    "That message is a draft. Outlook opens a draft for editing and shows no "
    "message to read or act on. Its row in the listing has its recipients, subject "
    "and preview."
)

# Returns the id in the address once the row's message is displayed. A folder that
# does not group messages into conversations, such as Junk Email, puts the id of
# the message there in place of the row's own. A draft opens for editing instead.
_CONVERSATION_READY = """({selector, previous, messageId, list, before, known}) => {
    const path = decodeURIComponent(location.pathname);
    if (!path.startsWith('/mail/')) return false;
    const chosen = [...document.querySelectorAll(list)]
        .filter(node => node.getClientRects().length)
        .flatMap(node => [...node.querySelectorAll('[role="option"][aria-selected="true"]')]);
    const rowChosen = chosen.length === 1 && chosen[0].getAttribute('data-convid') === messageId;
    if (/^\\/mail\\/(?:\\d+\\/)?compose\\//.test(path)) return rowChosen && {draft: true};
    if (!path.includes('/id/')) return false;
    const shown = path.slice(path.lastIndexOf('/id/') + 4);
    if (shown !== messageId) {
        if (!rowChosen) return false;
        // The address still names the message that was open before for a moment.
        if (shown === before && shown !== known) return false;
    }
    return [...document.querySelectorAll(selector)].some(node =>
        !previous.has(node) && node.getClientRects().length &&
        getComputedStyle(node).visibility === 'visible'
    ) && {shown};
}"""

# A row states that it is a draft where other rows name the sender.
_DRAFT_ROW = """row => /(?:^| )\\[Draft\\](?= |$)/.test(
    (row.getAttribute('aria-label') || '').replace(/\\s+/g, ' '))"""

# Outlook drops the message from the address when it cannot open a link to it.
_LINK_SETTLED = """({selector, messageId}) => {
    if (!decodeURIComponent(location.pathname).endsWith('/id/' + messageId)) return 'refused';
    return [...document.querySelectorAll(selector)].some(node =>
        node.getClientRects().length && getComputedStyle(node).visibility === 'visible'
    ) && 'opened';
}"""

# Outlook states how many messages a conversation holds and renders them in turn.
_THREAD_RENDERED = """({thread, parts}) => {
    const shown = node => node.getClientRects().length > 0;
    const box = [...document.querySelectorAll(thread)].find(shown);
    const stated = box && (box.getAttribute('aria-label') || '').match(/^(\\d+) messages?$/i);
    if (!stated) return true;
    return [...document.querySelectorAll(parts)].filter(shown).length >= Number(stated[1]);
}"""

# On a page that has just loaded, a message shows its date and text first, then its
# sender, then each address line as one string, and last the cards that open from
# the sender and from every name on those lines.
_HEADERS_DRAWN = """(panes, body) => panes.every(pane => {
    if (pane.matches(body)) return true;
    const sender = pane.querySelector('[id^="MSG_"][id$="_FROM"]');
    if (sender && !sender.innerText.trim()) return false;
    if (!pane.querySelector('[aria-label^="From: " i]')) return false;
    return ['To: ', 'Cc: '].every(prefix => {
        const line = [...pane.querySelectorAll('[aria-label^="' + prefix + '" i]')]
            .find(node => !node.matches('button, [role=button]'));
        return !line || line.querySelector('button[aria-label], [role=button][aria-label]');
    });
})"""
_HEADER_SECONDS = 2.5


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


async def listed_folder(page: Page, name: str) -> bool:
    """Whether the list on screen is that folder's. Search results are no folder's."""
    leave = page.get_by_role("button", name="Exit search", exact=True).first
    if await leave.is_visible():
        return False
    wanted = " ".join(name.split()).casefold()
    # The folder list can be hidden, and then nothing says which folder this is.
    tree = await page.evaluate(FOLDER_TREE)
    named_so = [
        folder
        for folder in tree
        if wanted in (folder["path"].casefold(), folder["name"].casefold())
    ]
    # A folder that is also a favourite is selected in both places. Two folders
    # that share the name are not both selected, and then the name settles nothing.
    return bool(named_so) and [f for f in tree if f["selected"]] == named_so


async def folders(page: Page) -> OutlookFolders:
    await open_mail(page)
    return OutlookFolders.model_validate({"folders": (await _folder_tree(page))[:200]})


async def messages_in_folder(
    page: Page,
    name: str,
    limit: int,
    *,
    pinned: PinnedFilter = "include",
    shown: ListFilter = "all",
    after: str | None = None,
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
    snapshot = await read_inbox(
        page, limit, current_list=True, pinned=pinned, shown=shown, after=after
    )
    snapshot.folder = folder["path"]
    if snapshot.view == "inbox" and folder["name"].casefold() != "inbox":
        snapshot.view = "folder"
    return snapshot


_SCOPE = "#searchScopeButtonId"
# When a folder holds no match, Outlook lists the matches of every other folder
# under this notice, while still naming the folder as the place it searched.
_ELSEWHERE = re.compile(r"Showing results from all folders|Nothing found in", re.I)


async def _nothing_in_folder(page: Page) -> bool:
    notice = page.get_by_text(_ELSEWHERE).and_(
        page.locator(f':not([role="option"] *, :is({_MESSAGE}) *, :is({_BODY}) *)')
    )
    return bool(await visible(notice).count())


async def _no_rows(page: Page, folder: str | None) -> InboxSnapshot:
    return InboxSnapshot(
        view="search",
        folder=folder,
        messages=[],
        total_in_view=0,
        complete=True,
        time_zone=await page.evaluate(MAILBOX_ZONE),
    )


async def _searched(page: Page, *, timeout: int = 0) -> str | None:
    """Where Outlook says it searches: all folders, or the name of one folder."""
    scope = visible(page.locator(_SCOPE))
    # A wait of no time at all would be read as a wait without end.
    shown = (
        await wait_visible(scope, timeout=timeout) if timeout else await scope.count()
    )
    if not shown:
        return None
    return " ".join((await scope.first.inner_text()).split("\n")[0].split()).casefold()


def _scope_is(label: str, folder: str | None) -> bool:
    if folder is None:
        return label == "all folders"
    return label in (folder.rsplit("/", 1)[-1].casefold(), "current folder")


async def _search_scope(
    page: Page, box: Locator, folder: str | None, *, patient: bool
) -> bool:
    """Search every folder, or only the open one. False when Outlook did not show the choice.

    Outlook searches every folder from the Inbox and only the open folder from
    any other, so the scope is set each time. From an Inbox that has not been
    searched yet it offers no choice until there are results, and the results
    then say what was searched. A first search from the Inbox therefore does not
    wait long for the choice.
    """
    label = None
    for wait in (700, 700) if patient else (400,):
        # A folder that is still loading takes the focus back to its list, which
        # closes the search box again.
        await box.click(timeout=8000)
        label = await _searched(page, timeout=wait)
        if label is not None:
            break
    if label is None:
        return False
    if _scope_is(label, folder):
        return True
    wanted = "All folders" if folder is None else "Current folder"
    await page.locator(_SCOPE).first.click(timeout=8000)
    choice = visible(page.get_by_role("menuitemradio", name=wanted, exact=True))
    if not await wait_visible(choice, timeout=3000):
        await page.keyboard.press("Escape")
        raise OutlookError(f"Outlook did not offer to search {wanted.lower()}.")
    await choice.first.click(timeout=8000)
    return True


async def search(
    page: Page,
    query: str,
    limit: int,
    *,
    folder: str | None = None,
    after: str | None = None,
) -> InboxSnapshot:
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import TimeoutError as BrowserTimeout

    if not query.strip():
        raise OutlookError("Enter an Outlook search query.")
    opened = None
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
        if (
            after is not None
            and await exit_button.first.is_visible()
            and await box.input_value() == query
        ):
            # The results of this search are still on screen, unless they are the
            # results of the same words searched somewhere else.
            shown = await _searched(page)
            if _scope_is(shown, folder) if shown else folder is None:
                if folder is not None and await _nothing_in_folder(page):
                    return await _no_rows(page, folder)
                snapshot = await read_search_results(page, limit, None, after=after)
                snapshot.folder = folder
                return snapshot
        for attempt in range(2):
            await exit_search(page)
            if folder is not None and opened is None:
                opened = (await messages_in_folder(page, folder, 1)).folder
            if attempt:
                await box.blur(timeout=8000)
            await _search_scope(
                page,
                box,
                opened,
                patient=bool(attempt) or not await listed_folder(page, "Inbox"),
            )
            await box.click(timeout=8000)
            await box.fill(query, timeout=8000)
            previous = await list_baseline(page)
            try:
                if not attempt and await submit.count() == 1:
                    await submit.click(timeout=8000)
                else:
                    await box.press("Enter", timeout=8000)
                if await wait_visible(exit_button, timeout=3000):
                    # The results name what was searched, whatever was chosen before.
                    shown = await _searched(page, timeout=1500)
                    if (shown is None and opened is not None) or (
                        shown is not None and not _scope_is(shown, opened)
                    ):
                        if attempt:
                            raise OutlookError(
                                "Outlook did not search "
                                + (f"the {opened} folder" if opened else "every folder")
                                + ". Search again."
                            )
                        continue
                    try:
                        snapshot = await read_search_results(
                            page, limit, previous, after=after
                        )
                    except BrowserTimeout:
                        pass
                    else:
                        if opened is not None and await _nothing_in_folder(page):
                            # The rows on screen come from the other folders.
                            return await _no_rows(page, opened)
                        snapshot.folder = opened
                        return snapshot
            finally:
                await previous.dispose()
    except BrowserError:
        raise OutlookError("Outlook search did not finish loading.") from None
    raise OutlookError("Outlook did not display the search results.")


# The id Outlook put in the address when a row was opened, where it is not the row's.
_SHOWN_AS: WeakKeyDictionary[Page, dict[str, str]] = WeakKeyDictionary()


def _shown_id(page: Page) -> str | None:
    path = unquote(urlsplit(page.url).path)
    if _https_host(page.url) not in _OUTLOOK_HOSTS or not path.startswith("/mail/"):
        return None
    return path.rpartition("/id/")[2] if "/id/" in path else None


def _conversation_is_selected(page: Page, message_id: str) -> bool:
    shown = _shown_id(page)
    return shown is not None and shown in (
        message_id,
        _SHOWN_AS.get(page, {}).get(message_id),
    )


def require_conversation(page: Page, message_id: str) -> None:
    if not _conversation_is_selected(page, message_id):
        raise OutlookError("Outlook did not open the requested conversation.")


async def show_message(
    page: Page,
    message_id: str,
    origin: tuple[str, str] | None,
    *,
    arriving: bool = False,
) -> bool:
    """Display a list that holds the message, so that its own row can be used.

    Outlook opens a link to a message only when the message is near the top of the
    folder named in the link. Any other message is reached through its row, in the
    folder or search that listed it. A message that was moved a moment ago is
    arriving: the place it went to can take a few seconds to list it.
    """
    await open_mail(page)
    row = message_row(page, message_id)
    if await row.count():
        return True
    lists: list[tuple[str, str]] = []
    if origin is None:
        if await seek_message_row(page, row):
            return True
    else:
        lists.append(origin)
        place, _, shown = origin[1].partition("\n")
        if origin[0] != "search" and shown:
            # The message may have stopped matching the filter that listed it.
            lists.append((origin[0], place))
    # A message whose list is not known, or that has left it, is looked for in the Inbox.
    for name in ("focused", "other"):
        if ("inbox", name) not in lists:
            lists.append(("inbox", name))
    if await named(page, "Send", "button").count():
        # Changing the list would close a draft that is being written.
        return False
    # A folder is waited in. The Inbox puts an arriving message in either of its tabs,
    # so both are looked through again.
    to_inbox = arriving and origin is not None and origin[0] == "inbox"
    for attempt in range(3 if to_inbox else 1):
        if attempt:
            await page.wait_for_timeout(1200)
        for kind, value in lists:
            first, _, second = value.partition("\n")
            try:
                if kind == "search":
                    await search(page, second, 1, folder=first or None)
                elif kind == "folder":
                    await messages_in_folder(
                        page, first, 1, shown=cast(ListFilter, second or "all")
                    )
                else:
                    tab: InboxTab = "other" if first == "other" else "focused"
                    await exit_search(page)
                    await read_inbox(
                        page, 1, tab=tab, shown=cast(ListFilter, second or "all")
                    )
            except OutlookError:
                continue
            if await seek_message_row(page, row):
                return True
            if arriving and kind == "folder" and (kind, value) == origin:
                for _ in range(4):
                    await page.wait_for_timeout(1000)
                    if await seek_message_row(page, row):
                        return True
    return False


async def _is_draft(row: Locator) -> bool:
    from playwright.async_api import Error as BrowserError

    try:
        return await row.count() == 1 and bool(await row.evaluate(_DRAFT_ROW))
    except BrowserError:
        return False


async def open_conversation(page: Page, message_id: str) -> None:
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import TimeoutError as BrowserTimeout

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
        names = _SHOWN_AS.setdefault(page, {})
        before = _shown_id(page)
        opened = None
        try:
            # A list that is still filling in can swallow a click, so a second is tried.
            for patience in (5000, 6000):
                try:
                    try:
                        await row.click(timeout=800)
                    except BrowserTimeout:
                        # Outlook's notice of the last action lies over the lowest
                        # rows for some seconds. The row still takes a click of its own.
                        await row.dispatch_event("click", timeout=2000)
                    ready = await page.wait_for_function(
                        _CONVERSATION_READY,
                        arg={
                            "selector": _READER,
                            "previous": previous,
                            "messageId": message_id,
                            "list": _LIST,
                            "before": before,
                            "known": names.get(message_id),
                        },
                        timeout=patience,
                    )
                except BrowserError:
                    if await _is_draft(row):
                        # A draft whose row is already chosen does not open again.
                        raise OutlookError(DRAFT) from None
                    continue
                opened = await ready.json_value()
                await ready.dispose()
                break
        finally:
            await previous.dispose()
        if opened is not None:
            if opened.get("draft"):
                # Loading the mailbox closes the editor and leaves the draft as it was.
                await page.goto(
                    f"https://{host}/mail/0/",
                    wait_until="domcontentloaded",
                    timeout=20_000,
                )
                raise OutlookError(DRAFT)
            if opened["shown"] != message_id:
                names[message_id] = opened["shown"]
                while len(names) > 500:
                    del names[next(iter(names))]
            require_conversation(page, message_id)
            return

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


async def _message_body(
    pane: Locator, deadline: float
) -> tuple[str | None, list[dict]]:
    """The rendered text of a message and the links in it.

    A message without text has a body that takes up no room. It is told from one
    that is still loading by the time allowed until the deadline.
    """
    from playwright.async_api import TimeoutError as BrowserTimeout

    page = pane.page
    attached = pane.and_(page.locator(_BODY)).or_(pane.locator(_BODY))
    body = visible(attached)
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
        remaining = max(deadline - time.monotonic(), 0.3)
        if not await wait_visible(body, timeout=int(remaining * 1000)):
            if await attached.count() and not await attached.locator("iframe").count():
                return "", []
            return None, []

    element = body.first
    iframe = element.and_(page.locator("iframe"))
    frame_element = iframe.or_(element.locator("iframe:visible"))
    if await frame_element.count() == 1:
        handle = await frame_element.element_handle(timeout=5000)
        frame = await handle.content_frame() if handle is not None else None
        if frame is not None and _is_message_frame(frame.url):
            try:
                content = frame.locator("body")
                text = await content.inner_text(timeout=5000)
                links = await content.evaluate(_LINKS, timeout=5000)
                if _is_message_frame(frame.url):
                    return text.strip(), links
            except BrowserTimeout:
                pass
    if await iframe.count():
        return None, []
    text = (await element.inner_text(timeout=5000)).strip()
    return text, await element.evaluate(_LINKS, timeout=5000)


def _links(found: list[dict]) -> list[OutlookLink]:
    """Distinct web and mail links, with Outlook's link protection taken off."""
    links: dict[tuple[str, str | None], OutlookLink] = {}
    for link in found:
        url = link["url"]
        parts = urlsplit(url)
        if parts.hostname and parts.hostname.endswith(
            ".safelinks.protection.outlook.com"
        ):
            url = (parse_qs(parts.query).get("url") or [url])[0]
        if urlsplit(url).scheme.lower() not in ("http", "https", "mailto"):
            continue
        links.setdefault((url, link["text"]), OutlookLink(text=link["text"], url=url))
        if len(links) == _MAX_LINKS:
            break
    return list(links.values())


async def _unfold(page: Page) -> int:
    """Open the messages Outlook shows folded, and count those that stay folded."""
    from playwright.async_api import Error as BrowserError

    folded = visible(page.locator(_FOLDED))
    stuck = 0
    for _ in range(60):
        # An item that does not open stays in the list, ahead of the ones not yet tried.
        if stuck == 3 or await folded.count() <= stuck:
            break
        try:
            item = await folded.nth(stuck).element_handle(timeout=2000)
        except BrowserError:
            break
        try:
            await item.scroll_into_view_if_needed(timeout=2000)
            box = await item.bounding_box()
            if box is None:
                stuck += 1
                continue
            # Clear of the sender's card at the left and any controls at the right.
            await item.click(
                position={"x": box["width"] * 0.6, "y": min(box["height"] / 2, 24)},
                timeout=3000,
            )
            opened = await page.wait_for_function(
                """item => !item.isConnected || item.getAttribute('aria-expanded') === 'true'""",
                arg=item,
                timeout=2500,
            )
            await opened.dispose()
        except BrowserError:
            stuck += 1
        finally:
            await item.dispose()
    return await folded.count()


def _is_message_frame(url: str) -> bool:
    return url in ("", "about:blank", "about:srcdoc") or (
        _https_host(url) in _OUTLOOK_HOSTS
    )


async def show_whole(page: Page) -> int:
    """Wait for the open conversation and open its folded messages. Returns how many stayed folded."""
    from playwright.async_api import TimeoutError as BrowserTimeout

    parts = f"{_MESSAGE}, {_AUTOMATIC_REPLY}, {_FOLDED}"
    try:
        rendered = await page.wait_for_function(
            _THREAD_RENDERED, arg={"thread": _THREAD, "parts": parts}, timeout=3000
        )
        await rendered.dispose()
    except BrowserTimeout:
        pass  # undisplayed_messages then says how many Outlook left out.
    return await _unfold(page)


async def message_panes(page: Page) -> tuple[Locator, bool]:
    """The displayed messages in order, and whether Outlook shows one message on its own."""
    panes = visible(page.locator(_MESSAGE).or_(page.locator(_AUTOMATIC_REPLY)))
    if await panes.count():
        return panes, False
    # A folder that does not group messages shows one message, without that label.
    panes = visible(page.locator(_ITEM))
    if await panes.count():
        return panes, True
    bodies = visible(page.locator(_RENDERED_BODY))
    return bodies.and_(page.locator(f":not(:is({_BODY}) *)")), False


async def _settle_headers(panes: Locator) -> None:
    """Wait for the senders and recipients of the displayed messages."""
    deadline = time.monotonic() + _HEADER_SECONDS
    while not await panes.evaluate_all(_HEADERS_DRAWN, _BODY):
        if time.monotonic() >= deadline:
            return  # The odd message has no card for its sender.
        await sleep(0.05)


async def conversation(
    page: Page,
    message_id: str,
    *,
    message_offset: int = 0,
    message_limit: int = 10,
    body_offset: int = 0,
    body_limit: int = 30_000,
    order: DateOrder | None = None,
) -> OutlookConversation:
    """Read native rendered message bodies and return explicit continuations."""
    await open_conversation(page, message_id)
    folded = await show_whole(page)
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
    panes, single = await message_panes(page)
    await _settle_headers(panes)
    total = await panes.count()
    stop = min(total, message_offset + message_limit)
    found: list[tuple[dict, str | None, list[dict]]] = []
    attachments: list[str] = []
    # Time for a body that is still loading, counted once for the conversation.
    deadline = time.monotonic() + 2.5
    for index in range(message_offset, stop):
        pane = panes.nth(index)
        body, links = await _message_body(pane, deadline)
        data = await pane.evaluate(
            """(pane, {attachmentOptions, sizeLine, cardLabel}) => {
                const text = selector => pane.querySelector(selector)?.innerText?.trim().slice(0, 800) || null;
                const shown = node => node.getClientRects().length > 0;
                const buttons = [...pane.querySelectorAll('button[aria-label], [role=button][aria-label], button[title]')]
                    .filter(shown)
                    .map(button => button.getAttribute('aria-label') || button.title);
                const size = new RegExp(sizeLine, 'i');
                const label = new RegExp(cardLabel, 'i');
                const options = [...pane.querySelectorAll(attachmentOptions)]
                    .filter(shown)
                    .map(card => {
                        const stated = (card.getAttribute('aria-label') || '').trim().match(label);
                        return {
                            name: card.querySelector('[title]')?.getAttribute('title')?.trim() ||
                                (stated ? stated[1].trim() : null),
                            size: card.innerText.split('\\n').map(line => line.trim()).find(line => size.test(line)) ||
                                (stated ? stated[2].replace(/^[,\\s]+/, '') : '') || null,
                        };
                    })
                    .filter(card => card.name);
                // Each name on an address line is a button that opens that person's card.
                const line = prefix => {
                    const holder = [...pane.querySelectorAll('[aria-label^="' + prefix + ' " i]')]
                        .find(node => !node.matches('button, [role=button]'));
                    if (!holder) return [];
                    const names = [...holder.querySelectorAll('button[aria-label], [role=button][aria-label]')]
                        .map(node => node.getAttribute('aria-label').trim()).filter(Boolean);
                    const stated = holder.getAttribute('aria-label').slice(prefix.length).trim();
                    return (names.length ? names : stated ? [stated] : []).slice(0, 100);
                };
                const from = pane.querySelector('[aria-label^="From: " i]')?.getAttribute('aria-label');
                // Outlook marks the parts of one message with that message's own token.
                const marks = new Set([...pane.querySelectorAll('[id^="MSG_"]')]
                    .map(node => (node.id.match(/^MSG_([A-Za-z0-9_+=/-]{4,128})_[A-Z]+$/) || [])[1])
                    .filter(Boolean));
                return {
                    item_id: marks.size === 1 ? [...marks][0] : null,
                    sender: text('[id$="_FROM"]') || (from ? from.slice(6).trim() : null),
                    to: line('To:'),
                    cc: line('Cc:'),
                    received: text('[id$="_DATETIME"]'),
                    subject: text('[id$="_SUBJECT"]'),
                    attachment_labels: buttons,
                    attachments: options
                };
            }""",
            {
                "attachmentOptions": ATTACHMENT_OPTIONS,
                "sizeLine": _ATTACHMENT_SIZE_LINE,
                "cardLabel": ATTACHMENT_CARD,
            },
        )
        data["automatic_reply"] = bool(await pane.and_(replies).count())
        data["attachments"] = [
            {"name": match[1]}
            for label in data.pop("attachment_labels")
            if (match := _ATTACHMENT_LABEL.fullmatch(label.strip()))
        ] + data["attachments"]
        attachments.extend(entry["name"] for entry in data["attachments"])
        data["subject"] = data["subject"] or subject
        found.append((data, body, links))
    today = date.today()
    # The dates of one conversation, or of the lists read before, settle whether the
    # day or the month comes first where a single date leaves it open.
    order = date_order([data["received"] for data, _, _ in found], today) or order
    limit = body_offset + body_limit
    records = [
        OutlookMessageBody(
            **data,
            received_at=iso_time(data["received"], today, order),
            body=body[body_offset:limit] if body is not None else None,
            body_length=len(body) if body is not None else None,
            next_body_offset=limit if body is not None and len(body) > limit else None,
            links=[] if body_offset else _links(links),
        )
        for data, body, links in found
    ]
    require_conversation(page, message_id)
    count = int(counted[1]) if counted else total if single else None
    return OutlookConversation(
        message_id=message_id,
        subject=subject,
        message_count=count,
        messages=records,
        undisplayed_messages=max((count or 0) - total, folded, 0),
        message_offset=message_offset,
        next_message_offset=stop if stop < total else None,
        attachments=list(dict.fromkeys(attachments)),
        time_zone=await page.evaluate(MAILBOX_ZONE),
    )


async def read_again(
    page: Page,
    message_id: str,
    origin: tuple[str, str] | None,
    first: OutlookConversation,
    **reading: Any,
) -> OutlookConversation:
    """Load the mailbox afresh and read once more a conversation displayed only in part.

    Returns whichever reading leaves fewer messages out.
    """
    from playwright.async_api import Error as BrowserError

    try:
        await page.reload(wait_until="domcontentloaded", timeout=20_000)
        await show_message(page, message_id, origin)
        again = await conversation(page, message_id, **reading)
    except (BrowserError, OutlookError):
        return first
    return again if again.undisplayed_messages < first.undisplayed_messages else first


async def compose_mail(page: Page, to: list[str], subject: str, body: str) -> None:
    """Open a new message and verify its recipients, subject, and body."""
    await open_mail(page)
    if await to_editor(page).count():
        raise OutlookError(
            "Finish the open Outlook draft before composing another message."
        )
    await page.get_by_role("button", name="New mail", exact=True).first.click(
        timeout=12_000
    )
    subject_field = page.get_by_role("textbox", name="Subject", exact=True)
    body_field = page.get_by_role("textbox", name="Message body", exact=True)
    # Accepting a recipient can start Outlook's first autosave immediately.
    await subject_field.fill(subject, timeout=8000)
    await body_field.fill(body, timeout=8000)
    await fill_recipients(page, to)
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
