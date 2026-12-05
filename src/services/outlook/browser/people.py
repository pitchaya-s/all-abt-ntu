"""Manage personal contacts in Outlook People."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .controls import named, notice, unique_control, visible, wait_visible
from ..models import OutlookContact, OutlookContactList, OutlookItemResult
from .session import OutlookError
from .workspace import open_area, require_area

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


_CONTACTS = re.compile(r"^(?:Your |All )?Contacts(?: list)?$", re.I)
_EMPTY_CONTACTS = re.compile(r"^You haven['’]t added any contacts yet[.!]?$", re.I)
_FIELDS = {
    "first_name": re.compile(r"^First name$", re.I),
    "last_name": re.compile(r"^Last name$", re.I),
    "email": re.compile(r"^E-?mail(?: address)?$", re.I),
}


async def _contacts(page: Page) -> Locator | None:
    await open_area(page, "people")
    tab = named(page, "Your contacts", "button", "link", "treeitem", "tab")
    if await tab.count() == 1:
        await tab.click(timeout=8000)
    contacts = visible(
        named(page, _CONTACTS, "list", "listbox", "grid", "navigation").or_(
            page.locator('[data-testid="contacts-list"]')
        )
    )
    empty = named(page, _EMPTY_CONTACTS, "heading")
    if not await wait_visible(contacts.or_(empty), timeout=8000):
        raise OutlookError("Outlook did not show the personal contacts list.")
    require_area(page, "people")
    if not await contacts.count():
        return None
    return await unique_control(contacts, "the personal contacts list")


async def list_contacts(page: Page) -> OutlookContactList:
    contacts = await _contacts(page)
    if contacts is None:
        return OutlookContactList(contacts=[])
    labels = await visible(
        contacts.locator(
            ':is([role="option"], [role="row"]:not(:has([role="columnheader"])), [role="listitem"])'
        )
    ).evaluate_all(
        """rows => rows.slice(0, 300).map(row =>
            (row.getAttribute('aria-label') || row.innerText || '').replace(/\\s+/g, ' ').trim()
        ).filter(name => name.length && name.length <= 320)"""
    )
    return OutlookContactList(contacts=list(dict.fromkeys(labels)))


async def _select_contact(page: Page, target: str) -> Locator:
    contacts = await _contacts(page)
    if contacts is None:
        raise OutlookError("The personal contacts list is empty.")
    row = await unique_control(
        named(contacts, target, "option", "row", "listitem"), "the selected contact"
    )
    await row.click(timeout=8000)
    selected = row.and_(page.locator('[aria-selected="true"], [aria-current="true"]'))
    if not await wait_visible(selected.or_(named(page, target, "heading"))):
        raise OutlookError("Outlook did not confirm which contact is selected.")
    require_area(page, "people")
    return row


async def _save_contact(
    page: Page, contact: OutlookContact, *, editing: bool
) -> OutlookItemResult:
    editor = await unique_control(
        page.get_by_role("dialog").filter(
            has=named(page, _FIELDS["first_name"], "textbox")
        ),
        "the contact editor",
    )
    for key, value in contact.model_dump(exclude_unset=True).items():
        field = await unique_control(
            named(editor, _FIELDS[key], "textbox"), key.replace("_", " ")
        )
        await field.fill(value or "", timeout=8000)
        if await field.input_value(timeout=5000) != (value or ""):
            raise OutlookError("Outlook did not retain the requested contact details.")
    first = await named(editor, _FIELDS["first_name"], "textbox").input_value(
        timeout=5000
    )
    last = named(editor, _FIELDS["last_name"], "textbox")
    surname = await last.input_value(timeout=5000) if await last.count() == 1 else ""
    name = " ".join(part for part in (first, surname) if part)
    save = await unique_control(
        named(
            editor,
            "Save" if editing else re.compile(r"^(?:Create|Save)$", re.I),
            "button",
        ),
        "the contact save control",
    )
    receipt = notice(
        page,
        re.compile(
            r"^(?:Contact (?:created|saved|updated)|Your contact was saved)\b", re.I
        ),
    )
    await receipt.first.wait_for(state="hidden", timeout=5000)
    require_area(page, "people")
    await save.click(timeout=8000)
    saved = await wait_visible(receipt)
    return OutlookItemResult(
        name=name,
        outcome=("updated" if editing else "created") if saved else "unconfirmed",
    )


async def create_contact(page: Page, contact: OutlookContact) -> OutlookItemResult:
    await open_area(page, "people")
    create = await unique_control(
        named(page, "New contact", "button"), "a New contact control"
    )
    require_area(page, "people")
    await create.click(timeout=8000)
    return await _save_contact(page, contact, editing=False)


async def update_contact(
    page: Page, target: str, contact: OutlookContact
) -> OutlookItemResult:
    await _select_contact(page, target)
    edit = await unique_control(
        named(page, "Edit contact", "button"), "the Edit contact control"
    )
    await edit.click(timeout=8000)
    return await _save_contact(page, contact, editing=True)


async def delete_contact(page: Page, target: str) -> OutlookItemResult:
    row = await _select_contact(page, target)
    delete = await unique_control(
        named(page, "Delete contact", "button"),
        "the selected contact's Delete contact control",
    )
    await delete.click(timeout=8000)
    prompt = visible(
        page.get_by_role("alertdialog").or_(
            page.get_by_role(
                "dialog", name=re.compile(r"^Delete (?:this )?contact\??$", re.I)
            )
        )
    )
    if await wait_visible(prompt, timeout=1500):
        confirmation = await unique_control(
            named(prompt, re.compile(r"^Delete(?: contact)?$", re.I), "button"),
            "the contact deletion confirmation",
        )
        require_area(page, "people")
        await confirmation.click(timeout=8000)
    require_area(page, "people")
    removed = await wait_visible(
        notice(
            page, re.compile(r"^(?:Contact deleted|Your contact was deleted)\b", re.I)
        ),
        timeout=5000,
    )
    return OutlookItemResult(
        name=target,
        outcome="deleted" if removed or not await row.is_visible() else "unconfirmed",
    )
