"""Prepare and verify the native Outlook calendar editor before saving."""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime, time
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from all_abt_ntu.shared.microsoft.login import _https_host

from .controls import named, notice, unique_control, wait_visible, visible
from ..models import (
    OutlookEvent,
    OutlookEventPreview,
    OutlookEventResult,
    OutlookEventTarget,
)
from .session import OutlookError, _OUTLOOK_HOSTS
from .workspace import open_area

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


_TITLE = 'input[placeholder*="title" i]'
_SAVED = re.compile(
    r"^(?:Event saved|Event created|Event updated|Your event was saved)\b", re.I
)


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
        return await _write_event(_editor(page), event)
    except BrowserError:
        raise OutlookError("Outlook could not prepare the calendar event.") from None


async def _show_datetime_fields(editor: Locator) -> None:
    if not await _field(editor, "Start date").is_visible():
        summary = editor.locator('div[role="button"][aria-expanded="false"]').filter(
            has_text=re.compile(r"\d{1,2}:\d{2}")
        )
        await summary.click(timeout=6000)
    if not await _field(editor, "Start Time Zone").is_visible():
        await editor.get_by_role("button", name="Time zone", exact=True).click(
            timeout=6000
        )


async def _write_event(editor: Locator, event: OutlookEvent) -> OutlookEventPreview:
    await editor.locator(_TITLE).fill(event.title, timeout=10_000)
    await _show_datetime_fields(editor)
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


async def _open_existing_event(page: Page, target: OutlookEventTarget) -> Locator:
    from playwright.async_api import Error as BrowserError

    await open_area(page, "calendar")
    if await _editor(page).is_visible():
        raise OutlookError(
            "Close the open calendar editor before choosing another event."
        )
    event_cards = page.locator(
        '[data-event-id], [data-testid="calendar-event"], '
        ':is([role="grid"], [role="gridcell"]) :is(button, [role="button"], a[href])'
    )
    event = await unique_control(
        named(page, target.label, "button", "link").and_(event_cards),
        "the selected calendar event",
    )
    await event.click(timeout=8000)
    editor = _editor(page)
    details = visible(page.get_by_role("dialog")).filter(
        has=page.get_by_text(target.title, exact=True)
    )
    edit = named(details, re.compile(r"^Edit(?: event)?$", re.I), "button")
    if not await wait_visible(editor.or_(edit), timeout=8000):
        raise OutlookError(
            "Outlook did not show the editor or Edit control for the selected event."
        )
    if not await editor.is_visible():
        control = await unique_control(edit, "an Edit control for the selected event")
        await control.click(timeout=8000)
    title = await editor.locator(_TITLE).input_value(timeout=8000)
    if title.strip() != target.title:
        with suppress(BrowserError):
            await editor.press("Escape", timeout=3000)
        raise OutlookError(
            "The calendar editor opened an event with a different title."
        )
    return editor


async def read_event(page: Page, target: OutlookEventTarget) -> OutlookEventPreview:
    from playwright.async_api import Error as BrowserError

    editor = await _open_existing_event(page, target)
    try:
        await _show_datetime_fields(editor)
        return await _readback(editor)
    finally:
        # An editor left open would block every later calendar operation.
        with suppress(BrowserError):
            await editor.press("Escape", timeout=3000)


async def update_event(
    page: Page, target: OutlookEventTarget, event: OutlookEvent
) -> OutlookEventResult:
    editor = await _open_existing_event(page, target)
    await unique_control(
        named(editor, "Save", "button"), "a Save control for the appointment"
    )
    preview = await _write_event(editor, event)
    result = await save_prepared_event(page, preview)
    return result.model_copy(
        update={"outcome": "updated" if result.outcome == "created" else result.outcome}
    )


async def delete_event(page: Page, target: OutlookEventTarget) -> OutlookEventResult:
    editor = await _open_existing_event(page, target)
    await unique_control(
        named(editor, "Save", "button"), "a Save control for the appointment"
    )
    await _show_datetime_fields(editor)
    preview = await _readback(editor)
    delete = await unique_control(
        named(editor, re.compile(r"^Delete(?: event)?$", re.I), "button"),
        "a Delete control for the appointment",
    )
    await delete.click(timeout=8000)
    confirm_box = page.get_by_role("alertdialog").or_(
        page.get_by_role(
            "dialog",
            name=re.compile(r"^Delete(?: this)? (?:event|appointment)\??$", re.I),
        )
    )
    if await wait_visible(confirm_box, timeout=1500):
        confirm = await unique_control(
            named(confirm_box, re.compile(r"^Delete(?: event)?$", re.I), "button"),
            "the appointment deletion confirmation",
        )
        await confirm.click(timeout=8000)
    deleted = await wait_visible(
        notice(
            page,
            re.compile(
                r"^(?:Event deleted|Appointment deleted|Your event was deleted)\b", re.I
            ),
        )
    )
    return OutlookEventResult(
        outcome="deleted" if deleted else "unconfirmed", event=preview
    )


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
