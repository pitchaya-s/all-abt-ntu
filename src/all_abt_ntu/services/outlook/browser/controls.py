"""Resolve native Outlook controls and action receipts."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from .session import OutlookError

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


AriaRole = Literal[
    "button",
    "checkbox",
    "complementary",
    "dialog",
    "grid",
    "gridcell",
    "heading",
    "link",
    "list",
    "listbox",
    "listitem",
    "menuitem",
    "navigation",
    "option",
    "radio",
    "region",
    "row",
    "tab",
    "textbox",
    "treeitem",
]


def visible(control: Locator) -> Locator:
    return control.and_(control.page.locator(":visible"))


def named(
    scope: Page | Locator, name: str | re.Pattern[str], role: AriaRole, *roles: AriaRole
) -> Locator:
    control = scope.get_by_role(role, name=name, exact=True)
    for extra in roles:
        control = control.or_(scope.get_by_role(extra, name=name, exact=True))
    return visible(control)


async def unique_control(
    control: Locator, description: str, *, timeout: int = 8000
) -> Locator:
    from playwright.async_api import TimeoutError as BrowserTimeout

    control = visible(control)
    try:
        await control.first.wait_for(timeout=timeout)
    except BrowserTimeout:
        raise OutlookError(f"Outlook did not show {description}.") from None
    if await control.count() != 1:
        raise OutlookError(f"Outlook showed more than one {description}.")
    return control


async def wait_visible(control: Locator, *, timeout: int = 10_000) -> bool:
    from playwright.async_api import TimeoutError as BrowserTimeout

    try:
        await visible(control).first.wait_for(timeout=timeout)
    except BrowserTimeout:
        return False
    return True


def notice(page: Page, pattern: re.Pattern[str]) -> Locator:
    region = ':is([role="alert"], [role="status"], [aria-live])'
    return page.get_by_text(pattern).and_(page.locator(f"{region}, {region} *"))
