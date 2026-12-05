"""Prepare and verify the native Outlook calendar editor before saving."""

from __future__ import annotations

from datetime import datetime, time
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from shared.microsoft.login import _https_host

from .models import OutlookEvent, OutlookEventPreview, OutlookEventResult
from .session import OutlookError, _OUTLOOK_HOSTS
from .workspace import open_area

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


_TITLE = 'input[placeholder*="title" i]'
_SAVED = re.compile(r"^(?:Event saved|Event created|Your event was saved)\b", re.I)


def _editor(page: Page) -> Locator:
    if _https_host(page.url) not in _OUTLOOK_HOSTS or not urlsplit(
        page.url
    ).path.startswith("/calendar/"):
        raise OutlookError("Outlook left the calendar editor.")
    return page.get_by_role("dialog").filter(has=page.locator(_TITLE)).first


def _field(editor: Locator, name: str) -> Locator:
    return editor.get_by_role("combobox", name=name, exact=True)


def _format_time(value: datetime) -> str:
    return f"{value.hour % 12 or 12}:{value.minute:02d} {'AM' if value.hour < 12 else 'PM'}"


def _parse_time(value: str) -> time:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(AM|PM)", value, re.I)
    if match is None:
        return time.fromisoformat(value)
    hour, minute, meridiem = match.groups()
    if not 1 <= int(hour) <= 12:
        raise ValueError("Invalid 12-hour clock value")
    return time(int(hour) % 12 + (12 if meridiem.upper() == "PM" else 0), int(minute))


async def _readback(editor: Locator) -> OutlookEventPreview:
    dates = []
    zones = []
    for label in ("Start", "End"):
        day = (await _field(editor, f"{label} date").input_value(timeout=5000)).strip()
        clock = (
            await _field(editor, f"{label} time").input_value(timeout=5000)
        ).strip()
        zone = (
            await _field(editor, f"{label} Time Zone").input_value(timeout=5000)
        ).strip()
        try:
            dates.append(
                datetime.combine(
                    datetime.strptime(day, "%m/%d/%Y").date(), _parse_time(clock)
                )
            )
        except ValueError:
            raise OutlookError(
                "Outlook did not display a recognizable date and time."
            ) from None
        if not zone:
            raise OutlookError("Outlook did not display the event time zone.")
        zones.append(zone)
    title = await editor.locator(_TITLE).input_value(timeout=5000)
    return OutlookEventPreview(
        event=OutlookEvent(title=title, start=dates[0], end=dates[1]),
        start_zone=zones[0],
        end_zone=zones[1],
    )


async def prepare_event(page: Page, event: OutlookEvent) -> OutlookEventPreview:
    """Populate a new event in an unsaved calendar editor."""
    from playwright.async_api import Error as BrowserError

    try:
        await open_area(page, "calendar")
        await page.get_by_role(
            "button", name=re.compile(r"^New event\b", re.I)
        ).first.click(timeout=10_000)
        editor = _editor(page)
        await editor.locator(_TITLE).fill(event.title, timeout=10_000)
        if not await _field(editor, "Start date").is_visible():
            summary = editor.locator(
                'div[role="button"][aria-expanded="false"]'
            ).filter(has_text=re.compile(r"\d{1,2}:\d{2}"))
            await summary.click(timeout=6000)
        if not await _field(editor, "Start Time Zone").is_visible():
            await editor.get_by_role("button", name="Time zone", exact=True).click(
                timeout=6000
            )

        for label, value in (("Start", event.start), ("End", event.end)):
            for name, text in (
                ("date", value.strftime("%m/%d/%Y")),
                ("time", _format_time(value)),
            ):
                field = _field(editor, f"{label} {name}")
                await field.fill(text, timeout=6000)
                await field.press("Tab", timeout=6000)

        preview = await _readback(editor)
        if preview.event != event:
            raise OutlookError("Outlook did not retain the requested event details.")
        return preview
    except BrowserError:
        raise OutlookError("Outlook could not prepare the calendar event.") from None


async def save_prepared_event(
    page: Page, review: OutlookEventPreview
) -> OutlookEventResult:
    """Save the reviewed event once and report Outlook's confirmation."""
    from playwright.async_api import Error as BrowserError

    editor = _editor(page)
    try:
        if await _readback(editor) != review:
            raise OutlookError(
                "The Outlook event changed after review. Prepare it again before saving."
            )
        button = editor.get_by_role("button", name="Save", exact=True)
        await button.wait_for(state="visible", timeout=5000)
    except BrowserError:
        raise OutlookError(
            "Outlook did not show the reviewed event ready to save."
        ) from None
    try:
        await button.click(timeout=8000)
        await page.get_by_text(_SAVED).first.wait_for(timeout=5000)
    except BrowserError:
        return OutlookEventResult(outcome="unconfirmed", event=review)
    return OutlookEventResult(outcome="created", event=review)
