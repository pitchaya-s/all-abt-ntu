"""Enter and verify recipients in Outlook's compose address picker."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from ..controls import named, unique_control, visible, wait_visible
from ..session import OutlookError
from .inbox import _require_mail

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


_CHIP = 'span[id^="REK"], [data-lp-id="recipientWell-chip"]'
_ADDRESS = re.compile(r"[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+")


def to_editor(page: Page) -> Locator:
    # Outlook labels this contenteditable div without giving it a textbox role.
    return page.locator('[contenteditable="true"][aria-label="To"]:visible')


async def fill_to_editor(editor: Locator, value: str) -> None:
    """Replace the pending address text while retaining any committed recipients."""
    if not await editor.locator(_CHIP).count():
        await editor.fill(value, timeout=8000)
        return

    # Outlook inserts the committed chips inside the contenteditable div.
    has_pending_text = await editor.evaluate(
        """(editor, chipSelector) => {
            editor.focus();
            const lastChip = [...editor.querySelectorAll(chipSelector)].at(-1);
            const range = document.createRange();
            range.selectNodeContents(editor);
            if (lastChip) range.setStartAfter(lastChip);
            const selection = window.getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
            return !range.collapsed;
        }""",
        _CHIP,
        timeout=8000,
    )
    if value:
        await editor.page.keyboard.insert_text(value)
    elif has_pending_text:
        await editor.press("Backspace", timeout=8000)


async def fill_recipients(page: Page, to: list[str]) -> None:
    """Resolve each address and confirm Outlook added it to the To field."""
    from playwright.async_api import Error as BrowserError, expect

    _require_mail(page)
    try:
        editor = await unique_control(to_editor(page), "a To recipient field")
        chips = visible(editor.locator("xpath=..").locator(_CHIP))
        if await chips.count() or (await editor.inner_text(timeout=4000)).strip(
            "\u200b \t\r\n"
        ):
            raise OutlookError("Outlook opened a draft that already has recipients.")
    except BrowserError:
        raise OutlookError("Outlook could not read the To recipient field.") from None

    for position, address in enumerate(dict.fromkeys(to), start=1):
        exact_address = re.compile(
            rf"(?<![^\s,;<>]){re.escape(address)}(?![^\s,;<>])", re.I
        )
        option = page.locator('button[role="option"]:visible').filter(
            has_text=exact_address
        )
        external = named(
            page.get_by_role("listbox"),
            re.compile(rf"^Use this address:\s*{re.escape(address)}$", re.I),
            "button",
        )
        suggestion = option.or_(external)
        try:
            await fill_to_editor(editor, address)
            if not await wait_visible(suggestion):
                raise OutlookError(
                    f"Outlook could not resolve recipient {position} in the To field."
                )
            if await suggestion.count() != 1:
                raise OutlookError(
                    f"Outlook showed more than one match for recipient {position} in the To field."
                )
            raw_address = await external.count() == 1
            _require_mail(page)
            await suggestion.click(timeout=8000)
        except BrowserError:
            raise OutlookError(
                f"Outlook could not enter recipient {position} in the To field."
            ) from None

        try:
            await expect(chips).to_have_count(position, timeout=4000)
            chip = chips.nth(position - 1)
            labels = await chip.evaluate(
                "chip => [chip.getAttribute('aria-label'), chip.title, chip.innerText]",
                timeout=4000,
            )
            found = {
                value.lower()
                for label in labels
                if label
                for value in _ADDRESS.findall(label)
            }
            # Directory contacts can show only a name after an exact suggestion
            # was selected. The external address chip must show its address.
            if address.lower() in found or (not found and not raw_address):
                continue
        except (AssertionError, BrowserError):
            pass
        raise OutlookError(
            f"Outlook could not verify recipient {position} in the To field."
        )
