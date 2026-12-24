"""Inspect and operate the official Outlook workspace using named UI controls."""

from __future__ import annotations

from contextlib import suppress
import mimetypes
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import anyio

from all_abt_ntu.shared.local_files import (
    download_path,
    open_download,
    read_upload,
    upload_directory,
)
from all_abt_ntu.shared.microsoft.login import _https_host

from ..models import OutlookAction, OutlookArea, OutlookWorkspace
from .controls import wait_visible
from .mail.recipients import fill_to_editor, to_editor
from .session import OutlookError, _OUTLOOK_HOSTS

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page, Route

MAX_UPLOAD_BYTES = 25_000_000

_AREA_URLS = {
    "mail": "https://outlook.office.com/mail/",
    "calendar": "https://outlook.office.com/calendar/",
    "people": "https://outlook.office.com/people/",
    # Without ?app, Microsoft shows a page about To Do instead of the task lists.
    "tasks": "https://outlook.office.com/tasks/?app",
    "settings": "https://outlook.cloud.microsoft/mail/0/options/mail/layout",
}

# To Do has synced once its lists and rows have not changed for this long.
_SETTLED_SECONDS = 1.5
_SETTLE_LIMIT_SECONDS = 10

# A command that appears once the area has loaded, not only Outlook's own frame.
_READY_BUTTONS = {
    "calendar": re.compile(r"^New event\b", re.I),
    "people": re.compile(r"^New contact\b", re.I),
}


def _require_workspace(page: Page) -> None:
    if _https_host(page.url) not in _OUTLOOK_HOSTS:
        raise OutlookError(
            "The workspace requires a signed-in Outlook or Microsoft To Do page."
        )


def area_of(page: Page) -> OutlookArea:
    parts = urlsplit(page.url)
    if parts.path == "/tasks" or parts.path.startswith("/tasks/"):
        return "tasks"
    if parts.path.startswith("/calendar/"):
        return "calendar"
    if parts.path.startswith("/people/"):
        return "people"
    if re.match(r"^/mail/(?:\d+/)?options/", parts.path):
        return "settings"
    return "mail"


def require_area(page: Page, area: OutlookArea) -> None:
    _require_workspace(page)
    if area_of(page) != area:
        raise OutlookError(f"Outlook left the {area} workspace.")


def task_lists(page: Page) -> Locator:
    return page.get_by_role("navigation", name="Lists", exact=True)


async def _require_tasks(page: Page) -> None:
    if _https_host(page.url) not in _OUTLOOK_HOSTS or area_of(page) != "tasks":
        raise OutlookError("Microsoft To Do did not open a signed-in task list.")
    lists = task_lists(page)
    choices = lists.get_by_role("option").or_(
        lists.get_by_role("button").or_(lists.get_by_role("link"))
    )
    welcome = (
        page.locator('[role="alertdialog"]')
        .filter(has_text="Welcome to To Do!")
        .filter(has_text="One place for all your tasks")
    )
    close = welcome.locator('button[aria-label="Close"]')

    async def dismiss_welcome() -> None:
        require_area(page, "tasks")
        await close.click(timeout=5000)

    await page.remove_locator_handler(welcome)
    # The first-run tour can cover the list after the app shell loads.
    if not await wait_visible(choices.or_(close), timeout=12_000):
        raise OutlookError("Microsoft To Do did not open a signed-in task list.")
    if await close.is_visible():
        await dismiss_welcome()
    if not await wait_visible(choices, timeout=8000) or not await wait_visible(
        page.locator("h2.listTitle"), timeout=8000
    ):
        raise OutlookError("Microsoft To Do did not open a signed-in task list.")
    require_area(page, "tasks")
    await page.add_locator_handler(welcome, dismiss_welcome)


async def _settle_tasks(page: Page) -> None:
    """Wait until To Do stops changing: it draws every list empty, then syncs."""
    options = task_lists(page).get_by_role("option")
    rows = page.get_by_role("row")
    previous = None
    deadline = anyio.current_time() + _SETTLE_LIMIT_SECONDS
    unchanged_since = anyio.current_time()
    while anyio.current_time() < deadline:
        current = (
            await options.evaluate_all(
                "options => options.map(option => option.ariaLabel || option.innerText)"
            ),
            await rows.count(),
        )
        if current != previous:
            previous, unchanged_since = current, anyio.current_time()
        elif anyio.current_time() - unchanged_since >= _SETTLED_SECONDS:
            return
        await anyio.sleep(0.1)


async def open_area(page: Page, area: OutlookArea) -> None:
    if area not in _AREA_URLS:
        raise OutlookError("Choose mail, calendar, people, tasks, or settings.")
    opened = _https_host(page.url) not in _OUTLOOK_HOSTS or area_of(page) != area
    if opened:
        await page.goto(_AREA_URLS[area], wait_until="domcontentloaded", timeout=20_000)
    if area == "tasks":
        await _require_tasks(page)
        if opened:
            await _settle_tasks(page)
    elif area == "settings":
        settings = page.locator('[role="dialog"]:visible').or_(
            page.get_by_role("heading", name=re.compile(r"^Settings$", re.I))
        )
        await settings.first.wait_for(timeout=12_000)
    elif area in _READY_BUTTONS:
        await page.get_by_role("button", name=_READY_BUTTONS[area]).first.wait_for(
            timeout=16_000
        )
    else:
        await page.locator("button:visible, [role=tab]:visible").first.wait_for(
            timeout=12_000
        )
    _require_workspace(page)


async def snapshot(
    page: Page, area: OutlookArea | None = None, *, offset: int = 0, limit: int = 300
) -> OutlookWorkspace:
    _require_workspace(page)
    area = area or area_of(page)
    if area == "tasks":
        await _require_tasks(page)
    data = await page.evaluate(
        """({hosts, offset, limit, area}) => {
            if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
                !hosts.includes(location.hostname)) return null;
            if (area === 'tasks' && location.pathname !== '/tasks' &&
                !location.pathname.startsWith('/tasks/')) return null;
            const selector = 'button, a[href], select, textarea, input:not([type=password]):not([type=file]), ' +
                '[role=button], [role=tab], [role=menuitem], [role=menuitemcheckbox], [role=menuitemradio], ' +
                '[role=option], [role=treeitem], [role=row], [role=gridcell], [role=columnheader], [role=listitem], ' +
                '[role=checkbox], [role=radio], [role=switch], ' +
                '[role=textbox], [role=searchbox], [role=combobox], [role=spinbutton], [contenteditable=true]';
            const clean = value => value?.replace(/[\\x00-\\x08\\x0b-\\x1f\\x7f\\ue000-\\uf8ff]/g, ' ').trim() || '';
            const counts = new Map();
            const controls = [...document.querySelectorAll(selector)].filter(element =>
                element.getClientRects().length && getComputedStyle(element).visibility === 'visible' &&
                !element.matches('input[type=hidden], input[type=password], input[type=file], :disabled, [aria-disabled=true]')
            ).map(element => {
                const native = {BUTTON:'button', A:'link', INPUT:'textbox', SELECT:'combobox', TEXTAREA:'textbox'};
                const types = {checkbox:'checkbox', radio:'radio', search:'searchbox', number:'spinbutton'};
                const role = element.getAttribute('role') || types[element.type] || native[element.tagName] || 'textbox';
                const labelled = element.getAttribute('aria-labelledby')?.split(/\\s+/)
                    .map(id => document.getElementById(id)?.innerText || '').join(' ');
                const name = clean(element.getAttribute('aria-label') || labelled ||
                    (element.labels?.length ? [...element.labels].map(label => label.innerText).join(' ') : '') ||
                    element.title || element.placeholder || element.innerText).replace(/\\s+/g, ' ').slice(0, 320);
                const key = JSON.stringify([role, name]);
                const occurrence = (counts.get(key) || 0) + 1;
                counts.set(key, occurrence);
                return {role, name, occurrence};
            }).filter(control => control.name);
            const end = offset + limit;
            return {
                text: clean(document.body.innerText).slice(0, 16000),
                controls: controls.slice(offset, end),
                controls_offset: offset,
                next_controls_offset: end < controls.length ? end : null
            };
        }""",
        {
            "hosts": sorted(_OUTLOOK_HOSTS),
            "offset": offset,
            "limit": limit,
            "area": area,
        },
    )
    if data is None:
        raise OutlookError(
            "Outlook left the signed-in workspace while it was being read."
        )
    return OutlookWorkspace.model_validate({"area": area, **data})


def download_destination(value: str) -> Path:
    destination = download_path(value)
    if (
        not destination.parent.is_dir()
        or destination.exists()
        or destination.is_symlink()
    ):
        raise OutlookError("Choose a new local file path for the download.")
    return destination


async def save_download(
    page: Page, control: Locator, destination: Path, *, filename: str | None = None
) -> str:
    """Save a native Outlook download to an exclusive local path."""
    from playwright.async_api import Error as BrowserError

    async with page.expect_download(timeout=20_000) as downloaded:
        await control.click(timeout=8000)
    download = await downloaded.value
    try:
        if filename is not None and download.suggested_filename != filename:
            raise OutlookError(
                "Outlook offered a different file than the requested attachment."
            )
        source = await download.path()

        def copy() -> None:
            with source.open("rb") as contents, open_download(destination) as output:
                shutil.copyfileobj(contents, output)

        await anyio.to_thread.run_sync(copy)
    except OSError:
        raise OutlookError(
            "Outlook could not save the download to the chosen path."
        ) from None
    except BrowserError:
        raise OutlookError(
            "Outlook did not finish downloading the attachment."
        ) from None
    finally:
        with suppress(BrowserError):
            await download.delete()
    return str(destination)


async def interact(page: Page, action: OutlookAction) -> str | None:
    """Invoke one reviewed control in the signed-in workspace."""
    from playwright.async_api import Error as BrowserError

    _require_workspace(page)
    await page.bring_to_front()
    control = page.get_by_role(action.role, name=action.name, exact=True)
    recipient = (
        action.role == "textbox"
        and action.name == "To"
        and urlsplit(page.url).path.startswith("/mail/")
        and area_of(page) == "mail"
    )
    if recipient:
        control = control.or_(to_editor(page))
    control = control.and_(
        page.locator(':visible:not(:disabled, [aria-disabled="true"])')
    )
    try:
        await control.first.wait_for(state="visible", timeout=8000)
    except BrowserError:
        if recipient:
            raise OutlookError(
                "Outlook could not find the To recipient field."
            ) from None
        raise
    count = await control.count()
    if action.occurrence is None and count != 1:
        raise OutlookError(
            "Several Outlook controls match. Provide the occurrence number or choose a unique name."
        )
    if action.occurrence is not None and action.occurrence > count:
        raise OutlookError("The requested Outlook control occurrence is unavailable.")
    control = control.nth((action.occurrence or 1) - 1)

    async def stay_on_workspace(route: Route) -> None:
        request = route.request
        if (
            request.is_navigation_request()
            and _https_host(request.url) not in _OUTLOOK_HOSTS
        ):
            await route.abort()
        else:
            await route.continue_()

    await page.route("**/*", stay_on_workspace)
    try:
        if action.kind == "click":
            await control.click(timeout=8000)
        elif action.kind == "double_click":
            await control.dblclick(timeout=8000)
        elif action.kind == "right_click":
            await control.click(button="right", timeout=8000)
        elif action.kind == "hover":
            await control.hover(timeout=8000)
        elif action.kind == "fill":
            if recipient:
                await fill_to_editor(control, action.value)
            else:
                await control.fill(action.value, timeout=8000)
        elif action.kind == "press":
            await control.press(action.value, timeout=8000)
        elif action.kind == "select":
            await control.select_option(label=action.value, timeout=8000)
        elif action.kind == "check":
            await control.check(timeout=8000)
        elif action.kind == "uncheck":
            await control.uncheck(timeout=8000)
        elif action.kind == "upload":
            # Only files placed in the approved directory can leave the machine.
            name, data = read_upload(
                action.value,
                upload_directory(
                    "NTU_OUTLOOK_UPLOAD_DIR", "outlook-uploads", OutlookError
                ),
                MAX_UPLOAD_BYTES,
                OutlookError,
            )
            async with page.expect_file_chooser(timeout=10_000) as chosen:
                await control.click(timeout=8000)
            await (await chosen.value).set_files(
                {
                    "name": name,
                    "mimeType": mimetypes.guess_type(name)[0]
                    or "application/octet-stream",
                    "buffer": data,
                }
            )
        elif action.kind == "download":
            return await save_download(
                page, control, download_destination(action.value)
            )
    except BrowserError:
        if recipient:
            raise OutlookError(
                "Outlook could not edit the To recipient field."
            ) from None
        raise
    finally:
        await page.unroute("**/*", stay_on_workspace)
    _require_workspace(page)
    return None
